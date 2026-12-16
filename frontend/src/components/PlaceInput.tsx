import { useEffect, useId, useState, type KeyboardEvent } from 'react'
import { searchPlaces, type Place } from '../api'

interface Props {
  label: string
  name: string
  value: Place | null
  placeholder: string
  onChange: (place: Place | null) => void
}

export default function PlaceInput({ label, name, value, placeholder, onChange }: Props) {
  const id = useId()
  const [text, setText] = useState(value?.label ?? '')
  const [results, setResults] = useState<Place[]>([])
  const [open, setOpen] = useState(false)
  const [active, setActive] = useState(0)
  const [searchError, setSearchError] = useState('')
  const [shownValue, setShownValue] = useState(value)

  // When the parent picks a place (e.g. the first match on submit), show its label.
  if (value !== shownValue) {
    setShownValue(value)
    if (value) setText(value.label)
  }

  const query = text.trim()
  const searching = query.length >= 3 && query !== value?.label

  useEffect(() => {
    if (!searching) return
    const controller = new AbortController()
    const timer = setTimeout(() => {
      searchPlaces(query, controller.signal)
        .then((places) => {
          setResults(places)
          setActive(0)
          setSearchError('')
        })
        .catch((e: unknown) => {
          if (!controller.signal.aborted)
            setSearchError(e instanceof Error ? e.message : 'Address search failed.')
        })
    }, 250)
    return () => {
      clearTimeout(timer)
      controller.abort()
    }
  }, [query, searching])

  function choose(place: Place) {
    onChange(place)
    setText(place.label)
    setOpen(false)
  }

  function onKeyDown(e: KeyboardEvent<HTMLInputElement>) {
    if (!open || results.length === 0) return
    if (e.key === 'ArrowDown') {
      e.preventDefault()
      setActive((i) => (i + 1) % results.length)
    } else if (e.key === 'ArrowUp') {
      e.preventDefault()
      setActive((i) => (i - 1 + results.length) % results.length)
    } else if (e.key === 'Enter') {
      e.preventDefault()
      choose(results[active])
    } else if (e.key === 'Escape') {
      setOpen(false)
    }
  }

  const showList = open && searching && results.length > 0

  return (
    <div className="relative">
      <label htmlFor={id} className="mb-1 block text-xs font-medium text-slate-600">
        {label}
      </label>
      <input
        id={id}
        name={name}
        type="text"
        autoComplete="off"
        role="combobox"
        aria-autocomplete="list"
        aria-expanded={showList}
        aria-controls={showList ? `${id}-list` : undefined}
        aria-activedescendant={showList ? `${id}-opt-${active}` : undefined}
        placeholder={placeholder}
        value={text}
        onChange={(e) => {
          setText(e.target.value)
          setOpen(true)
          if (value) onChange(null)
        }}
        onFocus={() => setOpen(true)}
        onBlur={() => setOpen(false)}
        onKeyDown={onKeyDown}
        className="w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm outline-none focus:border-blue-600 focus:ring-2 focus:ring-blue-200"
      />
      {showList && (
        <ul
          id={`${id}-list`}
          role="listbox"
          aria-label={`${label} suggestions`}
          className="absolute z-20 mt-1 max-h-64 w-full overflow-auto rounded-md border border-slate-200 bg-white py-1 text-sm shadow-lg"
        >
          {results.map((place, i) => (
            <li
              key={place.label}
              id={`${id}-opt-${i}`}
              role="option"
              aria-selected={i === active}
              onMouseDown={(e) => {
                e.preventDefault()
                choose(place)
              }}
              onMouseEnter={() => setActive(i)}
              className={`cursor-pointer px-3 py-1.5 ${i === active ? 'bg-slate-100' : ''}`}
            >
              {place.label}
            </li>
          ))}
        </ul>
      )}
      {searchError && (
        <p role="alert" className="mt-1 text-xs text-red-700">
          {searchError}
        </p>
      )}
    </div>
  )
}
