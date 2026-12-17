"""The news chat ("Ask the news"): answers a visitor's question about the map's last 7
days from its stories, in the language of the question, citing every story it uses.

- ``index``: the stories of the window with their headlines, place, type, importance
  and the vector of their representative headline, and the search over them.
- ``router``: an LLM turns the question (and the conversation so far) into a search:
  countries, regions, news types, days and search words.
- ``answer``: the answering LLM writes one point per story, each citing it, and a note
  for what the headlines cannot tell; ``check`` refuses an answer that breaks the rules.

How its answering model was chosen: ``validation/ask/PROTOCOL.md``.
"""
