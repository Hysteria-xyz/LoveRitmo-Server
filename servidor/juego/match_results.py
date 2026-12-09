"""Historial local de partidas; no reproduce la economia del servidor original."""
import sqlite3
import time


class MatchResults:
    def __init__(self, path=":memory:"):
        self.owned = not isinstance(path, sqlite3.Connection)
        self.connection = sqlite3.connect(path) if self.owned else path
        self.connection.execute("""CREATE TABLE IF NOT EXISTS match_results (
            match_id TEXT PRIMARY KEY, account INTEGER NOT NULL, song_id INTEGER NOT NULL,
            mode INTEGER NOT NULL, score INTEGER NOT NULL, judgements INTEGER NOT NULL,
            finished_at REAL NOT NULL)""")
        self.connection.commit()

    def save(self, match_id, song_id, mode, score, judgements, account=1):
        with self.connection:
            self.connection.execute("INSERT OR IGNORE INTO match_results VALUES (?, ?, ?, ?, ?, ?, ?)",
                                    (match_id, account, song_id, mode, score, judgements, time.time()))

    def close(self):
        if self.owned:
            self.connection.close()
