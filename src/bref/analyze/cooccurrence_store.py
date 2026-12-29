"""Bounded in-memory aggregation with SQLite spill for co-occurrence rows."""

from __future__ import annotations

import json
import sqlite3
import tempfile
from collections import Counter
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any, Self

from bref.analyze.language import TokenOccurrence


class SpilledCooccurrences(Sequence[Any]):
    """Re-iterable disk-backed co-occurrence results."""

    def __init__(self, store: CooccurrenceStore) -> None:
        self._store = store

    def __len__(self) -> int:
        connection = self._store._connection
        if connection is None:
            return 0
        return int(connection.execute("SELECT COUNT(*) FROM pairs").fetchone()[0])

    def __iter__(self) -> Iterator[Any]:
        if self._store._connection is None:
            raise RuntimeError("The spilled result sequence has been closed.")
        yield from self._store._read_spilled_results()

    def close(self) -> None:
        self._store.close()

    def __getitem__(self, index):
        if isinstance(index, slice):
            return tuple(self)[index]
        if index < 0:
            index += len(self)
        for position, item in enumerate(self):
            if position == index:
                return item
        raise IndexError(index)

    def __del__(self) -> None:
        self._store.close()


class CooccurrenceStore:
    """Aggregate pair observations in bounded batches, spilling merged rows to SQLite."""

    def __init__(self, spill_threshold: int = 100_000) -> None:
        if spill_threshold < 1:
            raise ValueError("spill_threshold must be positive.")
        self.spill_threshold = spill_threshold
        self.records: dict[tuple[Any, ...], dict[str, Any]] = {}
        self._context_json: dict[tuple[Any, ...], str] = {}
        self._unit_json: dict[tuple[Any, ...], str] = {}
        self._temporary_directory: tempfile.TemporaryDirectory[str] | None = None
        self._connection: sqlite3.Connection | None = None

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_exc_info: object) -> None:
        self.close()

    def __del__(self) -> None:
        try:
            self.close()
        except OSError:
            pass

    def close(self) -> None:
        if self._connection is not None:
            self._connection.close()
            self._connection = None
        if self._temporary_directory is not None:
            self._temporary_directory.cleanup()
            self._temporary_directory = None

    def add(
        self,
        key: tuple[Any, ...],
        page_id: str,
        scope: str,
        left_token: TokenOccurrence,
        right_token: TokenOccurrence,
        domain: str | None,
    ) -> None:
        row = self.records.setdefault(
            key,
            {
                "frequency": 0,
                "pages": Counter(),
                "sections": set(),
                "domains": set(),
                "contexts": set(),
                "units": set(),
            },
        )
        row["frequency"] += 1
        row["pages"][page_id] += 1
        row["units"].add((page_id, scope, left_token.section_id, left_token.block_order, left_token.sentence_order))
        row["contexts"].add((page_id, left_token.section_id, left_token.fragment_id))
        if domain:
            row["domains"].add(domain)
        for token in (left_token, right_token):
            if token.section_id:
                row["sections"].add(token.section_id)
        if len(self.records) >= self.spill_threshold:
            self._spill()

    def results(self) -> Sequence[Any]:
        if self._connection is None:
            return tuple(
                self._make_result(key, row)
                for key, row in sorted(self.records.items())
            )
        self._spill()
        return SpilledCooccurrences(self)

    @staticmethod
    def _make_result(key: tuple[Any, ...], row: dict[str, Any]):
        from bref.analyze.corpus import Cooccurrence

        return Cooccurrence(
            language=key[1],
            scope=key[4],
            window_size=key[5],
            left_term=key[8],
            right_term=key[9],
            frequency=row["frequency"],
            page_counts=tuple(sorted(row["pages"].items())),
            section_ids=tuple(sorted(row["sections"])),
            method=key[4],
            representation=key[3],
            corpus_id=key[0],
            content_scope=key[2],
            directional=key[6],
            unit_of_analysis="pair_occurrence",
            unit_frequency=row.get("unit_frequency", len(row["units"])),
            domain_frequency=row.get("domain_frequency", len(row["domains"])),
            context_refs=tuple(sorted(
                row["contexts"],
                key=lambda item: (item[0], item[1] or "", item[2] or ""),
            )),
            boundary_scope=key[7],
        )

    def _spill(self) -> None:
        if not self.records:
            return
        if self._connection is None:
            self._open_database()

        pair_rows = []
        page_rows = []
        section_rows = []
        domain_rows = []
        context_rows = []
        unit_rows = []
        for key, row in self.records.items():
            pair_key = json.dumps(key, ensure_ascii=False, separators=(",", ":"))
            pair_rows.append((
                pair_key, key[0], key[1], key[2], key[3], key[4], key[5],
                int(key[6]), key[7], key[8], key[9], row["frequency"],
            ))
            page_rows.extend((pair_key, page_id, count) for page_id, count in row["pages"].items())
            section_rows.extend((pair_key, value) for value in row["sections"])
            domain_rows.extend((pair_key, value) for value in row["domains"])
            for value in row["contexts"]:
                serialized = self._context_json.get(value)
                if serialized is None:
                    serialized = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
                    self._context_json[value] = serialized
                context_rows.append((pair_key, serialized))
            for value in row["units"]:
                serialized = self._unit_json.get(value)
                if serialized is None:
                    serialized = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
                    self._unit_json[value] = serialized
                unit_rows.append((pair_key, serialized))

        assert self._connection is not None
        with self._connection:
            self._connection.executemany(
                """INSERT INTO pairs VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(pair_key) DO UPDATE SET frequency=frequency+excluded.frequency""",
                pair_rows,
            )
            self._connection.executemany(
                """INSERT INTO pages VALUES (?, ?, ?)
                   ON CONFLICT(pair_key, page_id) DO UPDATE SET count=count+excluded.count""",
                page_rows,
            )
            self._connection.executemany("INSERT OR IGNORE INTO sections VALUES (?, ?)", section_rows)
            self._connection.executemany("INSERT OR IGNORE INTO domains VALUES (?, ?)", domain_rows)
            self._connection.executemany("INSERT OR IGNORE INTO contexts VALUES (?, ?)", context_rows)
            self._connection.executemany("INSERT OR IGNORE INTO units VALUES (?, ?)", unit_rows)
        self.records.clear()

    def _open_database(self) -> None:
        self._temporary_directory = tempfile.TemporaryDirectory(prefix="bref-cooccurrence-")
        database_path = Path(self._temporary_directory.name) / "pairs.sqlite3"
        self._connection = sqlite3.connect(database_path)
        # The database is disposable scratch data and can be rebuilt after interruption.
        self._connection.execute("PRAGMA journal_mode=OFF")
        self._connection.execute("PRAGMA synchronous=OFF")
        self._connection.execute("PRAGMA cache_size=-8192")
        self._connection.execute("PRAGMA temp_store=FILE")
        self._connection.executescript(
            """
            CREATE TABLE pairs (
                pair_key TEXT PRIMARY KEY,
                corpus_id TEXT NOT NULL,
                language TEXT NOT NULL,
                content_scope TEXT NOT NULL,
                representation TEXT NOT NULL,
                method TEXT NOT NULL,
                window_size INTEGER NOT NULL,
                directional INTEGER NOT NULL,
                boundary_scope TEXT NOT NULL,
                left_term TEXT NOT NULL,
                right_term TEXT NOT NULL,
                frequency INTEGER NOT NULL
            );
            CREATE TABLE pages (
                pair_key TEXT NOT NULL,
                page_id TEXT NOT NULL,
                count INTEGER NOT NULL,
                PRIMARY KEY (pair_key, page_id)
            ) WITHOUT ROWID;
            CREATE TABLE sections (pair_key TEXT NOT NULL, value TEXT NOT NULL, PRIMARY KEY (pair_key, value)) WITHOUT ROWID;
            CREATE TABLE domains (pair_key TEXT NOT NULL, value TEXT NOT NULL, PRIMARY KEY (pair_key, value)) WITHOUT ROWID;
            CREATE TABLE contexts (pair_key TEXT NOT NULL, value TEXT NOT NULL, PRIMARY KEY (pair_key, value)) WITHOUT ROWID;
            CREATE TABLE units (pair_key TEXT NOT NULL, value TEXT NOT NULL, PRIMARY KEY (pair_key, value)) WITHOUT ROWID;
            """
        )

    def _read_spilled_results(self):
        assert self._connection is not None
        pair_cursor = self._connection.execute(
            """SELECT pair_key, corpus_id, language, content_scope, representation,
                      method, window_size, directional, boundary_scope, left_term,
                      right_term, frequency FROM pairs
               ORDER BY corpus_id, language, content_scope, representation, method,
                        window_size, directional, boundary_scope, left_term, right_term"""
        )
        order = "p.corpus_id, p.language, p.content_scope, p.representation, p.method, p.window_size, p.directional, p.boundary_scope, p.left_term, p.right_term"
        page_cursor = iter(self._connection.execute(
            f"SELECT pages.pair_key, pages.page_id, pages.count FROM pages JOIN pairs p USING(pair_key) ORDER BY {order}, pages.page_id"
        ))
        section_cursor = iter(self._connection.execute(
            f"SELECT sections.pair_key, sections.value FROM sections JOIN pairs p USING(pair_key) ORDER BY {order}, sections.value"
        ))
        domain_cursor = iter(self._connection.execute(
            f"SELECT d.pair_key, COUNT(*) FROM domains d JOIN pairs p USING(pair_key) GROUP BY d.pair_key ORDER BY {order}"
        ))
        context_cursor = iter(self._connection.execute(
            f"SELECT contexts.pair_key, contexts.value FROM contexts JOIN pairs p USING(pair_key) ORDER BY {order}, contexts.value"
        ))
        unit_cursor = iter(self._connection.execute(
            f"SELECT u.pair_key, COUNT(*) FROM units u JOIN pairs p USING(pair_key) GROUP BY u.pair_key ORDER BY {order}"
        ))
        current = {
            "pages": next(page_cursor, None),
            "sections": next(section_cursor, None),
            "domains": next(domain_cursor, None),
            "contexts": next(context_cursor, None),
            "units": next(unit_cursor, None),
        }
        cursors = {
            "pages": page_cursor,
            "sections": section_cursor,
            "domains": domain_cursor,
            "contexts": context_cursor,
            "units": unit_cursor,
        }
        for row in pair_cursor:
            pair_key = row[0]
            values = {}
            for name in ("pages", "sections", "domains", "contexts", "units"):
                selected = []
                while current[name] is not None and current[name][0] == pair_key:
                    selected.append(current[name][1:])
                    current[name] = next(cursors[name], None)
                values[name] = selected
            key = (row[1], row[2], row[3], row[4], row[5], row[6], bool(row[7]), row[8], row[9], row[10])
            payload = {
                "frequency": row[11],
                "pages": {page_id: count for page_id, count in values["pages"]},
                "sections": {value for (value,) in values["sections"]},
                "domain_frequency": values["domains"][0][0] if values["domains"] else 0,
                "unit_frequency": values["units"][0][0] if values["units"] else 0,
                "domains": set(),
                "contexts": {tuple(json.loads(value)) for (value,) in values["contexts"]},
                "units": set(),
            }
            yield self._make_result(key, payload)
