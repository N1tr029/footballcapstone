"""Refresh saved replay kinematics/provenance without refitting model estimates."""
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "packages/tracking"), str(ROOT / "packages/counterfactual")]
from gridiron_counterfactual.receiver.export import PLAYS, RECORDS, refresh_simulation, validated_record


def main():
    staged = {}
    for path in sorted(PLAYS.glob("*.json")):
        original = json.loads(path.read_text())
        refreshed = refresh_simulation(original)
        assert len(original["frames"]) == len(refreshed["frames"])
        for before, after in zip(original["frames"], refreshed["frames"]):
            assert before["frameId"] == after["frameId"]
            assert [(p["nflId"], p["x"], p["y"]) for p in before["players"]] == [(p["nflId"], p["x"], p["y"]) for p in after["players"]]
            if before.get("ball"):
                assert (before["ball"]["x"], before["ball"]["y"]) == (after["ball"]["x"], after["ball"]["y"])
        staged[path] = json.dumps(refreshed, separators=(",", ":"), allow_nan=False)
    records = [validated_record(json.loads(line)) for line in RECORDS.read_text().splitlines() if line.strip()]
    staged[RECORDS] = "".join(json.dumps(record, allow_nan=False) + "\n" for record in records)
    for path, content in staged.items():
        pending = path.with_suffix(path.suffix + ".tmp")
        pending.write_text(content)
        pending.replace(path)
    print(f"Refreshed {len(staged)-1} replays and {len(records)} records; positions/timing preserved.")


if __name__ == "__main__":
    main()
