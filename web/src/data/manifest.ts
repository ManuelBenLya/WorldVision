/**
 * The serving contract (serving/contract.py, ADR-0007): a manifest names the current run
 * and lists every file of every table, with paths relative to the serving folder.
 */

export const SERVING_BASE = '/serving'
export const MANIFEST_VERSION = 2

export interface ManifestFile {
  path: string
  rows: number
  partition?: string | number
}

export interface ManifestTable {
  rows: number
  partition_by: string | null
  files: ManifestFile[]
}

export interface Manifest {
  version: number
  run_id: string
  exported_at: string
  data_until_utc: string | null
  tables: Record<string, ManifestTable | undefined>
}

export class ManifestError extends Error {}

export function parseManifest(value: unknown): Manifest {
  const manifest = value as Partial<Manifest> | null
  if (!manifest || typeof manifest !== 'object' || manifest.version !== MANIFEST_VERSION) {
    throw new ManifestError(`Expected a version ${MANIFEST_VERSION} serving manifest`)
  }
  if (typeof manifest.run_id !== 'string' || typeof manifest.tables !== 'object') {
    throw new ManifestError('The serving manifest has no run or tables')
  }
  return manifest as Manifest
}

export async function fetchManifest(signal?: AbortSignal): Promise<Manifest> {
  // Revalidate every time: the manifest is the only file that changes in place.
  const response = await fetch(`${SERVING_BASE}/_manifest.json`, { cache: 'no-cache', signal })
  if (response.status === 404 || response.status === 403) {
    throw new ManifestError('There is no data in the serving layer yet')
  }
  if (!response.ok) throw new Error(`Manifest request failed: ${response.status}`)
  return parseManifest(await response.json())
}

/** The data cut-off as epoch milliseconds (UTC); the export writes it without a zone. */
export function dataUntil(manifest: Manifest): number | null {
  const value = manifest.data_until_utc
  if (!value) return null
  return Date.parse(/[zZ]|[+-]\d\d:\d\d$/.test(value) ? value : `${value}Z`)
}

/** Files of a table, optionally only those whose partition passes a test. */
export function tableFiles(
  manifest: Manifest | undefined,
  name: string,
  partition?: (value: string | number | undefined) => boolean,
): ManifestFile[] {
  const files = manifest?.tables[name]?.files ?? []
  return partition ? files.filter((file) => partition(file.partition)) : files
}
