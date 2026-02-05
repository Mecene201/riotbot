import sqlite3
from pathlib import Path
from typing import Optional, Tuple

DB_PATH = Path("data/status.db")


class StatusStore:
    def __init__(self, path: Path = DB_PATH):
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _init_db(self):
        with sqlite3.connect(self.path) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS status (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    activity TEXT,
                    state TEXT,
                    stream_url TEXT,
                    avatar_url TEXT
                )
                """
            )
            conn.commit()

    def save(self, activity: str, state: str, stream_url: Optional[str], avatar_url: Optional[str]):
        with sqlite3.connect(self.path) as conn:
            conn.execute(
                """
                INSERT INTO status (id, activity, state, stream_url, avatar_url)
                VALUES (1, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    activity=excluded.activity,
                    state=excluded.state,
                    stream_url=excluded.stream_url,
                    avatar_url=excluded.avatar_url
                """,
                (activity, state, stream_url, avatar_url),
            )
            conn.commit()

    def load(self) -> Optional[Tuple[str, str, Optional[str], Optional[str]]]:
        with sqlite3.connect(self.path) as conn:
            cur = conn.execute("SELECT activity, state, stream_url, avatar_url FROM status WHERE id = 1")
            row = cur.fetchone()
            if not row:
                return None
            return row[0], row[1], row[2], row[3]
