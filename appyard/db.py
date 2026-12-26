"""SQLite storage: one file, WAL mode, a connection per thread."""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterator

from .notify import init_outbox

SCHEMA_VERSION = 2

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT);

CREATE TABLE IF NOT EXISTS users(
  id TEXT PRIMARY KEY,
  email TEXT UNIQUE NOT NULL,
  name TEXT NOT NULL DEFAULT '',
  password TEXT,
  role TEXT NOT NULL DEFAULT 'member',          -- owner | admin | member
  disabled INTEGER NOT NULL DEFAULT 0,
  link_epoch INTEGER NOT NULL DEFAULT 0,        -- bumping it voids every signed download link
  created REAL, last_login REAL
);

CREATE TABLE IF NOT EXISTS tokens(
  id TEXT PRIMARY KEY,
  user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  kind TEXT NOT NULL,                           -- session | key
  name TEXT NOT NULL DEFAULT '',
  prefix TEXT NOT NULL,
  hash TEXT UNIQUE NOT NULL,
  scope TEXT NOT NULL DEFAULT 'full',           -- full | read
  created REAL, last_used REAL, expires REAL, ip TEXT
);
CREATE INDEX IF NOT EXISTS tokens_user ON tokens(user_id);

CREATE TABLE IF NOT EXISTS invites(
  id TEXT PRIMARY KEY,
  hash TEXT UNIQUE NOT NULL,
  kind TEXT NOT NULL,                           -- invite | reset
  email TEXT, role TEXT, user_id TEXT, created_by TEXT,
  created REAL, expires REAL, used REAL
);

CREATE TABLE IF NOT EXISTS audit(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  at REAL NOT NULL, user_id TEXT, action TEXT NOT NULL, detail TEXT NOT NULL DEFAULT '', ip TEXT
);

CREATE TABLE IF NOT EXISTS apps(
  package TEXT PRIMARY KEY,
  label TEXT NOT NULL,
  summary TEXT NOT NULL DEFAULT '',
  description TEXT NOT NULL DEFAULT '',
  icon_sha TEXT,
  signer TEXT NOT NULL,
  visibility TEXT NOT NULL DEFAULT 'everyone',  -- everyone | admins | chosen
  repo_url TEXT NOT NULL DEFAULT '',
  site_url TEXT NOT NULL DEFAULT '',
  created REAL, updated REAL,
  developer TEXT NOT NULL DEFAULT '',
  category TEXT NOT NULL DEFAULT '',
  banner_sha TEXT,
  featured INTEGER NOT NULL DEFAULT 0           -- shown first in the banners on the home page
);

CREATE TABLE IF NOT EXISTS app_access(
  package TEXT NOT NULL REFERENCES apps(package) ON DELETE CASCADE,
  user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  PRIMARY KEY(package, user_id)
);

CREATE TABLE IF NOT EXISTS versions(
  id TEXT PRIMARY KEY,
  package TEXT NOT NULL REFERENCES apps(package) ON DELETE CASCADE,
  code INTEGER NOT NULL,
  name TEXT NOT NULL DEFAULT '',
  min_sdk INTEGER, target_sdk INTEGER,
  size INTEGER NOT NULL,
  sha256 TEXT NOT NULL,
  signer TEXT NOT NULL,
  notes TEXT NOT NULL DEFAULT '',
  channel TEXT NOT NULL DEFAULT 'stable',       -- stable | beta
  state TEXT NOT NULL DEFAULT 'live',           -- live | yanked
  by_user TEXT, via TEXT NOT NULL DEFAULT 'web',
  created REAL,
  permissions TEXT,                             -- JSON list; NULL until it has been read from the APK
  UNIQUE(package, code)
);

CREATE TABLE IF NOT EXISTS shots(
  package TEXT NOT NULL REFERENCES apps(package) ON DELETE CASCADE,
  n INTEGER NOT NULL,
  sha TEXT NOT NULL,
  PRIMARY KEY(package, n)
);

