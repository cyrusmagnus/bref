"""Small bounded-memory sequence spooling for large analysis result sets."""

from __future__ import annotations

import pickle
import tempfile
from collections.abc import Iterable, Iterator, Sequence
from pathlib import Path
from typing import Any, TypeVar

_T = TypeVar("_T")


class DiskRecordSequence(Sequence[_T]):
    def __init__(self, path: Path, count: int, directory: tempfile.TemporaryDirectory[str]) -> None:
        self._path = path
        self._count = count
        self._directory: tempfile.TemporaryDirectory[str] | None = directory

    def __len__(self) -> int:
        return self._count

    def __iter__(self) -> Iterator[_T]:
        if self._directory is None:
            raise RuntimeError("The spilled result sequence has been closed.")
        with self._path.open("rb") as source:
            while True:
                try:
                    yield pickle.load(source)
                except EOFError:
                    return

    def __getitem__(self, index):
        if isinstance(index, slice):
            return tuple(self)[index]
        if index < 0:
            index += self._count
        if not 0 <= index < self._count:
            raise IndexError(index)
        return next(value for offset, value in enumerate(self) if offset == index)

    def close(self) -> None:
        if self._directory is not None:
            self._directory.cleanup()
            self._directory = None

    def __del__(self) -> None:
        try:
            self.close()
        except OSError:
            pass


class CombinedSequence(Sequence[_T]):
    def __init__(self, *parts: Sequence[_T]) -> None:
        self._parts = parts

    def __len__(self) -> int:
        return sum(len(part) for part in self._parts)

    def __iter__(self) -> Iterator[_T]:
        for part in self._parts:
            yield from part

    def __getitem__(self, index):
        if isinstance(index, slice):
            return tuple(self)[index]
        if index < 0:
            index += len(self)
        for part in self._parts:
            if index < len(part):
                return part[index]
            index -= len(part)
        raise IndexError(index)

    def close(self) -> None:
        for part in self._parts:
            close = getattr(part, "close", None)
            if close is not None:
                close()

    def __del__(self) -> None:
        try:
            self.close()
        except OSError:
            pass


def combine_records(first: Sequence[Any], second: Sequence[Any]) -> Sequence[Any]:
    if isinstance(first, tuple) and isinstance(second, tuple):
        return first + second
    return CombinedSequence(first, second)


class SpillableRecords:
    """Keep small results in memory and spool larger sequences to a temp file."""

    def __init__(self, threshold: int = 20_000) -> None:
        if threshold < 1:
            raise ValueError("threshold must be positive.")
        self._threshold = threshold
        self._memory: list[Any] = []
        self._directory: tempfile.TemporaryDirectory[str] | None = None
        self._path: Path | None = None
        self._writer = None
        self._count = 0
        self._finished = False

    def append(self, value: Any) -> None:
        if self._finished:
            raise RuntimeError("Cannot append after finishing a spilled result sequence.")
        if self._writer is None and len(self._memory) < self._threshold:
            self._memory.append(value)
            self._count += 1
            return
        if self._writer is None:
            self._start_spill()
        pickle.dump(value, self._writer, protocol=pickle.HIGHEST_PROTOCOL)
        self._count += 1

    def extend(self, values: Iterable[_T]) -> None:
        for value in values:
            self.append(value)

    def finish(self) -> tuple[Any, ...] | DiskRecordSequence[Any]:
        if self._finished:
            raise RuntimeError("Spillable records have already been finished.")
        self._finished = True
        if self._writer is None:
            return tuple(self._memory)
        self._writer.close()
        self._writer = None
        assert self._directory is not None and self._path is not None
        result = DiskRecordSequence(self._path, self._count, self._directory)
        self._directory = None
        return result

    def close(self) -> None:
        if self._writer is not None:
            self._writer.close()
            self._writer = None
        if self._directory is not None:
            self._directory.cleanup()
            self._directory = None

    def _start_spill(self) -> None:
        self._directory = tempfile.TemporaryDirectory(prefix="bref-analysis-")
        self._path = Path(self._directory.name) / "records.pickle"
        self._writer = self._path.open("wb")
        for value in self._memory:
            pickle.dump(value, self._writer, protocol=pickle.HIGHEST_PROTOCOL)
        self._memory.clear()

    def __del__(self) -> None:
        try:
            self.close()
        except OSError:
            pass
