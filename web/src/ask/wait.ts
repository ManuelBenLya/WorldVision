/**
 * What the chat is doing `seconds` after the question. The API answers once, when it has
 * finished (ADR-0014), so these are the steps of ask/chat.py at the times they usually
 * start: 3 in 4 answers are written in 20 seconds, and 1 in 10 takes longer than 24.
 */
export function waitStep(seconds: number): string {
  if (seconds < 3) return 'Understanding your question'
  if (seconds < 6) return 'Searching the week’s headlines'
  if (seconds < 27) return 'Writing the answer from the stories found'
  return 'Still writing: this one takes longer than usual'
}

/** How many headlines the wait goes through before it starts again. */
const HEADLINES = 12

/** The headlines to read meanwhile: those after the `listed` ones, which the reader has
 *  just had in front, or all of them when there are no more. */
export function headlinesToRead<T>(shown: T[], listed: number): T[] {
  const rest = shown.slice(listed, listed + HEADLINES)
  return rest.length > 0 ? rest : shown.slice(0, HEADLINES)
}
