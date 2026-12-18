import { usePreferences } from './preferences'
import { copy } from './copy'

export default function LoadingState({ layout = 'inline' }: { layout?: 'inline' | 'page' | 'auth' }) {
  const label = copy[usePreferences().locale].loading
  return <div className={`loading-state loading-state-${layout}`} role="status">
    {layout === 'auth' && <div className="loading-auth-art" aria-hidden="true" />}
    <div className="loading-body">
      <span className="loading-caption"><span className="loading-ring" aria-hidden="true" />{label}</span>
      {layout !== 'inline' && <div className="loading-skeleton" aria-hidden="true"><i /><i /><i /></div>}
    </div>
  </div>
}
