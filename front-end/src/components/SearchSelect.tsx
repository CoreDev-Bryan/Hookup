/**
 * Drop-down with a search box (used for Country / region). Looks like the other form fields.
 *
 *   click or focus  → the list opens; type to filter it (accents and case don't matter)
 *   ↑ ↓             → move through the list      Enter → pick      Esc → close without changing
 *
 * Matches the start of the name first, then the start of any word, then anywhere; `keywords` adds
 * other words to search by (e.g. "USA" for United States). The list floats above everything
 * (position: fixed), so a popup that scrolls (the sign-up dialog) can't cut it off.
 */
import { useEffect, useId, useLayoutEffect, useMemo, useRef, useState, type KeyboardEvent } from 'react'
import styles from './SearchSelect.module.css'

export interface SearchOption {
  value: string
  label: string
  keywords?: string // extra words to search by, separated by spaces
}

interface Props {
  label: string
  name: string
  value: string
  options: SearchOption[]
  onChange: (value: string) => void
  placeholder?: string
  error?: string
  required?: boolean
  noMatchText?: string
}

const LIST_MAX = 280 // px, height of the open list

/** lower case, no accents: "Côte d'Ivoire" → "cote d'ivoire" */
const fold = (s: string) => s.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase()

function search(options: SearchOption[], query: string) {
  const q = fold(query.trim())
  if (!q) return options
  const rank = (o: SearchOption) => {
    const name = fold(o.label)
    if (name.startsWith(q)) return 0
    if (name.split(/[\s(-]+/).some((w) => w.startsWith(q))) return 1
    if (name.includes(q)) return 2
    if (o.value.toLowerCase() === q || fold(o.keywords ?? '').split(' ').some((w) => w.startsWith(q))) return 3
    return -1
  }
  return options
    .map((o) => ({ o, r: rank(o) }))
    .filter((x) => x.r >= 0)
    .sort((a, b) => a.r - b.r) // stable: keeps alphabetical order within each rank
    .map((x) => x.o)
}

export function SearchSelect({
  label,
  name,
  value,
  options,
  onChange,
  placeholder = 'Select…',
  error,
  required,
  noMatchText = 'No matches',
}: Props) {
  const id = useId()
  const inputId = `field-${name}`
  const listId = `${id}-list`
  const [open, setOpen] = useState(false)
  const [query, setQuery] = useState('')
  const [active, setActive] = useState(0)
  const boxRef = useRef<HTMLDivElement>(null)
  const listRef = useRef<HTMLUListElement>(null)

  const selected = options.find((o) => o.value === value)
  const matches = useMemo(() => search(options, query), [options, query])

  function openList() {
    if (open) return
    setQuery('')
    setActive(Math.max(0, options.findIndex((o) => o.value === value)))
    setOpen(true)
  }

  function pick(option: SearchOption) {
    onChange(option.value)
    setOpen(false)
  }

  function onKeyDown(e: KeyboardEvent<HTMLInputElement>) {
    if (!open) {
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp' || e.key === 'Enter') {
        e.preventDefault()
        openList()
      }
      return
    }
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault()
      const step = e.key === 'ArrowDown' ? 1 : -1
      setActive((i) => Math.min(Math.max(i + step, 0), matches.length - 1))
    } else if (e.key === 'Enter') {
      e.preventDefault() // don't submit the form
      if (matches[active]) pick(matches[active])
    } else if (e.key === 'Escape') {
      e.preventDefault()
      e.stopPropagation() // close the list, not the popup around it
      setOpen(false)
    } else if (e.key === 'Tab') {
      setOpen(false)
    }
  }

  // Place the floating list under the field (or above it when there's no room below).
  useLayoutEffect(() => {
    if (!open) return
    const place = () => {
      const box = boxRef.current?.querySelector('input')?.getBoundingClientRect()
      const list = listRef.current
      if (!box || !list) return
      const below = window.innerHeight - box.bottom - 8
      const up = below < Math.min(LIST_MAX, 160) && box.top > below
      const height = Math.min(LIST_MAX, up ? box.top - 8 : below)
      list.style.left = `${box.left}px`
      list.style.width = `${box.width}px`
      list.style.maxHeight = `${height}px`
      list.style.top = up ? '' : `${box.bottom + 4}px`
      list.style.bottom = up ? `${window.innerHeight - box.top + 4}px` : ''
    }
    place()
    window.addEventListener('resize', place)
    window.addEventListener('scroll', place, true) // true: also when the dialog scrolls
    return () => {
      window.removeEventListener('resize', place)
      window.removeEventListener('scroll', place, true)
    }
  }, [open])

  // Keep the highlighted row visible while moving with the arrow keys.
  useEffect(() => {
    if (open) listRef.current?.querySelector<HTMLElement>(`[data-index="${active}"]`)?.scrollIntoView({ block: 'nearest' })
  }, [open, active])

  return (
    <div
      className={`field ${styles.box}`}
      ref={boxRef}
      onBlur={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget)) setOpen(false) // focus left the field
      }}
    >
      <label htmlFor={inputId}>{label}</label>
      <div className={styles.inputWrap}>
        <input
          id={inputId}
          name={name}
          role="combobox"
          aria-expanded={open}
          aria-controls={listId}
          aria-autocomplete="list"
          aria-activedescendant={open && matches[active] ? `${id}-${matches[active].value}` : undefined}
          aria-invalid={!!error}
          aria-required={required}
          autoComplete="off" // the browser's own suggestions would cover the list
          className={styles.input}
          value={open ? query : (selected?.label ?? '')}
          placeholder={open ? (selected?.label ?? 'Type to search…') : placeholder}
          onFocus={openList}
          onClick={openList}
          onChange={(e) => {
            setQuery(e.target.value)
            setActive(0)
            setOpen(true)
          }}
          onKeyDown={onKeyDown}
        />
        <svg className={styles.chevron} viewBox="0 0 20 20" width="18" height="18" aria-hidden>
          {open ? (
            <path d="M8.5 3.5a5 5 0 1 1 0 10 5 5 0 0 1 0-10Zm3.6 8.6 4.4 4.4" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
          ) : (
            <path d="m5 7.5 5 5 5-5" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
          )}
        </svg>
      </div>
      {open && (
        <ul
          id={listId}
          role="listbox"
          aria-label={label}
          className={styles.list}
          ref={listRef}
          onMouseDown={(e) => e.preventDefault()} // keep focus in the search box
        >
          {matches.length === 0 && <li className={styles.empty}>{noMatchText}</li>}
          {matches.map((o, i) => (
            <li
              key={o.value}
              id={`${id}-${o.value}`}
              data-index={i}
              role="option"
              aria-selected={o.value === value}
              className={`${styles.option} ${i === active ? styles.active : ''} ${o.value === value ? styles.selected : ''}`}
              onMouseEnter={() => setActive(i)}
              onClick={() => pick(o)}
            >
              {o.label}
            </li>
          ))}
        </ul>
      )}
      {error && <span className="field-error">{error}</span>}
    </div>
  )
}
