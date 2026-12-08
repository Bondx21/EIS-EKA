export function corpusLabel(kind?: string | null): string {
  const labels: Record<string, string> = {
    public_company_reference: 'Public company reference',
    admin_upload: 'Admin-added source',
    legacy_import: 'Existing source',
  }
  return kind ? labels[kind] ?? kind.replace(/_/g, ' ') : 'Source type not recorded'
}

export function sourceDate(value?: string | null): string | null {
  if (!value) return null
  if (/^\d{4}-\d{2}-\d{2}$/.test(value)) {
    const date = new Date(value + 'T00:00:00Z')
    if (Number.isFinite(date.getTime())) return date.toLocaleDateString(undefined, {year:'numeric',month:'short',day:'numeric',timeZone:'UTC'})
  }
  return value
}

export function answerStatus(grounded?:boolean, reason?:string|null): string {
  if(grounded===true)return 'Grounded in retrieved passages'
  if(grounded!==false)return 'Grounding not recorded'
  if(reason==='index_unavailable' || reason==='index_pending')return 'Source indexing is not ready'
  if(['embedding_error','llm_error','generation_error','invalid_evidence'].includes(reason || ''))return 'Answer temporarily unavailable'
  if(reason==='unknown_company')return 'Company scope unavailable'
  return 'No supported answer yet'
}

export function answerGuidance(reason?:string|null, sourceCount=0): string {
  if(reason==='index_unavailable' || reason==='index_pending')return 'The selected sources are saved, but their search index is not ready. Check the source library and retry after indexing completes.'
  if(reason==='unknown_company')return 'This company scope is not available. Choose a company from the current list or search all indexed sources.'
  if(['embedding_error','llm_error','generation_error','invalid_evidence'].includes(reason || ''))return 'The service could not complete this answer reliably. Check the connection or try again shortly; adding documents may not resolve a service error.'
  return sourceCount ? 'The passages found are related, but they do not establish the answer. Try a focused question or add the missing official source.' : 'This question needs source material that is not available in the selected knowledge collection.'
}
