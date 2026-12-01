import { Settings, TrackInfo } from '../lib/api'
import { ROLE_LABELS, isFretted } from '../lib/presets'

interface Props {
  tracks: TrackInfo[]
  settings: Settings
  selected: string | null
  onSelect: (id: string) => void
  onToggle: (id: string, field: 'visible' | 'export') => void
  stemMuted: (stem: string) => boolean
  stemSolo: (stem: string) => boolean
  onStemMute: (stem: string) => void
  onStemSolo: (stem: string) => void
}

const STEM_FOR_TRACK: Record<string, string> = { keys: 'piano' }

export default function TrackPanel(p: Props) {
  return (
    <div className="track-panel">
      <div className="panel-title">Tracks</div>
      {p.tracks.map((t) => {
        const ts = p.settings.tracks[t.id] ?? {}
        const visible = ts.visible ?? true
        const exp = ts.export ?? true
        const stem = STEM_FOR_TRACK[t.stem] ?? t.stem
        const conf = Math.round((t.confidence ?? 0) * 100)
        return (
          <div
            key={t.id}
            className={`track-card ${p.selected === t.id ? 'selected' : ''} ${visible ? '' : 'dim'}`}
            onClick={() => p.onSelect(t.id)}
          >
            <div className="track-head">
              <span className={`role-dot role-${t.role}`} />
              <span className="track-name ellipsis">{t.name}</span>
              <span className="track-actions" onClick={(e) => e.stopPropagation()}>
                <button
                  className={`icon-btn ${p.stemMuted(stem) ? 'on' : ''}`}
                  title="Mute this instrument's audio"
                  onClick={() => p.onStemMute(stem)}
                >
                  M
                </button>
                <button
                  className={`icon-btn ${p.stemSolo(stem) ? 'on solo' : ''}`}
                  title="Solo this instrument's audio"
                  onClick={() => p.onStemSolo(stem)}
                >
                  S
                </button>
              </span>
            </div>
            <div className="track-meta muted small">
              {ROLE_LABELS[t.role] ?? t.role}
              {t.instrument && t.instrument !== ROLE_LABELS[t.role] && (
                <>
                  {' · '}
                  {t.instrument}
                  {t.role === 'keys' || t.role === 'other' ? ` (${conf}%)` : ''}
                </>
              )}
            </div>
            {isFretted(t.role) && (
              <div className="track-meta small">
                {t.tuningName ?? 'Custom'}
                {t.capo ? ` · capo ${t.capo}` : ''}
                {t.tuningConfidence != null && t.tuningConfidence < 0.35 && (
                  <span className="badge warn" title="The tuning guess is uncertain">?</span>
                )}
              </div>
            )}
            <div className="track-foot" onClick={(e) => e.stopPropagation()}>
              <label className="check">
                <input type="checkbox" checked={visible} onChange={() => p.onToggle(t.id, 'visible')} /> Show
              </label>
              <label className="check">
                <input type="checkbox" checked={exp} onChange={() => p.onToggle(t.id, 'export')} /> Export
              </label>
              <span className="muted small right">{t.noteCount} notes</span>
            </div>
            {t.warnings.length > 0 && (
              <div className="track-warn small" title={t.warnings.join('\n')}>
                ⚠ {t.warnings[0]}
              </div>
            )}
          </div>
        )
      })}
    </div>
  )
}
