// One card on the Careers page: icon, title, outline, check list (highlights), pay / type / location,
// "View details" (opens the popup) and "Apply now" (opens the Apply page).
// `applied` (the logged-in user already applied): the card is greyed out with an "Applied" tag, and
// "Apply now" becomes a disabled "Applied ✓" button. "View details" still works. Used on the Careers
// page and in the portal.
// Top-right circle: green = active (qualification test link set on the admin pages), grey = not active yet.
import { CategoryIcon } from '../../components/icons'
import type { Position } from '../../types'
import { ApplyButton } from './ApplyButton'
import { PositionMeta } from './PositionMeta'
import styles from './Positions.module.css'

interface Props {
  position: Position
  onOpen: () => void
  applied?: boolean
}

export function PositionCard({ position, onOpen, applied = false }: Props) {
  return (
    <article className={`${styles.card} ${applied ? styles.cardApplied : ''}`}>
      {applied ? <span className={styles.appliedTag}>Applied</span> : <ActiveDot active={position.is_active} />}
      <span className="icon-badge">
        <CategoryIcon category={position.category} />
      </span>
      <h3 className={styles.cardTitle}>{position.title}</h3>
      <p className={styles.outline}>{position.outline}</p>
      {position.highlights.length > 0 && (
        <ul className="check-list">
          {position.highlights.map((h) => (
            <li key={h}>{h}</li>
          ))}
        </ul>
      )}
      <PositionMeta position={position} withCountries={false} />
      <div className={styles.cardFooter}>
        <button className={styles.more} onClick={onOpen}>
          View details
        </button>
        {applied ? <AppliedButton /> : <ApplyButton position={position} />}
      </div>
    </article>
  )
}

/** Small circle on the card's top-right corner: green = active, grey outline = not active yet. */
function ActiveDot({ active }: { active: boolean }) {
  const label = active ? 'Active — accepting applications' : 'Not active yet — the qualification test is not ready'
  return (
    <span className={`${styles.activeDot} ${active ? styles.isActive : ''}`} role="img" aria-label={label} title={label} />
  )
}

/** Shown instead of "Apply now" when the user already applied (disabled; progress: My applications). */
export function AppliedButton({ block }: { block?: boolean }) {
  return (
    <button
      type="button"
      className={`btn btn-outline ${block ? 'btn-block' : ''} ${styles.appliedButton}`}
      disabled
      title="You already applied to this position — see My applications in the portal"
    >
      Applied ✓
    </button>
  )
}
