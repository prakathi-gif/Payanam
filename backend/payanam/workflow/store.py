"""Saved trips and runs, in one SQLite file. Checkpoints live beside it."""
import sqlite3
import threading
from datetime import datetime
from pathlib import Path

from ..config import DATA, setting
from ..core.models import Trip


class StaleTrip(RuntimeError):
    """Someone saved a newer version of this trip while we were working."""


def app_dir() -> Path:
    path = Path(setting("PAYANAM_DATA_DIR") or DATA / "app")
    path.mkdir(parents=True, exist_ok=True)
    return path


class Store:
    def __init__(self, path: Path | None = None):
        self.lock = threading.Lock()
        self.db = sqlite3.connect(path or app_dir() / "payanam.sqlite3", check_same_thread=False)
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS trips(id TEXT PRIMARY KEY, data TEXT NOT NULL, updated TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS runs(id TEXT PRIMARY KEY, kind TEXT NOT NULL, trip_id TEXT, created TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS owners(trip_id TEXT PRIMARY KEY, owner TEXT NOT NULL);
        """)

    def save_trip(self, trip_id: str, trip: Trip, replaces: int | None = None) -> None:
        """replaces is the version we started from, so no update is lost."""
        now = datetime.now().isoformat(timespec="seconds")
        with self.lock, self.db:
            row = self.db.execute("SELECT data FROM trips WHERE id=?", (trip_id,)).fetchone()
            if row:
                saved = Trip.model_validate_json(row[0])
                if saved == trip:
                    return  # the same step ran again after a restart
                if saved.version != replaces:
                    raise StaleTrip("This trip has changed since the repair started.")
            self.db.execute("INSERT OR REPLACE INTO trips VALUES(?,?,?)", (trip_id, trip.model_dump_json(), now))

    def trip(self, trip_id: str) -> Trip | None:
        with self.lock:
            row = self.db.execute("SELECT data FROM trips WHERE id=?", (trip_id,)).fetchone()
        return Trip.model_validate_json(row[0]) if row else None

    def trips(self, owner: str | None = None) -> list[tuple[str, Trip, str]]:
        """All trips, or only those of one visitor of the public website."""
        mine, who = (" WHERE id IN (SELECT trip_id FROM owners WHERE owner=?)", (owner,)) if owner else ("", ())
        with self.lock:
            rows = self.db.execute(f"SELECT id, data, updated FROM trips{mine} ORDER BY updated DESC", who).fetchall()
        return [(i, Trip.model_validate_json(d), u) for i, d, u in rows]

    def set_owner(self, trip_id: str, owner: str) -> None:
        with self.lock, self.db:
            self.db.execute("INSERT INTO owners VALUES(?,?)", (trip_id, owner))

    def owns(self, owner: str, trip_id: str) -> bool:
        with self.lock:
            return self.db.execute("SELECT 1 FROM owners WHERE trip_id=? AND owner=?", (trip_id, owner)).fetchone() is not None

    def add_run(self, run_id: str, kind: str, trip_id: str | None) -> None:
        with self.lock, self.db:
            self.db.execute("INSERT INTO runs VALUES(?,?,?,?)",
                            (run_id, kind, trip_id, datetime.now().isoformat(timespec="seconds")))

    def run(self, run_id: str) -> dict | None:
        with self.lock:
            row = self.db.execute("SELECT id, kind, trip_id FROM runs WHERE id=?", (run_id,)).fetchone()
        return dict(zip(("id", "kind", "trip_id"), row)) if row else None

    def recent_runs(self, limit: int = 20) -> list[dict]:
        with self.lock:
            rows = self.db.execute("SELECT id, kind, trip_id FROM runs ORDER BY created DESC, rowid DESC LIMIT ?", (limit,)).fetchall()
        return [dict(zip(("id", "kind", "trip_id"), r)) for r in rows]
