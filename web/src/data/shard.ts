const HEX = '0123456789abcdef'
export const STORY_ID = /^[0-9a-f]{16}$/

/**
 * The detail shard (0-63) of a story, as the dbt macro story_shard computes it
 * (transform/macros/serving.sql): change both together.
 */
export function storyShard(storyId: string): number {
  if (!STORY_ID.test(storyId)) throw new Error(`Not a story id: ${storyId}`)
  return HEX.indexOf(storyId.charAt(0)) * 4 + (HEX.indexOf(storyId.charAt(1)) % 4)
}
