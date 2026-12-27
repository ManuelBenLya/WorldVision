import { Segmented } from '../components/Segmented'

/** What the page looks at: where deadly violence is most likely, or whose news changed. */
export type List = 'risk' | 'unusual'

/** The page's one choice, at its top and again over the history: the lists, the map and
 *  the history follow it. */
export function ListButtons({ list, onList }: { list: List; onList: (list: List) => void }) {
  return (
    <Segmented
      label="What the page shows"
      hideLabel
      options={[
        { value: 'risk', label: 'Violence risk' },
        { value: 'unusual', label: 'Unusual this week' },
      ]}
      value={list}
      onChange={onList}
    />
  )
}
