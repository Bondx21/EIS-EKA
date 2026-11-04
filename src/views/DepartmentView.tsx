import { Badge, EmptyState } from '../components/Ui'
import { Icon } from '../components/Icon'

export function DepartmentView() {
  return <div className="view-stack">
    <div className="section-heading"><div><p className="eyebrow">Knowledge organization</p><h2>Department knowledge</h2><p className="muted">A clear picture of what the current backend supports.</p></div><Badge tone="warning">Filtering unavailable</Badge></div>
    <section className="panel"><EmptyState icon="department" title="Department filtering is not available yet"><p>The backend accepts a <code>department</code> field, but does not use it to filter retrieval. All indexed chunks are currently tagged <code>general</code>.</p><p>Questions search the same knowledge index. There are no department counts, department restrictions, or separate department libraries to display.</p></EmptyState></section>
    <section className="panel"><div className="section-heading"><div><h3>What is needed to enable this</h3><p className="muted">These capabilities require changes on the server.</p></div></div><ol className="requirement-list"><li><span className="requirement-number">01</span><div><strong>Document department metadata</strong><p>Assign approved documents and chunks to departments during indexing.</p></div></li><li><span className="requirement-number">02</span><div><strong>Retrieval filtering</strong><p>Apply the selected department before retrieval and expose a metadata endpoint for browsing.</p></div></li><li><span className="requirement-number">03</span><div><strong>Server-side authorization</strong><p>If departments control access, enforce permissions on every API request. A browser selection cannot enforce them.</p></div></li></ol></section>
    <div className="note"><Icon name="database" /><p>Continue using Ask AI to search the connected index. The frontend does not change the backend's retrieval logic.</p></div>
  </div>
}
