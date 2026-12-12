import json
import fcntl
import os
import shutil
import sqlite3
import time
from contextlib import closing, contextmanager
from pathlib import Path
from uuid import uuid4

ROOT = Path(os.getenv("MULT_DATA", ".data")).resolve()
TTL = float(os.getenv("MULT_RETENTION_HOURS", "24")) * 3600
TERMINAL = ("completed", "failed", "cancelled", "interrupted")


@contextmanager
def db():
    ROOT.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(ROOT / "queue.sqlite3", timeout=30)) as c:
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA foreign_keys=ON")
        c.execute("PRAGMA secure_delete=ON")
        with c:
            yield c


def init():
    for folder in ("sources", "jobs"):
        (ROOT / folder).mkdir(parents=True, exist_ok=True)
    with db() as c:
        c.execute("PRAGMA journal_mode=WAL")
        c.executescript("""
        CREATE TABLE IF NOT EXISTS sources(id TEXT PRIMARY KEY, meta TEXT NOT NULL, created REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY, spec TEXT NOT NULL, state TEXT NOT NULL,
          stage TEXT NOT NULL, progress REAL, created REAL NOT NULL, updated REAL NOT NULL,
          error TEXT, result TEXT, size INTEGER, note TEXT);
        CREATE TABLE IF NOT EXISTS inputs(job TEXT REFERENCES jobs ON DELETE CASCADE,
          source TEXT REFERENCES sources, position INTEGER, PRIMARY KEY(job,position));
        CREATE TABLE IF NOT EXISTS job_credentials(job TEXT PRIMARY KEY REFERENCES jobs ON DELETE CASCADE,password TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS health(key TEXT PRIMARY KEY, value REAL);
        CREATE INDEX IF NOT EXISTS jobs_claim ON jobs(state,created);
        CREATE INDEX IF NOT EXISTS inputs_source ON inputs(source);
        CREATE TABLE IF NOT EXISTS queue_clock(id INTEGER PRIMARY KEY, revision INTEGER NOT NULL);
        INSERT OR IGNORE INTO queue_clock VALUES(1,0);
        CREATE TRIGGER IF NOT EXISTS jobs_added AFTER INSERT ON jobs BEGIN
          UPDATE queue_clock SET revision=revision+1 WHERE id=1; END;
        CREATE TRIGGER IF NOT EXISTS jobs_changed AFTER UPDATE ON jobs BEGIN
          UPDATE queue_clock SET revision=revision+1 WHERE id=1; END;
        CREATE TRIGGER IF NOT EXISTS jobs_removed AFTER DELETE ON jobs BEGIN
          UPDATE queue_clock SET revision=revision+1 WHERE id=1; END;
        """)


def uid():
    return uuid4().hex


def get_source(c, key):
    row = c.execute("SELECT meta FROM sources WHERE id=?", (key,)).fetchone()
    if not row:
        raise ValueError("This source has expired. Add it again.")
    return json.loads(row[0])


def save_source(meta):
    with db() as c:
        c.execute(
            "INSERT INTO sources VALUES(?,?,?)",
            (meta["id"], json.dumps(meta), time.time()),
        )
    return meta


def job_data(c, row, private=False, sources=None):
    data = dict(row)
    data["spec"] = json.loads(data["spec"])
    if private:
        credential = c.execute(
            "SELECT password FROM job_credentials WHERE job=?", (data["id"],)
        ).fetchone()
        if credential:
            data["spec"]["password"] = credential[0]
    else:
        data["spec"].pop("params", None)
    if sources is None:
        rows = c.execute(
            "SELECT meta FROM sources JOIN inputs ON sources.id=inputs.source WHERE job=? ORDER BY position",
            (data["id"],),
        )
        sources = [json.loads(r[0]) for r in rows]
    data["sources"] = sources
    return data


def jobs():
    with db() as c:
        c.execute("BEGIN")
        sources = {}
        for row in c.execute("SELECT job,meta FROM inputs JOIN sources ON sources.id=inputs.source ORDER BY job,position"):
            sources.setdefault(row[0], []).append(json.loads(row[1]))
        return [job_data(c, row, sources=sources.get(row["id"], []))
                for row in c.execute("SELECT * FROM jobs ORDER BY created,id")]


def queue_stamp():
    with db() as c:
        revision, beat = c.execute(
            "SELECT revision,(SELECT value FROM health WHERE key='worker') FROM queue_clock WHERE id=1"
        ).fetchone()
    return revision, bool(beat and time.time() - beat < 15)


def update(key, estimate_range=None, **fields):
    with db() as c:
        pairs = ",".join(f"{k}=?" for k in fields)
        values = list(fields.values())
        if estimate_range is not None:
            pairs += ",spec=json_set(spec,'$.estimate_range',json_array(?,?))"
            values.extend(estimate_range)
        c.execute(
            f"UPDATE jobs SET {pairs},updated=? WHERE id=? AND state='running'",
            (*values, time.time(), key),
        )


def source_path(meta):
    return ROOT / "sources" / meta["id"] / ("input." + meta["ext"])


def discard_sources(c, candidates):
    removed = []
    for key in set(candidates):
        cur = c.execute(
            "DELETE FROM sources WHERE id=? AND NOT EXISTS(SELECT 1 FROM inputs WHERE source=?)",
            (key, key),
        )
        if cur.rowcount:
            removed.append(key)
    return removed


def cleanup():
    cutoff = time.time() - TTL
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        expired = [
            r[0]
            for r in c.execute(
                "SELECT id FROM jobs WHERE updated<? AND state IN ('completed','failed','cancelled','interrupted')",
                (cutoff,),
            )
        ]
        c.executemany("DELETE FROM jobs WHERE id=?", [(x,) for x in expired])
        stale = discard_sources(
            c,
            [
                r[0]
                for r in c.execute("SELECT id FROM sources WHERE created<?", (cutoff,))
            ],
        )
    for folder, keys in [("jobs", expired), ("sources", stale)]:
        for k in keys:
            shutil.rmtree(ROOT / folder / k, ignore_errors=True)
    # A cancelled RAW process can leave an incomplete TIFF. A live developer
    # holds the source lock through the atomic rename.
    for stage in (ROOT / "sources").glob("*/raw-srgb-v1.partial.tiff"):
        try:
            with (stage.parent / "raw-develop.lock").open("a") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                stage.unlink(missing_ok=True)
        except (BlockingIOError, FileNotFoundError):
            continue
