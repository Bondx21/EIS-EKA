"""Paragraph-aware passages and hybrid ranking; no generated answers or facts."""
from collections import Counter
import math
import re
import unicodedata
from departments import normalize_department

STOP_WORDS = set('a an the and or of to in on at for from with by as is are was were be been it its this that these those what which who how when where why can could do does did would should must please tell me about explain describe according'.split())
EXPANSIONS = {
    'tps': ['toyota', 'production', 'system'],
    'jit': ['just', 'time'],
    'ppe': ['personal', 'protective', 'equipment'],
    'ghg': ['greenhouse', 'gas'],
    'co2': ['carbon', 'dioxide'],
    'sop': ['standard', 'operating', 'procedure'],
    'tpm': ['total', 'productive', 'maintenance'],
    'qc': ['quality', 'control'],
    'qa': ['quality', 'assurance'],
    'ehs': ['environment', 'health', 'safety'],
}

ACRONYM_PHRASES = {'jit': 'Just-in-Time', 'tps': 'Toyota Production System',
    'ppe': 'personal protective equipment', 'ghg': 'greenhouse gas',
    'sop': 'standard operating procedure', 'tpm': 'total productive maintenance',
    'qc': 'quality control', 'qa': 'quality assurance', 'ehs': 'environment health and safety'}

TOPIC_PATTERNS = (
    (r'\bjust[\s\-‐-―]+in[\s\-‐-―]+time\b', 'Just-in-Time'),
    (r'\b(?:make|produce|manufacture)\s+(?:only\s+)?(?:what(?:\s+is)?\s+needed|when\s+needed)\b', 'Just-in-Time'),
    (r'\b(?:safety|protective)\s+gear\b', 'personal protective equipment'),
    (r'\b(?:stop|stops|stopping|halt|halts|halting)\b.{0,60}\b(?:machines?|process|line|production)\b.{0,80}\b(?:wrong|faults?|errors?|abnormalit(?:y|ies)|problems?|defects?)\b', 'jidoka'),
    (r'\b(?:machines?|process|line|production)\b.{0,60}\b(?:stop|stops|stopping|halt|halts|halting)\b.{0,80}\b(?:wrong|faults?|errors?|abnormalit(?:y|ies)|problems?|defects?)\b', 'jidoka'),
    (r'\b(?:too\s+much\s+stock|extra\s+inventory|excess\s+stock)\b', 'inventory waste'),
    (r'\b(?:bad|defective)\s+products?\b', 'quality defect'),
)


def topic_query(question):
    """Terminology hints improve lookup; they never establish source facts."""
    question = normalise(question)
    query = re.sub(r'\b(' + '|'.join(ACRONYM_PHRASES) + r')\b',
                   lambda match: match.group(0) + ' (' + ACRONYM_PHRASES[match.group(0).casefold()] + ')', question, flags=re.I)
    topics = [phrase for pattern, phrase in TOPIC_PATTERNS if re.search(pattern, question, re.I)]
    for phrase in dict.fromkeys(topics):
        if phrase.casefold() not in query.casefold():
            query += '\nTopic lookup hint: ' + phrase
    explicit_topic = bool(topics or re.search(r'\b(' + '|'.join(ACRONYM_PHRASES) + r')\b', question, re.I))
    return query, explicit_topic


def question_context(question, history=None):
    """Expand terminology and use prior questions only for deictic follow-ups."""
    question = normalise(question)
    query, explicit_topic = topic_query(question)
    prior = [normalise(item.get('question', '')) for item in (history or []) if isinstance(item, dict)]
    prior = [item for item in prior if item][-6:]
    followup = not explicit_topic and (bool(re.search(r'\b(it|its|that|this|those|these|they|their|them|more|example|examples|advantages|benefits|disadvantages|drawbacks)\b', question, re.I)) or not tokens(question))
    if prior and followup:
        # A prior question supplies a topic, never facts or generated answer text.
        prior_question = prior[-1][:2000]
        query += '\nPrior question topic: ' + prior_question
        expanded_prior, _ = topic_query(prior_question)
        if expanded_prior != prior_question:
            query += '\nPrior topic lookup hint: ' + expanded_prior
    return query, prior


def normalise(text):
    return re.sub(r'\s+', ' ', unicodedata.normalize('NFKC', text or '')).strip()


def tokens(text, expand=False):
    words = re.findall(r'[a-z0-9]+', unicodedata.normalize('NFKC', text).lower())
    result = []
    for word in words:
        if word in STOP_WORDS or len(word) < 2:
            continue
        if word.endswith('ies') and len(word) > 4:
            word = word[:-3] + 'y'
        elif word.endswith('s') and not word.endswith(('ss', 'us', 'is')) and len(word) > 4:
            word = word[:-1]
        result.append(word)
        if expand:
            result.extend(EXPANSIONS.get(word, []))
    return result


