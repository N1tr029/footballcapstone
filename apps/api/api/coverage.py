"""Visible people per frame. Never backfill a missing player or infer a roster."""
from __future__ import annotations


def configure_full_field(spec, tiled=True):
    """Opt in to the wide-shot settings without changing other ClipSpec runs."""
    spec.detect.conf = .22
    spec.detect.tiles = 2 if tiled else 1
    spec.detect.tile_overlap = .25
    spec.detect.merge_iou = .5
    spec.detect.max_players = 64  # Apply the bench filter before deciding who is playing.
    spec.detect.field_margin = 0.
    spec.detect.sideline_cut = True
    spec.track.full_field = True
    spec.track.pre_teams = spec.track.teams = True
    spec.track.team_cost = 2.
    spec.track.perspective_tracking = True
    spec.track.min_hits = 3
    spec.track.max_age = 6
    spec.track.stitch = True
    spec.track.stitch_gap_s = .6
    return spec


def _frame(frame, hits, unclaimed, duplicates, *, groups=False, image=False):
    players = {p["id"]: p for p in frame["players"]}
    verified = [pid for pid, p in players.items()
                if pid in hits and (image or ("u" in p and "v" in p))]
    teams = {"teamA": [], "teamB": []}
    if groups:
        for pid in verified:
            team = players[pid].get("team")
            if team in teams:
                teams[team].append(pid)
    # A 12th detection is evidence of an ambiguous split. Do not arbitrarily
    # choose one of them to discard to manufacture an eleven-person group.
    for team, ids in teams.items():
        if len(ids) > 11:
            teams[team] = []
    assigned = set(teams["teamA"] + teams["teamB"])
    return dict(t=frame["t"], source_frame=frame["source_frame"], verified=len(verified),
                verified_ids=verified, **teams, unknown=[p for p in verified if p not in assigned],
                unverified_ids=[p for p in players if p not in verified],
                unclaimed=unclaimed, duplicates=duplicates)


def _summary(mode, rows):
    counts = [r["verified"] for r in rows]
    grouped = [len(r["teamA"]) + len(r["teamB"]) for r in rows]
    return dict(mode=mode, target=22, frames=rows, peak_verified=max(counts, default=0),
                mean_verified=round(sum(counts) / len(counts), 2) if counts else 0,
                peak_grouped=max(grouped, default=0), full_frames=grouped.count(22),
                note=("Each verified track matches a distinct person detection in this frame. "
                      "Jersey groups are estimates. Officials and bystanders may be present. "
                      "Crops and occlusions can hide players. No missing positions are filled to reach 22."))


def summarize_coverage(result, frames):
    """Use the verifier's exclusive, post-sideline assignments, not raw boxes."""
    checks = {check.frame_index: check for check in result.report.frames}
    rows = []
    for frame in frames:
        check = checks.get(frame["source_frame"])
        rows.append(_frame(frame, check.matched_ids if check else (),
                           check.unclaimed if check else 0, check.duplicate if check else 0,
                           groups=result.team_separation >= 20))
    return _summary("wide" if getattr(result.spec.track, "full_field", False) else "standard", rows)


def summarize_image_coverage(frames, matched, counts):
    """Image-only tracking has no reliable yard scale or jersey assignments."""
    rows = []
    for frame in frames:
        index = frame["source_frame"]
        hits = matched.get(index, set())
        row = _frame(frame, hits, 0, 0, image=True)
        row["unclaimed"] = max(0, counts.get(index, 0) - row["verified"])
        rows.append(row)
    return _summary("image", rows)
