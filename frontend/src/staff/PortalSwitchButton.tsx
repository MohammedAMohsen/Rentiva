import type { ComponentProps } from 'react'
import { ChevronLeft, ChevronRight } from 'lucide-react'
import './portal-switch.css'

type PortalSwitchButtonProps = Omit<ComponentProps<'button'>, 'type' | 'children' | 'aria-label'> & {
  direction: 'enter' | 'return'
  label: string
  shortLabel: string
}

export default function PortalSwitchButton({ direction, label, shortLabel, className, ...props }: PortalSwitchButtonProps) {
  const Chevron = direction === 'enter' ? ChevronRight : ChevronLeft
  return <button {...props} type="button" className={`portal-switch portal-switch-${direction} ${className ?? ''}`} aria-label={label}>
    <span className="portal-switch-icon" aria-hidden="true"><Chevron className="forward" size={16} /></span>
    <span className="portal-switch-label">{label}</span>
    <span className="portal-switch-short">{shortLabel}</span>
  </button>
}
