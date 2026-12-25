from __future__ import annotations

import logging
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

from .normalize import is_similar_title, normalize_title, title_hash

log = logging.getLogger(__name__)

SCHEMA = """
CREATE TABLE IF NOT EXISTS videos (
    video_id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    channel TEXT,
    views INTEGER,
    duration_sec INTEGER,
    published_at TEXT,
    category TEXT,
    description TEXT,
    url TEXT,
    fetched_at TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    title_hash TEXT NOT NULL,
    normalized_title TEXT NOT NULL,
    notes TEXT
);
CREATE INDEX IF NOT EXISTS idx_videos_status ON videos(status);
CREATE INDEX IF NOT EXISTS idx_videos_hash ON videos(title_hash);

CREATE TABLE IF NOT EXISTS runs (
    run_id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_dir TEXT NOT NULL,
    video_id TEXT REFERENCES videos(video_id),
    topic TEXT NOT NULL,
    status TEXT NOT NULL,
    final_mp4 TEXT,
    created_at TEXT NOT NULL,
    decided_at TEXT,
    human_notes TEXT
);
CREATE INDEX IF NOT EXISTS idx_runs_video ON runs(video_id);
CREATE INDEX IF NOT EXISTS idx_runs_status ON runs(status);

CREATE TABLE IF NOT EXISTS reviews (
    review_id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER NOT NULL REFERENCES runs(run_id),
    action TEXT NOT NULL,
    prompt TEXT,
    response TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_reviews_run ON reviews(run_id);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class HistoryDB:
    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _init_schema(self) -> None:
        with self._conn() as conn:
            conn.executescript(SCHEMA)
            # Миграция: колонки для pick
            for col_def in (
                "picked_at TEXT",
                "picked_topic_ru TEXT",
                "picked_angle_ru TEXT",
                "picked_rationale TEXT",
            ):
                try:
                    conn.execute(f"ALTER TABLE videos ADD COLUMN {col_def}")
                except sqlite3.OperationalError:
                    pass  # уже есть

    @contextmanager
    def _conn(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    # ---- videos ----

    def upsert_video(self, **fields) -> None:
        if not fields.get("video_id"):
            raise ValueError("video_id is required")
        title = fields.get("title") or ""
        fields.setdefault("fetched_at", _now())
        fields["title_hash"] = title_hash(title)
        fields["normalized_title"] = normalize_title(title)
        cols = list(fields.keys())
        placeholders = ",".join("?" for _ in cols)
        updates = ",".join(f"{c}=excluded.{c}" for c in cols if c != "video_id")
        with self._conn() as conn:
            conn.execute(
                f"INSERT INTO videos ({','.join(cols)}) VALUES ({placeholders}) "
                f"ON CONFLICT(video_id) DO UPDATE SET {updates}",
                [fields[c] for c in cols],
            )

    def get_video(self, video_id: str) -> dict | None:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT * FROM videos WHERE video_id=?", (video_id,)
            ).fetchone()
            return dict(row) if row else None

    def list_videos(self, status: str | None = None, limit: int = 200) -> list[dict]:
        with self._conn() as conn:
            if status:
                rows = conn.execute(
                    "SELECT * FROM videos WHERE status=? ORDER BY fetched_at DESC LIMIT ?",
                    (status, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM videos ORDER BY fetched_at DESC LIMIT ?",
                    (limit,),
                ).fetchall()
            return [dict(r) for r in rows]

    def set_video_status(self, video_id: str, status: str, notes: str | None = None) -> None:
        with self._conn() as conn:
            if notes is None:
                conn.execute(
                    "UPDATE videos SET status=? WHERE video_id=?", (status, video_id)
                )
            else:
                conn.execute(
                    "UPDATE videos SET status=?, notes=? WHERE video_id=?",
                    (status, notes, video_id),
                )

    def set_video_pick(
        self,
        video_id: str,
        topic_ru: str,
        angle_ru: str,
        rationale: str,
    ) -> None:
        with self._conn() as conn:
            conn.execute(
                "UPDATE videos SET status='picked', picked_at=?, "
                "picked_topic_ru=?, picked_angle_ru=?, picked_rationale=? "
                "WHERE video_id=?",
                (_now(), topic_ru, angle_ru, rationale, video_id),
            )

    def reset_rejected(self) -> int:
        """Вернуть все rejected_filter обратно в pending.
        Возвращает количество восстановленных записей.
        """
        with self._conn() as conn:
            cur = conn.execute(
                "UPDATE videos SET status='pending', notes=NULL "
                "WHERE status='rejected_filter'"
            )
            return cur.rowcount
        
    def delete_video(self, video_id: str) -> int:
        with self._conn() as conn:
            cur = conn.execute("DELETE FROM videos WHERE video_id=?", (video_id,))
            return cur.rowcount

    def find_similar_accepted(self, title: str, threshold: float = 0.85) -> list[dict]:
        """Уже сделанные (accepted) ролики с похожим названием — для дедупа."""
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM videos WHERE status='accepted'"
            ).fetchall()
        return [dict(r) for r in rows if is_similar_title(title, r["title"], threshold)]

    # ---- runs ----

    def create_run(self, run_dir: str, video_id: str | None, topic: str) -> int:
        with self._conn() as conn:
            cur = conn.execute(
                "INSERT INTO runs (run_dir, video_id, topic, status, created_at) "
                "VALUES (?,?,?,?,?)",
                (run_dir, video_id, topic, "producing", _now()),
            )
            return int(cur.lastrowid)

    def update_run(self, run_id: int, **fields) -> None:
        if not fields:
            return
        cols = list(fields.keys())
        assignments = ",".join(f"{c}=?" for c in cols)
        with self._conn() as conn:
            conn.execute(
                f"UPDATE runs SET {assignments} WHERE run_id=?",
                [*[fields[c] for c in cols], run_id],
            )

    def get_run(self, run_id: int) -> dict | None:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT * FROM runs WHERE run_id=?", (run_id,)
            ).fetchone()
            return dict(row) if row else None

    def list_runs(self, status: str | None = None, limit: int = 200) -> list[dict]:
        with self._conn() as conn:
            if status:
                rows = conn.execute(
                    "SELECT * FROM runs WHERE status=? ORDER BY run_id DESC LIMIT ?",
                    (status, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM runs ORDER BY run_id DESC LIMIT ?", (limit,)
                ).fetchall()
            return [dict(r) for r in rows]

    # ---- reviews ----

    def add_review(
        self,
        run_id: int,
        action: str,
        prompt: str | None = None,
        response: str | None = None,
    ) -> int:
        with self._conn() as conn:
            cur = conn.execute(
                "INSERT INTO reviews (run_id, action, prompt, response, created_at) "
                "VALUES (?,?,?,?,?)",
                (run_id, action, prompt, response, _now()),
            )
            return int(cur.lastrowid)

    def get_reviews(self, run_id: int) -> list[dict]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM reviews WHERE run_id=? ORDER BY review_id ASC", (run_id,)
            ).fetchall()
            return [dict(r) for r in rows]