import { useEffect, useState } from 'react'
import { MultiSelect } from '../components/MultiSelect'
import { Segmented } from '../components/Segmented'
import { fmtInt } from '../format'
import { TOP_N, WINDOWS } from './filters'
import type { MapFilters } from './filters'

export interface FilterBarProps {
  filters: MapFilters
  update: (change: Partial<MapFilters>) => void
  typeOptions: { value: string; label: string }[]
  selectedTypes: string[]
  colourOptions: { value: string; label: string }[]
  selectedColoured: string[]
  countryOptions: { value: string; label: string }[]
  /** On a phone the time window stays over the map and the rest opens in a dialog. */
  onPhone?: boolean
  /** The form was submitted: the phone's button, or the keyboard's search key. */
  onDone?: () => void
  children?: React.ReactNode
}

/** The time window, the filter readers change most. `short` for the phone's narrow bar. */
export function WindowPicker({
  filters,
  update,
  short = false,
}: Pick<FilterBarProps, 'filters' | 'update'> & { short?: boolean }) {
  return (
    <Segmented
      label="Time window"
      hideLabel={short}
      options={WINDOWS.map((w) =>
        short
          ? { value: w.key, label: w.key, fullName: w.label }
          : { value: w.key, label: w.label },
      )}
      value={filters.window}
      onChange={(window) => {
        update({ window })
      }}
    />
  )
}

/**
 * How the stories are drawn, not which ones: under the map on a wide screen, with the
 * filters in the phone's dialog.
 */
export function DisplayControls({
  filters,
  update,
  colourOptions,
  selectedColoured,
  onPhone = false,
}: Pick<FilterBarProps, 'filters' | 'update' | 'colourOptions' | 'selectedColoured' | 'onPhone'>) {
  return (
    <>
      <Segmented
        label="Colour by"
        options={[
          {
            value: 'topics',
            label: 'Topics',
            title: 'Colour politics, economy and culture',
          },
          {
            value: 'events',
            label: 'Events',
            title: 'Colour conflict, protests and cooperation confirmed by their events',
          },
        ]}
        value={filters.colourBy}
        onChange={(colourBy) => {
          update({ colourBy })
        }}
      />
      {filters.colourBy === 'topics' && (
        <MultiSelect
          label="Coloured types"
          options={colourOptions}
          selected={selectedColoured}
          onChange={(coloured) => {
            update({ coloured })
          }}
          placeholder="None"
          inline={onPhone}
        />
      )}
      <Segmented
        label="Draw as"
        options={[
          { value: 'stories', label: 'Stories' },
          { value: 'density', label: 'Density' },
        ]}
        value={filters.view}
        onChange={(view) => {
          update({ view })
        }}
      />
      <label className="field">
        <span className="field-label">Maximum stories</span>
        <select
          value={filters.topN}
          onChange={(e) => {
            update({ topN: Number(e.target.value) })
          }}
        >
          {[250, 500, TOP_N.default, 1000, 2000, 3000, TOP_N.max].map((n) => (
            <option key={n} value={n}>
              {fmtInt(n)}
            </option>
          ))}
        </select>
      </label>
      <label className="toggle" title="Useful with violent content.">
        <input
          type="checkbox"
          checked={filters.blurImages}
          onChange={(e) => {
            update({ blurImages: e.target.checked })
          }}
        />
        Blur images
      </label>
    </>
  )
}

export function FilterBar({
  filters,
  update,
  typeOptions,
  selectedTypes,
  colourOptions,
  selectedColoured,
  countryOptions,
  onPhone = false,
  onDone,
  children,
}: FilterBarProps) {
  // Typing updates the URL a moment after the last key, not on every key.
  const [query, setQuery] = useState(filters.query)
  // A search that changed elsewhere (a reset, going back) replaces what is typed; our own
  // coming back does not, or it would undo the keys pressed meanwhile.
  const [inUrl, setInUrl] = useState(filters.query)
  const [sent, setSent] = useState(filters.query)
  if (filters.query !== inUrl) {
    setInUrl(filters.query)
    if (filters.query !== sent) setQuery(filters.query)
    setSent(filters.query)
  }
  const send = () => {
    setSent(query)
    update({ query })
  }
  useEffect(() => {
    if (query === filters.query) return
    const timer = setTimeout(send, 300)
    return () => {
      clearTimeout(timer)
    }
  })
  return (
    <form
      className="filter-bar"
      aria-label="Map filters"
      onSubmit={(e) => {
        e.preventDefault()
        // Not a moment later: the form may be about to close.
        if (query !== filters.query) send()
        onDone?.()
      }}
    >
      {!onPhone && <WindowPicker filters={filters} update={update} />}
      <MultiSelect
        label="News types"
        options={typeOptions}
        selected={selectedTypes}
        onChange={(types) => {
          update({ types })
        }}
        placeholder="None"
        inline={onPhone}
      />
      <MultiSelect
        label="Countries"
        options={countryOptions}
        selected={filters.countries}
        onChange={(countries) => {
          update({ countries })
        }}
        inline={onPhone}
      />
      <label className="field">
        <span className="field-label">Search headlines</span>
        <input
          type="search"
          placeholder="e.g. ceasefire, election…"
          value={query}
          onChange={(e) => {
            setQuery(e.target.value)
          }}
        />
      </label>
      <label
        className="toggle"
        title="23% of events only name the country: they would all be drawn at its centre."
      >
        <input
          type="checkbox"
          checked={filters.includeCountryLevel}
          onChange={(e) => {
            update({ includeCountryLevel: e.target.checked })
          }}
        />
        Country-level stories
      </label>
      {onPhone && (
        <DisplayControls
          filters={filters}
          update={update}
          colourOptions={colourOptions}
          selectedColoured={selectedColoured}
          onPhone
        />
      )}
      {children}
    </form>
  )
}
