/** A table that scrolls in its own box. The box takes the focus, so the arrow keys scroll
 *  it, and has a name, so a screen reader says what it is. */
export function TableScroll({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="table-scroll" role="region" aria-label={label} tabIndex={0}>
      <table>{children}</table>
    </div>
  )
}
