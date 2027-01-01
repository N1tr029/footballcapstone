"""Durable, single-worker video jobs. OS locks release on process death.

The database is the queue; callables are reconstructed from kind/payload. An API
restart keeps ticket IDs and resumes interrupted work through content-keyed caches.
"""
from __future__ import annotations

from contextlib import contextmanager
import json
import os
from pathlib import Path
import sqlite3
import threading
import time
import uuid

from .play_queue import PlayQueue


class JobCancelled(BaseException):
    pass


class JobQueue:
    def __init__(self, path: Path, execute):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.execute = execute
        self.stopped = threading.Event()
        self.wake = threading.Event()
        with self.connection() as db:
            db.execute("PRAGMA journal_mode=WAL")
            PlayQueue.create(db)
            db.execute("CREATE TABLE IF NOT EXISTS jobs (id TEXT PRIMARY KEY, kind TEXT NOT NULL, "
                       "video_id TEXT, state TEXT NOT NULL, created REAL NOT NULL, payload TEXT NOT NULL, document TEXT NOT NULL)")
            db.execute("CREATE UNIQUE INDEX IF NOT EXISTS one_video_analysis ON jobs(video_id) "
                       "WHERE kind='analyze' AND state IN ('queued','running')")
        self.worker = threading.Thread(target=self._work, name="video-analysis", daemon=True)
        self.worker.start()

    @contextmanager
    def connection(self):
        db = sqlite3.connect(self.path, timeout=15)
        try:
            db.execute("PRAGMA synchronous=FULL")
            with db:
                yield db
        finally:
            db.close()

    def enqueue(self, kind, payload, video_id=None):
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            if kind == "analyze" and video_id:
                row = db.execute("SELECT id FROM jobs WHERE video_id=? AND kind='analyze' "
                                 "AND state IN ('queued','running')", (video_id,)).fetchone()
                if row:
                    return row[0]
            if kind in ("run","setup"):
                row = db.execute("SELECT id FROM jobs WHERE kind=? AND payload=? "
                                 "AND state IN ('queued','running')", (kind,json.dumps(payload))).fetchone()
                if row:
                    return row[0]
            jid = uuid.uuid4().hex[:12]
            now = time.time()
            doc = {"id": jid, "kind": kind, "state": "queued", "started": now,
                   "result": None, "error": None, "attempt": 0}
            if video_id:
                doc["videoId"] = video_id
            db.execute("INSERT INTO jobs VALUES (?,?,?,?,?,?,?)",
                       (jid, kind, video_id, "queued", now, json.dumps(payload), json.dumps(doc)))
        self.wake.set()
        return jid

    def get(self, jid):
        with self.connection() as db:
            row = db.execute("SELECT document FROM jobs WHERE id=?", (jid,)).fetchone()
        return json.loads(row[0]) if row else None

    def list(self, limit=50):
        with self.connection() as db:
            return [json.loads(row[0]) for row in db.execute(
                "SELECT document FROM jobs ORDER BY created DESC LIMIT ?", (limit,))]

    def update(self, jid, **changes):
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT document FROM jobs WHERE id=?", (jid,)).fetchone()
            if row is None:
                raise KeyError(jid)
            doc = json.loads(row[0])
            doc.update(changes)
            db.execute("UPDATE jobs SET state=?,document=? WHERE id=?",
                       (doc["state"], json.dumps(doc, allow_nan=False), jid))
        return doc

    def retry(self, jid):
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT kind,video_id,document FROM jobs WHERE id=?", (jid,)).fetchone()
            if row is None:
                raise KeyError(jid)
            kind, vid, data = row
            doc = json.loads(data)
            if doc["state"] in ("queued", "running", "done"):
                return doc
            if kind == "analyze" and vid:
                other = db.execute("SELECT document FROM jobs WHERE video_id=? AND kind='analyze' "
                                   "AND state IN ('queued','running')", (vid,)).fetchone()
                if other:
                    return json.loads(other[0])
            doc.update(state="queued", error=None, result=None, cancelRequested=False,
                       progress={"stage": "queued", "message": "Retrying analysis from valid cached steps"})
            doc.pop("finished", None)
            db.execute("UPDATE jobs SET state='queued',document=? WHERE id=?", (json.dumps(doc), jid))
        self.wake.set()
        return doc

    def cancel(self, jid):
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT document FROM jobs WHERE id=?", (jid,)).fetchone()
            if row is None:
                raise KeyError(jid)
            doc = json.loads(row[0])
            if doc["state"] in ("queued", "running"):
                doc.update(cancelRequested=True)
                if doc["state"] == "queued":
                    doc.update(state="cancelled", finished=time.time())
                db.execute("UPDATE jobs SET state=?,document=? WHERE id=?",
                           (doc["state"], json.dumps(doc), jid))
        return doc

    def progress(self, jid, stage, message, *, publish=True):
        if self.stopped.is_set():
            raise JobCancelled("Analysis interrupted by shutdown; it will resume on restart")
        doc = self.get(jid)
        if doc and doc.get("cancelRequested"):
            raise JobCancelled("Analysis cancelled")
        if publish:
            self.update(jid, progress={"stage": stage, "message": message})

    def _execute_job(self, jid, kind, payload):
        previous = None
        published = 0.
        def report(stage, message):
            nonlocal previous, published
            # Multiple detector messages can arrive together after the scan.
            # Keep checking cancellation on every tick. Persist every stage
            # transition and at most five intermediate updates per second.
            now = time.monotonic()
            publish = stage != previous or now-published >= .2
            self.progress(jid, stage, message, publish=publish)
            if publish:
                previous, published = stage, now
        report.ticket = jid
        # Keep WAL open for the duration of a job so closing a short-lived
        # progress connection does not checkpoint on every update. There
        # is no open read transaction, lock or change to synchronous=FULL.
        with self.connection() as observer:
            observer.execute("SELECT 1 FROM jobs WHERE id=?", (jid,)).fetchall()
            result = self.execute(kind, payload, report)
            self._finish(jid, result)

    def close(self):
        self.stopped.set()
        self.wake.set()
        self.worker.join(timeout=2)

    def _finish(self, jid, result):
        # Serialize completion with cancel(). A cancellation acknowledged before
        # this commit must not be overwritten by a successful result.
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            doc = json.loads(db.execute("SELECT document FROM jobs WHERE id=?", (jid,)).fetchone()[0])
            cancelled = doc.get("cancelRequested", False)
            doc.update(state="cancelled" if cancelled else "done", result=None if cancelled else result,
                       error="Analysis cancelled" if cancelled else None, finished=time.time())
            db.execute("UPDATE jobs SET state=?,document=? WHERE id=?",
                       (doc["state"], json.dumps(doc, allow_nan=False), jid))

    def _claim(self):
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT id,kind,payload,document FROM jobs WHERE state='queued' "
                             "ORDER BY created LIMIT 1").fetchone()
            if row:
                jid, kind, payload, data = row
                doc = json.loads(data)
                doc.update(state="running", attempt=doc["attempt"] + 1, error=None)
                db.execute("UPDATE jobs SET state='running',document=? WHERE id=?", (json.dumps(doc), jid))
                return jid, kind, json.loads(payload)

    def _work(self):
        # A second API process may read/enqueue, but only the OS-lock owner runs
        # inference. Never recover another live worker's active jobs.
        with self.path.with_suffix(".lock").open("a+b") as lock:
            acquired = False
            try:
                while not self.stopped.is_set() and not acquired:
                    try:
                        if os.name == "nt":
                            import msvcrt
                            lock.seek(0, 2)
                            if lock.tell() == 0:
                                lock.write(b"0"); lock.flush()
                            lock.seek(0)
                            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
                        else:
                            import fcntl
                            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        acquired = True
                    except OSError:
                        self.stopped.wait(.2)
                if not acquired:
                    return
                for doc in self.list(limit=1000000):
                    if doc["state"] == "running":
                        self.update(doc["id"], state="cancelled" if doc.get("cancelRequested") else "queued",
                                    progress={"stage": "resuming", "message": "Resuming interrupted analysis from valid cached steps"})
                while not self.stopped.is_set():
                    item = self._claim()
                    if item is None:
                        self.wake.wait(.2); self.wake.clear()
                        continue
                    jid, kind, payload = item
                    try:
                        self._execute_job(jid, kind, payload)
                    except JobCancelled as error:
                        interrupted = self.stopped.is_set() and not self.get(jid).get("cancelRequested")
                        self.update(jid, state="queued" if interrupted else "cancelled", error=str(error))
                    except Exception as error:
                        self.update(jid, state="failed", error=f"{type(error).__name__}: {error}", finished=time.time())
            finally:
                if acquired:
                    if os.name == "nt":
                        import msvcrt
                        lock.seek(0); msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
                    else:
                        import fcntl
                        fcntl.flock(lock, fcntl.LOCK_UN)
