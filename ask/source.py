"""The chat's stories as the pipeline last exported them (ADR-0014).

Every transformation run exports ``marts.srv_ask_stories`` to the lake's private ``ask/``
prefix, under the serving contract: a run of Parquet files and ``ask/_manifest.json``
naming it. A warm function keeps the index in memory and looks at the manifest again
every few minutes; a new run is loaded once, by the next question that needs it.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from collections.abc import Callable

import pyarrow as pa

from ask.index import COLUMNS, StoryIndex
from ingestion.lake import Lake
from serving.contract import ASK_PREFIX, MANIFEST, join

log = logging.getLogger(__name__)

CHECK_EVERY_SECONDS = 300.0


class NoStories(RuntimeError):
    """The export has not written the chat's stories yet."""


class IndexSource:
    def __init__(
        self,
        lake: Lake,
        *,
        prefix: str = ASK_PREFIX,
        check_every: float = CHECK_EVERY_SECONDS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.lake, self.prefix = lake, prefix
        self.check_every, self.clock = check_every, clock
        self.run_id: str | None = None
        self.data_until: str | None = None
        self._index: StoryIndex | None = None
        self._checked = float("-inf")
        self._lock = threading.Lock()

    def get(self) -> StoryIndex:
        with self._lock:
            if self._index is None or self.clock() - self._checked >= self.check_every:
                self._refresh()
            assert self._index is not None
            return self._index

    def _refresh(self) -> None:
        try:
            manifest = json.loads(self.lake.read_bytes(join(self.prefix, MANIFEST)))
        except FileNotFoundError as exc:
            if self._index is None:
                raise NoStories("no ask/_manifest.json yet: run the export") from exc
            return
        self._checked = self.clock()
        if manifest["run_id"] == self.run_id:
            return
        files = manifest["tables"]["stories"]["files"]
        if not files:
            if self._index is None:
                raise NoStories(f"run {manifest['run_id']} has no stories")
            return
        table = pa.concat_tables(
            [
                self.lake.read_parquet(join(self.prefix, f["path"]), columns=list(COLUMNS))
                for f in files
            ],
            promote_options="default",
        )
        self._index = StoryIndex(table)
        self.run_id, self.data_until = manifest["run_id"], manifest.get("data_until_utc")
        log.info("Loaded %d stories of run %s", self._index.n, self.run_id)