def split_passages(text, size=1400, overlap=180):
    """Prefer paragraph/sentence boundaries; split very long lines without losing text."""
    text = unicodedata.normalize('NFKC', text or '').replace('\r\n', '\n')
    paragraphs = [normalise(part) for part in re.split(r'\n\s*\n', text) if normalise(part)]
    units = []
    for paragraph in paragraphs:
        if len(paragraph) <= size:
            units.append(paragraph)
            continue
        sentences = re.split(r'(?<=[.!?;])\s+', paragraph)
        for sentence in sentences:
            while len(sentence) > size:
                cut = sentence.rfind(' ', 0, size)
                cut = cut if cut > size // 2 else size
                units.append(sentence[:cut].strip())
                sentence = sentence[max(1, cut - overlap):].strip()
            if sentence:
                units.append(sentence)
    passages, current = [], ''
    for unit in units:
        if current and len(current) + len(unit) + 1 > size:
            passages.append(current)
            tail = current[-overlap:]
            # Never introduce a partial leading word into the overlapping tail.
            tail = tail.split(' ', 1)[-1] if len(current) > overlap else ''
            current = (tail + ' ' + unit).strip() if len(tail) + len(unit) + 1 <= size else unit
        else:
            current = (current + ' ' + unit).strip()
    if current and (not passages or current != passages[-1]):
        passages.append(current)
    return passages


def bm25(question, chunks):
    query = set(tokens(question, expand=True))
    # Repeat each document title once per passage: otherwise document-name
    # questions disproportionately rank the cover and table of contents.
    texts = [tokens((item.get('title') or '') + ' ' + item.get('text', '')) for item in chunks]
    lengths = [len(text) for text in texts]
    average = sum(lengths) / max(1, len(lengths)) or 1
    frequencies = [Counter(text) for text in texts]
    document_frequency = Counter(word for text in texts for word in set(text) if word in query)
    scores = []
    for length, count in zip(lengths, frequencies):
        score = 0.0
        for word in query:
            frequency = count[word]
            if not frequency:
                continue
            idf = math.log(1 + (len(chunks) - document_frequency[word] + .5) / (document_frequency[word] + .5))
            score += idf * frequency * 2.5 / (frequency + 1.5 * (.25 + .75 * length / average))
        scores.append(score)
    return scores


def hybrid_rank(question, chunks, semantic_scores, limit=5, company=None, minimum=.45, department=None):
    """Fuse semantic and exact terminology ranks; scoped sources never leak across companies."""
    department = normalize_department(department) if department else None
    scoped = [index for index, item in enumerate(chunks)
              if (not company or (item.get('company') or '').casefold() == company.casefold())
              and (not department or department in item.get('department_ids', ['general']))]
    if not scoped:
        return []
    lexical = bm25(question, [chunks[index] for index in scoped])
    lexical_by_id = dict(zip(scoped, lexical))
    semantic_order = sorted(scoped, key=lambda index: (-float(semantic_scores[index]), index))
    lexical_order = sorted(scoped, key=lambda index: (-lexical_by_id[index], index))
    semantic_ranks = {index: rank + 1 for rank, index in enumerate(semantic_order)}
    lexical_ranks = {index: rank + 1 for rank, index in enumerate(lexical_order) if lexical_by_id[index] > 0}
    candidates = []
    for index in scoped:
        semantic = float(semantic_scores[index])
        if not math.isfinite(semantic) or (semantic < minimum and lexical_by_id[index] <= 0):
            continue
        # Below-threshold semantic hits can qualify via exact words, but still
        # require the generation evidence check before any grounded answer.
        fused = (.6 / (60 + semantic_ranks[index]) if semantic >= minimum else 0) + (.4 / (60 + lexical_ranks[index]) if index in lexical_ranks else 0)
        candidates.append((fused, lexical_by_id[index], semantic, index))
    seen, result = set(), []
    for _, lexical_score, semantic, index in sorted(candidates, reverse=True):
        text = normalise(chunks[index]['text']).casefold()
        if text in seen:
            continue
        seen.add(text)
        result.append({'chunk': chunks[index], 'semantic_score': semantic, 'lexical_score': lexical_score})
        if len(result) >= limit:
            break
    return result


def lexical_rank(question, chunks, limit=5, company=None, department=None):
    """Rank literal authorized passages with BM25; no synthetic semantic scores."""
    department = normalize_department(department) if department else None
    scoped = [item for item in chunks
              if (not company or (item.get('company') or '').casefold() == company.casefold())
              and (not department or department in item.get('department_ids', ['general']))]
    scores = bm25(question, scoped)
    seen, result = set(), []
    for index in sorted(range(len(scoped)), key=lambda index: (-scores[index], index)):
        if scores[index] <= 0:
            break
        text = normalise(scoped[index]['text']).casefold()
        if text in seen:
            continue
        seen.add(text)
        result.append({'chunk': scoped[index], 'semantic_score': None, 'lexical_score': scores[index]})
        if len(result) >= limit:
            break
    return result


def source_questions(chunks, company=None):
    """Suggestions describe actually retrieved topics; they are never answers."""
    corpus = ' '.join(item.get('text', '') for item in chunks).casefold()
    companies = {item.get('company') for item in chunks if item.get('company')}
    label = company or (next(iter(companies)) if len(companies) == 1 else 'the indexed sources')
    topics = [
        ('jidoka', f'What does {label} mean by jidoka?'),
        ('just-in-time', f'How does {label} describe Just-in-Time production?'),
        ('safety', f'What safety expectations appear in sources for {label}?'),
        ('greenhouse', f'What do sources for {label} say about greenhouse gas emissions?'),
    ]
    suggestions = [question for term, question in topics if term in corpus]
    if not suggestions and chunks:
        title = chunks[0].get('title') or chunks[0].get('source') or 'the selected source'
        suggestions = [f'What information is available in {title}?']
    return suggestions[:3]
