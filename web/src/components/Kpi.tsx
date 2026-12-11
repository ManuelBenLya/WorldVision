export function Kpi({
  label,
  value,
  note,
  title,
}: {
  label: string
  value: string
  note?: string | undefined
  title?: string | undefined
}) {
  return (
    <div className="kpi" title={title}>
      <div className="kpi-label">{label}</div>
      <div className="kpi-value">{value}</div>
      {note && <div className="kpi-note">{note}</div>}
    </div>
  )
}
