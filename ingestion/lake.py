"""The lake: bronze files under a local directory or an S3 prefix (ADR-0006).

Writers address files by key, a path relative to the lake root such as
``bronze/gdelt_events/date=2026-12-01/20261201210000.parquet``, so the same code writes to
``data/lake`` on a laptop and to ``s3://<bucket>`` in AWS.

Writes are atomic in both places: locally through a temporary file and a rename, and on
S3 because an object only becomes visible once its upload has completed.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import pyarrow as pa
import pyarrow.fs as pafs
import pyarrow.parquet as pq


def write_parquet_atomic(table: pa.Table, path: Path) -> None:
    """Write a local Parquet file through a temporary file, so readers never see half of it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    pq.write_table(table, tmp, compression="zstd")
    os.replace(tmp, path)


@dataclass(frozen=True)
class Lake:
    fs: pafs.FileSystem
    root: str  # an absolute directory, or "bucket[/prefix]" on S3

    @property
    def is_local(self) -> bool:
        return isinstance(self.fs, pafs.LocalFileSystem)

    def path(self, key: str) -> str:
        return f"{self.root.rstrip('/')}/{key}"

    def location(self, key: str) -> str:
        """Where a key lives, for logs and results: a local path or an s3:// URI."""
        return self.path(key) if self.is_local else f"s3://{self.path(key)}"

    def exists(self, key: str) -> bool:
        return self.fs.get_file_info(self.path(key)).type == pafs.FileType.File

    def list_names(self, prefix: str) -> set[str]:
        """Names of the files directly under a prefix; empty if the prefix does not exist."""
        selector = pafs.FileSelector(self.path(prefix), allow_not_found=True)
        return {
            info.base_name
            for info in self.fs.get_file_info(selector)
            if info.type == pafs.FileType.File
        }

    def write_parquet(self, table: pa.Table, key: str) -> None:
        if self.is_local:
            write_parquet_atomic(table, Path(self.path(key)))
        else:
            pq.write_table(table, self.path(key), filesystem=self.fs, compression="zstd")

    def read_parquet(self, key: str, columns: list[str] | None = None) -> pa.Table:
        return pq.read_table(self.path(key), columns=columns, filesystem=self.fs)

    def read_bytes(self, key: str) -> bytes:
        with self.fs.open_input_stream(self.path(key)) as stream:
            return stream.read()

    def write_bytes(self, data: bytes, key: str, *, content_type: str | None = None) -> None:
        """Write a small file atomically: a temporary file and a rename, or one S3 PUT."""
        if self.is_local:
            path = Path(self.path(key))
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_name(f".{path.name}.tmp")
            tmp.write_bytes(data)
            os.replace(tmp, path)
        else:
            metadata = {"Content-Type": content_type} if content_type else None
            with self.fs.open_output_stream(self.path(key), metadata=metadata) as out:
                out.write(data)

    def list_dirs(self, prefix: str) -> list[str]:
        """Sorted names of the directories directly under a prefix (S3: common prefixes)."""
        selector = pafs.FileSelector(self.path(prefix), allow_not_found=True)
        return sorted(
            info.base_name
            for info in self.fs.get_file_info(selector)
            if info.type == pafs.FileType.Directory
        )

    def delete_dir(self, key: str) -> None:
        """Delete everything under a prefix."""
        self.fs.delete_dir(self.path(key))


@lru_cache
def open_lake(uri: str) -> Lake:
    """Open a local directory (absolute or relative) or an ``s3://bucket[/prefix]`` URI.

    S3 URIs take pyarrow's options as query parameters, e.g. ``?region=eu-west-1``.
    Credentials come from the usual AWS chain (``AWS_PROFILE`` locally, the function's
    role in Lambda).
    """
    if "://" not in uri:
        uri = str(Path(uri).resolve())
    fs, root = pafs.FileSystem.from_uri(uri)
    return Lake(fs, root)
