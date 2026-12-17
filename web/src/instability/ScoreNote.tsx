import type { ScoreKey } from './scores'
import { SCORE_NOTES } from './scores'

/** What a score means, under the chart that draws it. */
export function ScoreNote({ score, label }: { score: ScoreKey; label: string }) {
  return (
    <p className="score-note">
      <strong>{label}.</strong> {SCORE_NOTES[score]}
    </p>
  )
}
