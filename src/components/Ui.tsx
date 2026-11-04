import type { ReactNode } from 'react'
import { Icon } from './Icon'

export function EmptyState({ icon = 'book', title, children, action }: { icon?: string; title: string; children?: ReactNode; action?: ReactNode }) {
  return <div className="empty-state"><div className="empty-state-icon"><Icon name={icon} size={28} /></div><h3>{title}</h3>{children && <div className="empty-state-description">{children}</div>}{action && <div className="empty-state-action">{action}</div>}</div>
}

export function Badge({ tone = 'neutral', children }: { tone?: 'neutral' | 'success' | 'warning' | 'danger'; children: ReactNode }) {
  return <span className={`badge badge-${tone}`}>{children}</span>
}

export function Metric({ label, value, note }: { label: string; value: ReactNode; note?: ReactNode }) {
  return <div className="metric"><span className="metric-label">{label}</span><strong className="metric-value">{value}</strong>{note && <span className="metric-note">{note}</span>}</div>
}
