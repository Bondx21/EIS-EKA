"""Finite department identifiers and source-level authorization rules."""
import re

DEPARTMENTS = (
    ('general', 'General'), ('production', 'Production'), ('quality', 'Quality'),
    ('maintenance', 'Maintenance'), ('safety', 'Health & Safety'),
    ('procurement', 'Procurement'), ('logistics', 'Logistics'),
    ('engineering', 'Engineering'), ('hr', 'Human Resources'),
    ('finance', 'Finance'), ('sustainability', 'Sustainability'),
)
DEPARTMENT_IDS = frozenset(key for key, _ in DEPARTMENTS)
ALIASES = {re.sub(r'[^a-z0-9]+', '', name.lower()): key for key, name in DEPARTMENTS}
ALIASES.update({'healthandsafety': 'safety', 'ehs': 'safety', 'humanresources': 'hr'})


def normalize_department(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError('Choose a department from the registry.')
    token = re.sub(r'[^a-z0-9]+', '', value.casefold())
    key = value.strip().casefold()
    key = key if key in DEPARTMENT_IDS else ALIASES.get(token)
    if key not in DEPARTMENT_IDS:
        raise ValueError('Choose a department from the registry.')
    return key


def normalize_departments(values=None):
    if values is None:
        return ('general',)
    if not isinstance(values, (list, tuple)) or not 1 <= len(values) <= len(DEPARTMENTS):
        raise ValueError('Select one or more registered departments.')
    return tuple(sorted({normalize_department(value) for value in values}))


def classify_public_source(document, title=''):
    """Starter classifications are metadata, never inferred private permissions."""
    text = (document + ' ' + (title or '')).casefold()
    if 'production' in text:
        return ('engineering', 'production', 'quality', 'logistics')
    if 'health' in text or 'safety' in text:
        return ('safety', 'hr')
    if 'green' in text:
        return ('procurement', 'sustainability', 'engineering')
    if 'supplier' in text:
        return ('procurement', 'quality', 'safety', 'sustainability', 'hr')
    return ('general',)


def accessible_source(item, principal, department=None):
    ids = set(item.get('department_ids') or ('general',))
    if department and department not in ids:
        return False
    if item.get('visibility', 'private') == 'public':
        return True
    if principal.get('role') == 'admin':
        return True
    permitted = set(principal.get('department_ids', []))
    return principal.get('role') == 'reader' and bool(ids.intersection(permitted)) and (not department or department in permitted)
