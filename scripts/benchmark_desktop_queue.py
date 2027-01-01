"""Run the local desktop upload screen sequentially in one fresh library.

The ordinary single-play benchmark measures repeated cold launches. This
exercise keeps the viewer and detector open between separate new uploads.
It verifies the stored input bytes and opens the resulting shots in Unity.
"""
import argparse
import json
import os
from pathlib import Path
import socket
import subprocess
import time
import urllib.request

from .benchmark_desktop_upload import athlete_files, desktop_paths, stop
from .benchmark_film_set import build_hashes, inspect_upload, load_manifest, report
from .compare_tracking_runs import jobs


def audit(root, cases, build):
    library = root / "Library"
    uploads = jobs(library)
    if set(uploads) != {case["sha256"] for case in cases}:
        raise ValueError("Unexpected or missing upload in fresh library")
    log = (root / "viewer.log").read_text(errors="replace")
    rows = []
    for i, case in enumerate(cases, 1):
        segment = log.split(f"[Film queue] Begin {i}\n", 1)[1].split(f"[Film queue] End {i}\n", 1)[0]
        evidence = root / f"{i:02}"
        (evidence / "viewer.log").write_text(segment)
        row = inspect_upload(evidence, case, library=library, queue_jobs=uploads)
        row["folder"] = evidence.name
        rows.append(row)
        print(case['id'], row['outcome'], row["playerSeconds"], flush=True)
    (root / "recordings.json").write_text(json.dumps(rows, indent=2))
    result = report(rows, build)
    (root / "report.json").write_text(json.dumps(result, indent=2))
    return rows


def run(app, root, cases):
    player, _, backend = desktop_paths(app)
    assets = athlete_files()
    root.mkdir(parents=True, exist_ok=False)
    library = root / "Library"
    library.mkdir()
    build = build_hashes(app)
    (root / "build.json").write_text(json.dumps(build, indent=2))
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = str(sock.getsockname()[1])
    queue = root / "queue.txt"
    sources = [str(Path(c["film"]).resolve(strict=True)) for c in cases]
    queue.write_text("\n".join(sources)+"\n", encoding="utf8")
    env = os.environ.copy()
    env["HINDSIGHT_CHECK_SHOTS"] = str(root)
    reader = backend.parent / "_internal/jersey-ocr.exe"
    if backend.suffix.lower() == ".exe" and reader.is_file():
        env["HINDSIGHT_JERSEY_OCR"] = str(reader)
    service_log = root / "backend.log"
    start = time.monotonic()
    print("Preparing detector", port, flush=True)
    server = subprocess.Popen([backend, "--port", port, "--data-dir", library, "--log-file", service_log],
                              env=env)
    try:
        while True:
            if server.poll() is not None or time.monotonic() - start > 900:
                raise RuntimeError("Service failed to start")
            time.sleep(.5)
            if not service_log.exists():
                continue
            output = service_log.read_text(errors="replace")
            if not any(t in output for t in ("Detector ready", "preload unavailable")):
                if time.monotonic() - start < 300:
                    continue
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/desktop/status", timeout=5) as status:
                    if json.load(status)["backendReady"]:
                        break
            except OSError:
                continue
        elapsed = round(time.monotonic() - start, 3)
        (root / "startup.json").write_text(json.dumps({"startupSeconds": elapsed}))
        print("Service ready", elapsed, flush=True)
        log = root / "viewer.log"
        args = [player, "-screen-width", "1280", "-screen-height", "800", "-logFile", log]
        if assets:
            args.extend(["-hindsightAthlete", assets[0].parent])
        if player.suffix.lower() == ".exe":
            args.append("-force-gfx-direct")
        args.extend(["-hindsightBenchmark", port, sources[0], "-hindsightQueue", queue])
        with (root / "player.log").open("w") as stream:
            viewer = subprocess.Popen(args, stdout=stream, stderr=subprocess.STDOUT, env=env)
            try:
                count = 0
                deadline = time.monotonic() + 900
                while True:
                    lines = log.read_text(errors="replace").splitlines() if log.exists() else []
                    events = [s for s in lines if "[Film queue]" in s or "[Upload timing]" in s]
                    for msg in events[count:]:
                        print(msg, flush=True)
                        deadline = time.monotonic() + 1850
                    count = len(events)
                    if "[Film queue] Finished" in events:
                        break
                    if server.poll() is not None or viewer.poll() is not None or time.monotonic() > deadline:
                        raise RuntimeError("Queue interrupted. See viewer.log and backend.log.")
                    time.sleep(1)
            finally:
                stop(viewer)
    finally:
        stop(server)
    if build_hashes(app) != build:
        raise ValueError("Desktop build changed during upload")
    return audit(root, cases, build)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("app", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--manifest", type=Path, default=Path("docs/calibration/film-set.json"))
    args = parser.parse_args()
    cases = sorted(load_manifest(args.manifest), key=lambda case: case["timeout"])
    rows = run(args.app.resolve(), args.output.resolve(), cases)
    if any(r["outcome"] not in ("verified", "no-field-shot", "film-only") for r in rows):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
