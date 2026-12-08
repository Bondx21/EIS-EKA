import type { Health } from './api'

export function lexicalSearchNote(health?: Health): string | undefined {
  if (health?.retrieval_mode !== 'lexical' || (health.searchable_sections ?? 0) < 1) return
  if (health.embedding_status === 'not_configured') return 'Keyword search is available. Semantic indexing is not configured.'
  if (health.embedding_status === 'pending' || (!health.embedding_status && health.status === 'index_pending')) {
    return 'Keyword search is available. Semantic indexing is pending.'
  }
  return 'Keyword search is available.'
}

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

export function answerStatus(grounded?:boolean, reason?:string|null,serviceError?:string|null): string {
  if(grounded===true)return 'Grounded in retrieved passages'
  if(grounded!==false)return 'Grounding not recorded'
  if(reason==='index_unavailable')return 'Source indexing is not ready'
  if(serviceError==='quota_exhausted')return 'Answer service quota reached'
  if(serviceError==='model_unavailable')return 'Configured answer model unavailable'
  if(serviceError==='provider_access_denied')return 'Answer service access unavailable'
  if(['embedding_error','llm_error','generation_error','invalid_evidence'].includes(reason || ''))return 'Answer temporarily unavailable'
  if(reason==='unknown_company')return 'Company scope unavailable'
  return 'No supported answer yet'
}

export function answerGuidance(reason?:string|null, sourceCount=0,serviceError?:string|null): string {
  if(serviceError==='quota_exhausted')return 'The answer provider has reached its quota. Your administrator can check the server billing or quota; adding sources will not resolve this limit.'
  if(serviceError==='model_unavailable')return 'The configured model is not available to this service. Your administrator can check the server model selection and permitted fallback.'
  if(serviceError==='provider_access_denied')return 'The provider denied server access. Your administrator can check the API credential and model permissions.'
  if(serviceError==='provider_request_invalid')return 'The provider could not accept the configured model request. Your administrator can check the server model settings.'
  if(serviceError==='provider_unavailable')return 'The answer provider is temporarily unavailable. Please try again shortly; your company sources remain available.'
  if(reason==='index_unavailable')return 'The selected sources are saved, but their search index is not ready. Check the source catalogue and retry after indexing completes.'
  if(reason==='unknown_company')return 'This company scope is not available. Choose a company from the current list or search all indexed sources.'
  if(['embedding_error','llm_error','generation_error','invalid_evidence'].includes(reason || ''))return 'The service could not complete this answer reliably. Check the connection or try again shortly; adding documents may not resolve a service error.'
  return sourceCount ? 'The passages found are related, but they do not establish the answer. Try a focused question or add the missing official source.' : 'This question needs source material that is not available in the selected knowledge collection.'
}
