"""Real durable queue behavior, including abrupt worker-process death."""
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from api.jobs import JobQueue


def wait_for(queue, jid, state):
    deadline = time.monotonic() + 8
    while time.monotonic() < deadline:
        doc = queue.get(jid)
        if doc and doc["state"] == state:
            return doc
        time.sleep(.02)
    raise AssertionError(queue.get(jid))


def test_completed_ticket_survives_reopening_without_running_again(tmp_path):
    calls = []
    def execute(kind, payload, progress):
        calls.append(payload)
        progress("tracking", "One-player backward check")
        return {"plays": [payload]}
    queue = JobQueue(tmp_path / "jobs.db", execute)
    try:
        jid = queue.enqueue("analyze", {"videoId": "123"}, video_id="123")
        original = wait_for(queue, jid, "done")
    finally:
        queue.close()
    reopened = JobQueue(tmp_path / "jobs.db", execute)
    try:
        assert reopened.get(jid) == original
        assert len(calls) == 1
    finally:
        reopened.close()


def test_concurrent_requests_and_two_api_instances_share_one_gpu_worker(tmp_path):
    started, release = threading.Event(), threading.Event()
    calls = []
    def execute(kind, payload, progress):
        calls.append(payload)
        started.set()
        assert release.wait(5)
        return payload
    a = JobQueue(tmp_path / "jobs.db", execute)
    b = JobQueue(tmp_path / "jobs.db", execute)
    try:
        with ThreadPoolExecutor(max_workers=8) as pool:
            ids = list(pool.map(lambda i: (a if i % 2 else b).enqueue(
                "analyze", {"videoId": "same"}, video_id="same"), range(16)))
        assert len(set(ids)) == 1
        assert started.wait(5)
        release.set()
        wait_for(a, ids[0], "done")
        assert len(calls) == 1
    finally:
        release.set(); a.close(); b.close()


def test_failed_job_retries_same_ticket_and_keeps_final_result(tmp_path):
    attempts = []
    def execute(kind, payload, progress):
        attempts.append(payload)
        if len(attempts) == 1:
            raise RuntimeError("temporary failure")
        return {"recovered": True}
    queue = JobQueue(tmp_path / "jobs.db", execute)
    try:
        jid = queue.enqueue("analyze", {"videoId": "123"}, video_id="123")
        assert "temporary failure" in wait_for(queue, jid, "failed")["error"]
        assert queue.retry(jid)["id"] == jid
        result = wait_for(queue, jid, "done")
        assert result["attempt"] == 2 and result["result"] == {"recovered": True}
        assert queue.retry(jid)["state"] == "done"
    finally:
        queue.close()


def test_cancellation_does_not_become_failure_and_queued_work_never_runs(tmp_path):
    started, release = threading.Event(), threading.Event()
    calls = []
    def execute(kind, payload, progress):
        calls.append(payload)
        started.set(); assert release.wait(5)
        progress("tracking", "next frame")
        return payload
    queue = JobQueue(tmp_path / "jobs.db", execute)
    try:
        first = queue.enqueue("analyze", {"videoId": "first"}, video_id="first")
        assert started.wait(5)
        second = queue.enqueue("analyze", {"videoId": "second"}, video_id="second")
        assert queue.cancel(second)["state"] == "cancelled"
        queue.cancel(first); release.set()
        wait_for(queue, first, "cancelled")
        assert calls == [{"videoId": "first"}]
    finally:
        release.set(); queue.close()


def test_killed_process_resumes_original_ticket_from_saved_payload(tmp_path):
    database = tmp_path / "jobs.db"
    script = '''
import time,sys
from pathlib import Path
from api.jobs import JobQueue
def execute(kind,payload,progress):
    progress("tracking","checkpoint saved")
    time.sleep(60)
queue=JobQueue(Path(sys.argv[1]),execute)
print(queue.enqueue("analyze",{"videoId":"original"},video_id="original"),flush=True)
time.sleep(60)
'''
    env = os.environ.copy()
    env["PYTHONPATH"] = str(Path(__file__).parents[1])
    worker = subprocess.Popen([sys.executable, "-u", "-c", script, str(database)],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env)
    try:
        jid = worker.stdout.readline().strip()
        deadline = time.monotonic() + 5
        import sqlite3
        while time.monotonic() < deadline:
            with sqlite3.connect(database) as db:
                doc = json.loads(db.execute("SELECT document FROM jobs WHERE id=?", (jid,)).fetchone()[0])
            if doc.get("progress", {}).get("message") == "checkpoint saved":
                break
            time.sleep(.02)
        assert doc.get("progress", {}).get("message") == "checkpoint saved"
    finally:
        worker.kill(); worker.communicate(timeout=5)
    resumed = JobQueue(database, lambda kind, payload, progress: {"source": payload["videoId"]})
    try:
        result = wait_for(resumed, jid, "done")
        assert result["attempt"] == 2
        assert result["result"] == {"source": "original"}
        assert result["id"] == jid
    finally:
        resumed.close()
