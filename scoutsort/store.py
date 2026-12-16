"""Searches, scout decisions and success measures, in one SQLite file.

Only the web page calls `decide`. The agent is never given this module.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from pydantic import ValidationError

from .config import DB_FILE
from .models import AgentState, Decision

SCHEMA = """
CREATE TABLE IF NOT EXISTS searches (
    id TEXT PRIMARY KEY, created_at TEXT, minutes_to_shortlist REAL, engine TEXT, confidence INTEGER, state TEXT);
CREATE TABLE IF NOT EXISTS shown (
    search_id TEXT, player_id TEXT, league TEXT, PRIMARY KEY (search_id, player_id));
CREATE TABLE IF NOT EXISTS decisions (  -- append-only; the latest row per search and player counts
    id INTEGER PRIMARY KEY, search_id TEXT, player_id TEXT, decision TEXT, note TEXT, decided_at TEXT);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT);
"""
LATEST = "SELECT * FROM decisions WHERE id IN (SELECT MAX(id) FROM decisions GROUP BY search_id, player_id)"


class Store:
    def __init__(self, path: Path = DB_FILE):
        self.path = path
        with self._db() as db:
            db.executescript(SCHEMA)

    @contextmanager
    def _db(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self.path)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def save_search(self, search_id: str, state: AgentState, engine: str) -> None:
        """Called after every step, so a search survives a page change, a refresh or a restart.

        The time to a shortlist runs from the first save to the first finished list.
        """
        with self._db() as db:
            db.execute(
                "INSERT INTO searches (id, created_at, engine, state) VALUES (?,?,?,?) "
                "ON CONFLICT(id) DO UPDATE SET state = excluded.state, engine = excluded.engine",
                (search_id, _now(), engine, state.model_dump_json()))
            if state.shortlist is None:
                return
            db.execute("UPDATE searches SET minutes_to_shortlist = (julianday(?) - julianday(created_at)) * 1440 "
                       "WHERE id = ? AND minutes_to_shortlist IS NULL", (_now(), search_id))
            db.executemany("INSERT OR IGNORE INTO shown VALUES (?,?,?)",
                           [(search_id, c.player.id, c.player.league)
                            for c in state.shortlist.ranked + state.shortlist.limited_data])

    def load_search(self, search_id: str) -> AgentState | None:
        with self._db() as db:
            row = db.execute("SELECT state FROM searches WHERE id = ?", (search_id,)).fetchone()
        try:
            return AgentState.model_validate_json(row["state"]) if row else None
        except ValidationError:
            return None  # saved by an older version of the app

    def recent_searches(self, limit: int = 6) -> list[sqlite3.Row]:
        with self._db() as db:
            return db.execute("SELECT id, created_at, json_extract(state, '$.need.role') AS role FROM searches "
                              "WHERE json_extract(state, '$.need.role') IS NOT NULL "
                              "ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()

    def decide(self, search_id: str, player_id: str, decision: Decision | None, note: str = "") -> None:
        """None clears an earlier decision. Nothing is overwritten, so the history stays."""
        with self._db() as db:
            db.execute("INSERT INTO decisions (search_id, player_id, decision, note, decided_at) VALUES (?,?,?,?,?)",
                       (search_id, player_id, decision.value if decision else None, note, _now()))

    def decisions_for(self, search_id: str) -> dict[str, sqlite3.Row]:
        with self._db() as db:
            rows = db.execute(f"SELECT * FROM ({LATEST}) WHERE search_id = ? AND decision IS NOT NULL", (search_id,))
            return {r["player_id"]: r for r in rows}

    def all_decisions(self) -> list[sqlite3.Row]:
        with self._db() as db:
            return db.execute(
                f"SELECT d.*, json_extract(s.state, '$.need.role') AS role FROM ({LATEST}) d "
                "JOIN searches s ON s.id = d.search_id WHERE decision IS NOT NULL ORDER BY decided_at DESC").fetchall()

    def past_decisions(self, except_search: str) -> dict[str, str]:
        """Earlier decisions in words, for the note on a player's card."""
        return {r["player_id"]: f"“{r['decision']}” on {r['decided_at'][:10]}"
                for r in reversed(self.all_decisions()) if r["search_id"] != except_search}

    def rate(self, search_id: str, confidence: int) -> None:
        with self._db() as db:
            db.execute("UPDATE searches SET confidence = ? WHERE id = ?", (confidence, search_id))

    def rating(self, search_id: str) -> int | None:
        with self._db() as db:
            row = db.execute("SELECT confidence FROM searches WHERE id = ?", (search_id,)).fetchone()
            return row["confidence"] if row else None

    def get_view(self, key: str, default):
        """What the scout last picked, typed or opened in one widget."""
        saved = self.get_setting(f"view:{key}", "")
        return json.loads(saved) if saved else default

    def set_view(self, key: str, value) -> None:
        self.set_setting(f"view:{key}", json.dumps(value))

    def get_setting(self, key: str, default: str) -> str:
        with self._db() as db:
            row = db.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
            return row["value"] if row else default

    def set_setting(self, key: str, value: str) -> None:
        with self._db() as db:
            db.execute("INSERT OR REPLACE INTO settings VALUES (?,?)", (key, value))

    def measures(self, usual_leagues: list[str]) -> dict[str, tuple[float | None, int]]:
        """Measure -> (value, how many searches or players it is based on)."""
        with self._db() as db:
            times = [r[0] for r in db.execute("SELECT minutes_to_shortlist FROM searches "
                                             "WHERE minutes_to_shortlist IS NOT NULL")]
            ratings = [r[0] for r in db.execute("SELECT confidence FROM searches WHERE confidence IS NOT NULL")]
            # Searches without any decision are unfinished, so they don't lower the share.
            shown = db.execute("SELECT COUNT(*) FROM shown WHERE search_id IN "
                               f"(SELECT search_id FROM ({LATEST}) WHERE decision IS NOT NULL)").fetchone()[0]
            forward = [r[0] for r in db.execute(
                f"SELECT shown.league FROM ({LATEST}) d JOIN shown USING (search_id, player_id) WHERE d.decision IN (?,?)",
                (Decision.SELECTED.value, Decision.WATCH.value))]
        outside = sum(league not in usual_leagues for league in forward)
        return {
            "minutes_to_shortlist": (sum(times) / len(times) if times else None, len(times)),
            "share_taken_forward": (len(forward) / shown if shown else None, shown),
            "share_outside_usual_leagues": (outside / len(forward) if forward else None, len(forward)),
            "confidence": (sum(ratings) / len(ratings) if ratings else None, len(ratings)),
        }


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")
