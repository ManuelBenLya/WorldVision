/// <reference lib="webworker" />
import { readParquet } from './decode'

export interface DecodeRequest {
  id: number
  file: ArrayBuffer
}

export type DecodeResponse = { id: number; rows: unknown[] } | { id: number; error: string }

// Decodes Parquet files off the main thread (parquet.ts sends them here).
self.onmessage = async ({ data }: MessageEvent<DecodeRequest>) => {
  let response: DecodeResponse
  try {
    response = { id: data.id, rows: await readParquet(data.file) }
  } catch (error) {
    response = { id: data.id, error: error instanceof Error ? error.message : String(error) }
  }
  self.postMessage(response)
}
