"""Compare two locally timed sets of five unseen teaching moments per coach."""
import argparse
import csv
import json
from math import isfinite
from pathlib import Path
from statistics import median


def score(rows):
    """Do not pool coaches, silently drop interruptions or pass incomplete exercises."""
    sessions = {}
    for line, row in enumerate(rows, start=2):
        coach = (row.get("coach") or "").strip()
        rep = (row.get("rep") or "").strip()
        tool = row.get("tool")
        if not coach or not rep or tool not in ("current", "hindsight"):
            raise ValueError(f"Line {line} needs a coach, rep and valid tool")
        session = sessions.setdefault(coach, {"current": [], "hindsight": [], "seen": set(), "issues": []})
        if rep in session["seen"]:
            raise ValueError(f"Line {line} reuses a teaching moment for this coach")
        session["seen"].add(rep)
        seconds = float(row.get("seconds") or "nan")
        if not isfinite(seconds) or seconds <= 0:
            raise ValueError(f"Line {line} needs elapsed seconds including interruptions")
        session[tool].append(seconds)
        checks = ["unseen"]
        if tool == "hindsight":
            checks.extend(["clip_kept", "tags_kept", "notes_kept", "reopened_offline"])
        for key in checks:
            if row.get(key) not in ("yes", "no"):
                raise ValueError(f"Line {line} needs yes or no for {key}")
            if row[key] == "no":
                session["issues"].append({"rep": rep, "check": key})
    if not sessions:
        raise ValueError("No exercises supplied")
    report = {}
    for coach, session in sessions.items():
        if len(session["current"]) != 5 or len(session["hindsight"]) != 5:
            raise ValueError(f"{coach} needs five timed moments per tool")
        baseline, trial = median(session["current"]), median(session["hindsight"])
        report[coach] = dict(currentMedianSeconds=baseline, hindsightMedianSeconds=trial,
                             percentSaved=round(100 * (baseline-trial) / baseline, 2),
                             issues=session["issues"],
                             prepAndRecoveryTargetMet=trial <= .75 * baseline and not session["issues"])
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path)
    args = parser.parse_args()
    with args.csv.open(newline="", encoding="utf-8-sig") as timings:
        try:
            print(json.dumps(score(csv.DictReader(timings)), indent=2))
        except ValueError as error:
            parser.error(str(error))
