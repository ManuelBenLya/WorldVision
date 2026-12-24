/** Headline figures side by side. `inline` is the slim row next to a page's title. */
export function Kpis({
  inline = false,
  children,
}: {
  inline?: boolean
  children: React.ReactNode
}) {
  return <dl className={inline ? 'kpis kpis-inline' : 'kpis'}>{children}</dl>
}

export function Kpi({
  label,
  value,
  note,
}: {
  label: string
  value: string
  note?: string | undefined
}) {
  return (
    <div className="kpi">
      <dt className="kpi-label">{label}</dt>
      <dd className="kpi-value">
        {value}
        {note && <span className="kpi-note">{note}</span>}
      </dd>
    </div>
  )
}
