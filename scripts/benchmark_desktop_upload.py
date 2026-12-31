"""Time film selection through split view in a packaged Mac or Windows player.

Example:
    .venv/bin/python scripts/benchmark_desktop_upload.py \
        "runs/demo/Hindsight Desktop.app" film.mp4 runs/fresh-nfl
Creates a new local library. The user library and original film are not modified.
On Windows pass Hindsight.exe or its containing folder in place of the .app.
Set HINDSIGHT_BENCHMARK_ATHLETE to use the launcher's local detail pair.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import socket
import sqlite3
import subprocess
import time
import urllib.request


def file_hash(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def stop(process):
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


def desktop_paths(app):
    if app.suffix.lower() == ".exe" or (app / "Hindsight.exe").is_file():
        player = app if app.suffix.lower() == ".exe" else app / "Hindsight.exe"
        data = player.with_name(player.stem + "_Data")
        return player, data, data / "Backend/HindsightBackend.exe"
    root = app / "Contents"
    return root / "MacOS/Hindsight", root / "Resources/Data", root / "Resources/Backend/HindsightBackend"


def athlete_files():
    folder = os.environ.get("HINDSIGHT_BENCHMARK_ATHLETE")
    if not folder:
        return ()
    files = tuple(Path(folder).resolve() / name for name in ("Varsity.bytes", "Folds.bytes"))
    if not all(path.is_file() for path in files):
        raise ValueError("The athlete override needs both Varsity.bytes and Folds.bytes")
    return files


def run(app, film, directory, timeout, verify_shots=False):
    player, _, backend = desktop_paths(app)
    models = athlete_files()
    model_args = ["-hindsightAthlete", str(models[0].parent)] if models else []
    if not all(p.is_file() for p in (backend, player, film)):
        raise ValueError("A packaged Mac or Windows desktop app and a source video are required")
    directory.mkdir(parents=True, exist_ok=False)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    base = f"http://127.0.0.1:{port}"
    viewer = directory / "viewer.log"
    started = time.monotonic()
    service_env = dict(os.environ)
    reader = backend.parent / "_internal/jersey-ocr.exe"
    if backend.suffix.lower() == ".exe" and reader.is_file():
        service_env["HINDSIGHT_JERSEY_OCR"] = str(reader.resolve())
    server = subprocess.Popen([backend, "--port", str(port), "--data-dir", directory,
                               "--log-file", directory / "backend.log"], env=service_env)
    try:
        for _ in range(240):
            if server.poll() is not None:
                raise RuntimeError("Service exited before startup. See backend.log")
            try:
                with urllib.request.urlopen(base + "/desktop/status", timeout=2) as response:
                    if json.load(response)["backendReady"]:
                        break
            except OSError:
                pass
            time.sleep(.5)
        else:
            raise TimeoutError("Local service did not start")
        startup = time.monotonic() - started
        env = dict(os.environ)
        env.pop("HINDSIGHT_CHECK_SHOTS", None)
        if verify_shots:
            env["HINDSIGHT_CHECK_SHOTS"] = str(directory.resolve())
        with (directory / "player.log").open("w") as output:
            process = subprocess.Popen([player, "-screen-width", "1280", "-screen-height", "800",
                                        "-logFile", viewer, *model_args, "-hindsightBenchmark", str(port), film],
                                       env=env, stdout=output, stderr=subprocess.STDOUT)
            try:
                deadline = time.monotonic() + timeout
                previous = ""
                while time.monotonic() < deadline:
                    log = viewer.read_text(encoding="utf-8", errors="replace") if viewer.is_file() else ""
                    events = "\n".join(line for line in log.splitlines() if "[Upload timing]" in line)
                    if events != previous:
                        print(events[len(previous):].strip(), flush=True)
                        previous = events
                    if ("Checked all shots" if verify_shots else "Split view") in events:
                        break
                    if process.poll() is not None or any(s in events for s in
                            ("could not start", "Incomplete", "did not open", "Expected")):
                        raise RuntimeError("Upload failed. See viewer.log and backend.log")
                    time.sleep(.25)
                else:
                    raise TimeoutError("Timed out waiting for split view")
            finally:
                stop(process)
    finally:
        stop(server)
    timings = {k: int(t)/1000 for k,t in re.findall(
        r"\[Upload timing\] (First frame|Replay ready|Split view) (\d+) ms", events)}
    with sqlite3.connect(directory / "runs/video-jobs.sqlite3") as db:
        rows = db.execute("SELECT document FROM jobs WHERE kind='analyze'").fetchall()
    if len(rows) != 1 or len(timings) != 3:
        raise RuntimeError("Expected a single analysis job and three desktop measurements")
    available = re.search(r"\[Upload timing\] First available play (\d+) ms", events)
    if available:
        timings["First available play"] = int(available[1]) / 1000
    job = json.loads(rows[0][0])
    digest = file_hash(film)
    uploaded, = (directory / "uploads").glob(job["videoId"] + ".*")
    if file_hash(uploaded) != digest or job["state"] != "done":
        raise RuntimeError("Original film hash mismatch or unfinished analysis")
    report = dict(sourceSha256=digest, backendStartupSeconds=round(startup, 3),
                  playerSeconds=timings, jobSeconds=round(job["finished"]-job["started"], 3),
                  scanSeconds=job["result"]["scanSeconds"], plays=[{
                      key: p.get(key) for key in ("clip","analysisReady","hasTrack","problems","stages","stageSeconds")
                  } for p in job["result"]["plays"]])
    if verify_shots:
        report["playerChecks"] = [event.split("] ", 1)[-1] for event in events.splitlines() if "] Shot " in event]
        if len(report["playerChecks"]) != len(report["plays"]):
            raise RuntimeError("The desktop player did not check every candidate")
    (directory / "benchmark.json").write_text(json.dumps(report, indent=2)+"\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("app", "film", "directory"):
        parser.add_argument(key, type=Path)
    parser.add_argument("--timeout", type=float, default=600)
    parser.add_argument("--verify-shots", action="store_true",
                        help="After timing, open and capture each available shot in the desktop player")
    args = parser.parse_args()
    run(args.app.resolve(), args.film.resolve(), args.directory.resolve(), args.timeout, args.verify_shots)