-- no foreign key on package: the counts outlive a delete, so undo brings them back too
CREATE TABLE IF NOT EXISTS downloads(
  package TEXT NOT NULL, code INTEGER NOT NULL, user_id TEXT NOT NULL, at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS downloads_app ON downloads(package, at);

CREATE TABLE IF NOT EXISTS reviews(
  package TEXT NOT NULL REFERENCES apps(package) ON DELETE CASCADE,
  user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  stars INTEGER NOT NULL,
  text TEXT NOT NULL DEFAULT '',
  updated REAL NOT NULL,
  PRIMARY KEY(package, user_id)
);

CREATE TABLE IF NOT EXISTS uploads(
  id TEXT PRIMARY KEY,
  user_id TEXT,
  filename TEXT NOT NULL DEFAULT '',
  size INTEGER,
  sig TEXT NOT NULL,
  expires REAL NOT NULL,
  state TEXT NOT NULL DEFAULT 'open',           -- open | receiving | received | publishing | done
  version_id TEXT
);

CREATE TABLE IF NOT EXISTS activity(
  id TEXT PRIMARY KEY,
  at REAL NOT NULL,
  user_id TEXT, via TEXT NOT NULL DEFAULT 'web',
  action TEXT NOT NULL, target TEXT NOT NULL DEFAULT '', detail TEXT NOT NULL DEFAULT '',
  undo TEXT, undone REAL
);
CREATE INDEX IF NOT EXISTS activity_at ON activity(at);
"""

# columns that came after the first release: (table, column, definition)
ADDED = (
    ("apps", "developer", "TEXT NOT NULL DEFAULT ''"),
    ("apps", "category", "TEXT NOT NULL DEFAULT ''"),
    ("apps", "banner_sha", "TEXT"),
    ("apps", "featured", "INTEGER NOT NULL DEFAULT 0"),
    ("versions", "permissions", "TEXT"),
    ("versions", "updated", "REAL"),
    ("activity", "actor_type", "TEXT"),
    ("activity", "actor_name", "TEXT"),
    ("activity", "kind", "TEXT"),
    ("activity", "object", "TEXT"),
    ("activity", "title", "TEXT"),
    ("activity", "summary", "TEXT"),
    ("activity", "quiet", "INTEGER"),
    ("activity", "vis", "TEXT"),
)


@dataclass(frozen=True)
class Actor:
    """Who made a change: type (`me`, `agent`, `app`), name, and via (`web`, `phone`, `api`, `mcp`, `system`)."""

    type: str
    name: str
    via: str


SYSTEM = Actor("app", "AppYard", "system")


def marks(n: int) -> str:
    """`?,?,?` for an IN clause of n values (at least one, so `IN ()` never happens)."""
    return ",".join("?" * max(1, n))


class AppYardError(Exception):
    status = 400
    code = "bad_request"

    def __init__(self, message: str = "", **extra: Any):
        super().__init__(message)
        self.message = message
        self.extra = extra


class Invalid(AppYardError):
    status, code = 400, "invalid"


class Unauthorized(AppYardError):
    status, code = 401, "unauthorized"


class Forbidden(AppYardError):
    status, code = 403, "forbidden"


class NotFound(AppYardError):
    status, code = 404, "not_found"


class Conflict(AppYardError):
    status, code = 409, "conflict"


class Gone(AppYardError):
    status, code = 410, "gone"


class TooLarge(AppYardError):
    status, code = 413, "too_large"


class TooMany(AppYardError):
    status, code = 429, "too_many_attempts"


def now() -> float:
    return time.time()


def jload(v: Any, default: Any = None) -> Any:
    if v is None or v == "":
        return default
    try:
        return json.loads(v)
    except (TypeError, ValueError):
        return default


def jdump(v: Any) -> str:
    return json.dumps(v, ensure_ascii=False, separators=(",", ":"))


class DB:
    def __init__(self, path: Path | str):
        self.path = str(path)
        self._local = threading.local()
        c = sqlite3.connect(self.path, timeout=30)
        c.execute("PRAGMA journal_mode=WAL")
        c.executescript(SCHEMA)
        for table, column, ddl in ADDED:
            if column not in {r[1] for r in c.execute(f"PRAGMA table_info({table})")}:
                c.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")
        init_outbox(c)
        c.execute("INSERT OR REPLACE INTO meta(key, value) VALUES('schema', ?)", (str(SCHEMA_VERSION),))
        c.commit()
        c.close()

    def conn(self) -> sqlite3.Connection:
        c = getattr(self._local, "c", None)
        if c is None:
            c = sqlite3.connect(self.path, timeout=30, isolation_level=None, check_same_thread=False)
            c.row_factory = sqlite3.Row
            c.execute("PRAGMA foreign_keys=ON")
            c.execute("PRAGMA synchronous=NORMAL")
            c.execute("PRAGMA busy_timeout=30000")
            self._local.c, self._local.after = c, []
        return c

    def after(self, fn: Callable[[], Any]) -> None:
        """Run `fn` once the open transaction commits (never on rollback); at once if none is open."""
        if self.conn().in_transaction:
            self._local.after.append(fn)
        else:
            fn()

    def close(self) -> None:
        c = getattr(self._local, "c", None)
        if c is not None:
            c.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            c.close()
            self._local.c = None

    def q(self, sql: str, args: tuple | list | dict = ()) -> list[dict[str, Any]]:
        return [dict(r) for r in self.conn().execute(sql, args).fetchall()]

    def one(self, sql: str, args: tuple | list | dict = ()) -> dict[str, Any] | None:
        r = self.conn().execute(sql, args).fetchone()
        return dict(r) if r else None

    def val(self, sql: str, args: tuple | list | dict = (), default: Any = None) -> Any:
        r = self.conn().execute(sql, args).fetchone()
        return r[0] if r and r[0] is not None else default

    def x(self, sql: str, args: tuple | list | dict = ()) -> sqlite3.Cursor:
        return self.conn().execute(sql, args)

    @contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        c = self.conn()
        if c.in_transaction:
            yield c
            return
        c.execute("BEGIN IMMEDIATE")
        try:
            yield c
            c.execute("COMMIT")
        except BaseException:
            self._local.after = []
            c.execute("ROLLBACK")
            raise
        done, self._local.after = self._local.after, []
        for fn in done:
            fn()

    def get_meta(self, key: str, default: str | None = None) -> str | None:
        return self.val("SELECT value FROM meta WHERE key=?", (key,), default)

    def set_meta(self, key: str, value: str) -> None:
        self.x("INSERT INTO meta(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
               (key, value))
