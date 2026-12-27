import { Bone, BoneText } from '../components/Skeleton'

/** A story's details while they load, under the button that closes them. */
export function StorySkeleton() {
  return (
    <div className="sheen" aria-hidden="true">
      <div className="bone-title">
        <BoneText lines={3} />
      </div>
      <Bone width="55%" />
      <Bone className="bone-block" height="11rem" />
      <Bone className="bone-block" height="var(--control)" />
      <Bone className="bone-block" height="5.4rem" />
      <div className="bone-facts">
        {['70%', '45%', '80%', '38%'].map((width) => (
          <span key={width}>
            <Bone width="3.5rem" />
            <Bone width={width} />
          </span>
        ))}
      </div>
    </div>
  )
}

/** The rows of a list of stories: a dot, a headline and where it is from. */
export function StoryRowsSkeleton({ rows }: { rows: number }) {
  return (
    <ol className="top-stories bone-stories" aria-hidden="true">
      {Array.from({ length: rows }, (_, i) => (
        <li key={i}>
          <Bone className="bone-dot" />
          <span className="story-line">
            <BoneText lines={2} />
            <Bone width={`${72 + ((i * 17) % 26)}%`} />
          </span>
        </li>
      ))}
    </ol>
  )
}
