import { useEffect, useId, useRef } from 'react'
import { Icon } from './Icon'

interface ConfirmDialogProps {
  open: boolean
  title: string
  description: string
  confirmLabel?: string
  onConfirm: () => void
  onClose: () => void
}

export function ConfirmDialog({ open, title, description, confirmLabel = 'Delete', onConfirm, onClose }: ConfirmDialogProps) {
  const dialog = useRef<HTMLDialogElement>(null)
  const previousFocus = useRef<HTMLElement | null>(null)
  const label = useId()
  const descriptionId = useId()

  useEffect(() => {
    const element = dialog.current
    if (!element) return
    if (open && !element.open) {
      previousFocus.current = document.activeElement instanceof HTMLElement ? document.activeElement : null
      element.showModal()
    } else if (!open && element.open) {
      element.close()
      previousFocus.current?.focus()
    }
  }, [open])

  useEffect(() => () => {
    dialog.current?.close()
    previousFocus.current?.focus()
  }, [])

  return <dialog ref={dialog} className="confirm-dialog" aria-labelledby={label} aria-describedby={descriptionId} onCancel={event => { event.preventDefault(); onClose() }} onClick={event => {
    if (event.target !== event.currentTarget) return
    const box = event.currentTarget.getBoundingClientRect()
    if (event.clientX < box.left || event.clientX > box.right || event.clientY < box.top || event.clientY > box.bottom) onClose()
  }}>
    <div className="dialog-content"><div className="dialog-heading"><span className="dialog-icon"><Icon name="trash" size={24} /></span><button className="icon-button" type="button" aria-label="Close confirmation" onClick={onClose}><Icon name="close" /></button></div><h2 id={label}>{title}</h2><p id={descriptionId}>{description}</p><div className="dialog-actions"><button className="button button-secondary" type="button" autoFocus onClick={onClose}>Cancel</button><button className="button button-danger" type="button" onClick={onConfirm}>{confirmLabel}</button></div></div>
  </dialog>
}
