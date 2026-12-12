"""The supervisor owns each conversion's process group, including native child engines."""

import os
import shutil
import signal
import subprocess
import sys
import time
import traceback
import fcntl
from . import store
from .engines import convert


def execute(key):
    with store.db() as c:
        row = c.execute("SELECT * FROM jobs WHERE id=?", (key,)).fetchone()
        job = store.job_data(c, row, private=True)
    folder = store.ROOT / "jobs" / key
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir()
    try:

        def report(stage, progress, estimate_range=None):
            store.update(
                key, stage=stage, progress=progress, estimate_range=estimate_range
            )

        result, note = convert(
            job["sources"],
            [store.source_path(s) for s in job["sources"]],
            job["spec"],
            folder,
            report,
        )
        for path in folder.iterdir():
            if path != result:
                if path.is_dir():
                    shutil.rmtree(path)
                else:
                    path.unlink()
        store.update(
            key,
            state="completed",
            stage="Completed",
            progress=100,
            result=result.name,
            size=result.stat().st_size,
            note=note,
        )
        with store.db() as connection:
            connection.execute(
                "DELETE FROM job_credentials WHERE job=? AND EXISTS (SELECT 1 FROM jobs WHERE id=? AND state='completed')",
                (key, key),
            )
    except Exception as exc:
        traceback.print_exc()
        shutil.rmtree(folder, ignore_errors=True)
        store.update(
            key, state="failed", stage="Failed", progress=None, error=str(exc)[:600]
        )


def supervise():
    store.init()
    lock = (store.ROOT / "worker.lock").open("a")
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    with store.db() as c:
        c.execute(
            "UPDATE jobs SET state='interrupted',stage='Interrupted',error='Worker restarted. Retry to resume.', progress=NULL,updated=? WHERE state IN ('running','cancelling')",
            (time.time(),),
        )
    concurrency = max(1, min(4, int(os.environ.get("MULT_WORKERS", "2"))))
    active = {}
    stop = False

    def shutdown(*_):
        nonlocal stop
        stop = True

    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGINT, shutdown)
    last_heartbeat = 0
    last_clean = 0
    try:
        while not stop:
            now = time.time()
            if now - last_clean > 60:
                store.cleanup()
                last_clean = now
            with store.db() as c:
                c.execute("BEGIN IMMEDIATE")
                if now - last_heartbeat >= 4:
                    c.execute(
                        "INSERT OR REPLACE INTO health VALUES('worker',?)", (now,)
                    )
                    last_heartbeat = now
                for key, proc in list(active.items()):
                    row = c.execute(
                        "SELECT state FROM jobs WHERE id=?", (key,)
                    ).fetchone()
                    cancelling = row and row[0] == "cancelling"
                    if cancelling:
                        try:
                            os.killpg(proc.pid, signal.SIGKILL)
                        except ProcessLookupError:
                            pass
                    if proc.poll() is not None:
                        del active[key]
                        if cancelling:
                            shutil.rmtree(store.ROOT / "jobs" / key, ignore_errors=True)
                            c.execute(
                                "UPDATE jobs SET state='cancelled',stage='Cancelled',progress=NULL,updated=? WHERE id=?",
                                (now, key),
                            )
                        elif row and row[0] == "running":
                            c.execute(
                                "UPDATE jobs SET state='failed',stage='Failed',error='Conversion process stopped unexpectedly.',updated=? WHERE id=?",
                                (now, key),
                            )
                keys = [
                    r[0]
                    for r in c.execute(
                        "SELECT id FROM jobs WHERE state='queued' ORDER BY created LIMIT ?",
                        (concurrency - len(active),),
                    )
                ]
                c.executemany(
                    "UPDATE jobs SET state='running',stage='Preparing',updated=? WHERE id=?",
                    [(now, k) for k in keys],
                )
            for key in keys:
                active[key] = subprocess.Popen(
                    [sys.executable, "-m", "backend.worker", key],
                    start_new_session=True,
                )
            time.sleep(0.08 if active else 0.35)
    finally:
        for proc in active.values():
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            proc.wait()
        with store.db() as c:
            c.execute("DELETE FROM health WHERE key='worker'")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        execute(sys.argv[1])
    else:
        supervise()
