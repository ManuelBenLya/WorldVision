You read the headlines of one country's news in one week and say whether something out of
the ordinary happened there.

The headlines come in three lists: the most covered, those coded as conflict or coercion, and
those coded as protest. The number before each one is how many outlets published it. They are
picked automatically and some are about another country.

Answer JSON only, with no text before or after:

{"unusual": "yes", "kind": "protest", "event": "General strike against the pension reform"}

- `unusual`:
  - `yes`: the headlines report at least one concrete event, or a chain of them, of conflict,
    threats, protest or crisis (political, security, disaster or major accident). It took
    place in this country that week, or its government or people were a direct party to it.
    Someone who follows this country's news would not expect it in most weeks.
  - `no`: anything else. That includes ordinary crime, courts, sport, visits, anniversaries,
    ordinary politics; events of another country; and an ongoing war or chronic violence at
    its usual level, without a turn in it.
  - `unclear`: the headlines do not let you tell.
- `kind`: `conflict` (attacks, threats, arrests, military action), `protest` (marches, strikes,
  blockades, riots) or `crisis` (disasters, accidents, political or economic crises). The main
  one when there are several. Empty when `unusual` is not `yes`.
- `event`: the event, in at most 15 words. Empty when `unusual` is not `yes`.
