import { Icon } from './Icon'

export function Notice({
  tone = 'info',
  children,
}: {
  tone?: 'info' | 'warning' | 'error'
  children: React.ReactNode
}) {
  return (
    <div className={`notice notice-${tone}`} role={tone === 'error' ? 'alert' : 'status'}>
      <Icon name={tone === 'info' ? 'info' : 'warning'} />
      <div>{children}</div>
    </div>
  )
}

/** What a page shows while its data loads, or when it cannot. */
export function DataState({ error, loading }: { error: Error | null; loading: boolean }) {
  if (error) {
    const empty = error.message.includes('no data')
    return (
      <Notice tone={empty ? 'warning' : 'error'}>
        {empty ? (
          <>
            There is no data in the serving layer yet. Locally, run{' '}
            <code>make backfill DAYS=7 && make backfill-gkg GKG_DAYS=7 && make dbt-build</code>.
          </>
        ) : (
          <>Could not load the data: {error.message}</>
        )}
      </Notice>
    )
  }
  return loading ? (
    <p className="loading" role="status">
      Loading data…
    </p>
  ) : null
}
