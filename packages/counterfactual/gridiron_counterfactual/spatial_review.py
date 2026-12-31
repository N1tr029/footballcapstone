"""Review local passing windows and carrier lanes without needing an actual throw.

The learned component forecasts short player movement. Decisions compare space,
not completion probability, EPA, or the outcome of changing a call. An uncertain
comparison is a completed review with no proposed change, never a fake match.
"""
from __future__ import annotations

import copy
import math

import numpy as np

from . import motion
from .recommendation import Call, Recommendation

LINE = {"C", "G", "T", "OL", "OT", "OG"}
ELIGIBLE = {"WR", "TE", "RB", "FB"}
METHOD = "short_motion_spatial_review"
CAVEAT = ("Low confidence spatial comparison. Player movement is forecast for at most 1.5 seconds; "
          "defenders' reactions to a changed choice, blocks, catches, tackles and outcomes are not predicted.")


def _events(f):
    return set(f.get("events") or []) | {f.get("event")}


def _distance(a, b):
    return math.hypot(a["x"] - b["x"], a["y"] - b["y"])


def _context(doc):
    if doc.get("simulated") or len(doc.get("frames", [])) < 5:
        raise ValueError("A recorded play with observed movement is required.")
    roster = {int(p["nflId"]): p for p in doc.get("players", [])}
    counts = {side: sum(p.get("side") == side for p in roster.values()) for side in ("offense", "defense")}
    if not all(6 <= n <= 11 for n in counts.values()) or sum(counts.values()) != len(roster):
        raise ValueError("Two identified football teams with at most 11 players each are required.")
    los = float(doc.get("lineOfScrimmage", math.nan))
    if not math.isfinite(los) or not 10 <= los <= 110:
        raise ValueError("A reliable line of scrimmage and attacking direction are required.")
    frames, fps = doc["frames"], float(doc.get("frameRate") or 10)
    snap = next((i for i, f in enumerate(frames) if "ball_snap" in _events(f)), None)
    known_snap = snap is not None
    snap = snap if known_snap else 0
    # ``R`` means a rushing play in the tracking data; it must never be treated
    # as evidence of a dropback. Video clips without a play label get a
    # provisional window, but the pass comparison is gated again below on the
    # quarterback still being behind the line at the decision point.
    pass_result = doc.get("passResult")
    explicit_pass = pass_result in {"S", "C", "I", "IN"} or any(
        "pass_forward" in _events(f) or "pass_shovel" in _events(f) for f in frames
    )
    dropback = explicit_pass or (pass_result is None and (bool(doc.get("sourceVideo")) or doc.get("spatialVideo")))
    handoff = next((i for i, f in enumerate(frames) if "handoff" in _events(f)), None)
    start = min(len(frames)-2, handoff + max(1, round(.2*fps)) if handoff is not None else
                snap + round((1.8 if dropback and known_snap else .8)*fps))
    # Unknown video positions can identify a QB by an unambiguous backfield
    # alignment. This remains an inference; no ball detection or throw is added.
    initial = motion.observed(frames[snap])
    offense = {pid: p for pid, p in initial.items() if roster[pid]["side"] == "offense"}
    qb = [pid for pid in offense if roster[pid].get("position") == "QB"]
    if not qb:
        front = [p for p in offense.values() if abs(p["x"]-los) < 2.5]
        if len(front) >= 3:
            middle = float(np.median([p["y"] for p in front]))
            back = sorted((abs(p["y"]-middle)+.1*(los-p["x"]), pid) for pid, p in offense.items()
                          if 1.5 < los-p["x"] < 10 and abs(p["y"]-middle) < 3)
            if back and (len(back) == 1 or back[1][0]-back[0][0] > .75):
                qb = [back[0][1]]
    # Pressure is observed as it develops; stop at its first onset rather than
    # looking ahead to a known sack or retrospectively choosing the nicest frame.
    if dropback and qb:
        for i in range(min(len(frames)-2, snap+round(.6*fps)), start+1):
            now = motion.observed(frames[i]); holder = now.get(qb[0])
            defenders = [p for pid, p in now.items() if roster[pid]["side"] == "defense"]
            if holder and defenders and min(_distance(holder, p) for p in defenders) <= 2:
                start = max(snap+1, i-2); break
    # Prefer the ball-backed carrier, requiring the same identity across three
    # observations. A formation-inferred QB is used only before a handoff, behind
    # the line, and is explicitly disclosed in the report.
    def holder_at(i):
        now = motion.observed(frames[i]); ball = frames[i].get("ball")
        candidates = [pid for pid in now if roster[pid]["side"] == "offense"
                      and roster[pid].get("position") not in LINE]
        if (ball and candidates and not ball.get("estimated") and ball.get("observed", True)
                and ball.get("dataOrigin") not in {"carrier", "model", "interpolated", "coasted"}):
            nearest = min(candidates, key=lambda pid: _distance(now[pid], ball))
            if _distance(now[nearest], ball) <= 1.75:
                return nearest, False
        if handoff is None and qb and qb[0] in now and now[qb[0]]["x"] < los-1:
            return qb[0], True
        return None, False
    reason = "The offensive carrier could not be identified consistently at a decision point."
    loose = False
    for i in range(snap, min(len(frames)-1, start+round(.7*fps)+1)):
        # Never fill a hole in coverage with a view from after release.
        events = _events(frames[i])
        if events & {"pass_forward", "pass_shovel", "fumble_defense_recovered", "qb_sack", "tackle"}:
            break
        if "fumble" in events:
            loose = True
        if "fumble_offense_recovered" in events:
            loose = False
        if i < start or loose:
            continue
        checks = [holder_at(j) for j in range(max(0, i-2), i+1)]
        if len(checks) < 3 or checks[0][0] is None or len({c[0] for c in checks}) != 1:
            continue
        carrier = checks[-1][0]
        now = motion.observed(frames[i])
        if any(sum(roster[pid]["side"] == side for pid in now) < 6 for side in counts):
            reason = "Too few observed players from one team at the decision point."
            continue
        before_i = max(0, i-round(.5*fps))
        before = motion.observed(frames[before_i])
        dt = (frames[i]["frameId"]-frames[before_i]["frameId"])/fps
        if carrier not in before or dt < .2:
            reason = "Observed carrier movement before the decision point is missing."
            continue
        return roster, los, i, carrier, now, before, dt, known_snap, any(c[1] for c in checks), dropback
    raise ValueError(reason)


def review(doc, bundle=None):
    roster, los, start, carrier, now, before, dt, known_snap, inferred, dropback = _context(doc)
    pass_result = doc.get("passResult")
    explicit_pass = pass_result in {"S", "C", "I", "IN"} or any(
        "pass_forward" in _events(f) or "pass_shovel" in _events(f)
        for f in doc.get("frames", [])
    )
    bundle = motion.load() if bundle is None else bundle
    fps = float(doc.get("frameRate") or 10)
    t = (doc["frames"][start]["frameId"]-doc.get("snapFrameId", 1))/fps if known_snap else .5
    nodes = {0.: now}
    for h in (.5, 1., 1.5):
        nodes[h] = motion.predict(now, before, roster, los, t, dt, h, bundle)
    def at(seconds):
        lo = min(1., math.floor((seconds+1e-8)*2)/2); hi = lo+.5
        u = (seconds-lo)/.5
        return {pid: {**nodes[hi][pid], **{a: nodes[lo][pid][a]*(1-u)+nodes[hi][pid][a]*u for a in ("x", "y")}}
                for pid in now}
    defenders = [pid for pid in now if roster[pid]["side"] == "defense"]
    missing_defenders = sum(p["side"] == "defense" for p in roster.values())-len(defenders)
    origin = now[carrier]
    error = float(bundle["cohorts"]["all"]["medianErrorYards"])
    notes = [CAVEAT, "The decision uses observations up to its decision frame; later play outcomes are not inputs."]
    if inferred:
        notes.append("The carrier is inferred from consistent backfield alignment; the ball was not directly confirmed in every frame.")
    if not known_snap:
        notes.append("The clip's snap is unknown. This reviews an observed live-play decision; no snap or actual throw was invented.")
    missing = len(roster)-len(now)
    if missing:
        notes.append(f"{missing} roster players are off camera. A hidden defender can invalidate a window; no pass is recommended with missing tracked defenders.")

    direction = np.array([origin["x"]-before[carrier]["x"], origin["y"]-before[carrier]["y"]])
    direction /= max(float(np.linalg.norm(direction)), 1e-9)
    if np.linalg.norm(direction) < .1:
        direction = np.array([1., 0.])
    def run_path(vector):
        vector = np.asarray(vector, float); vector /= max(float(np.linalg.norm(vector)), 1e-9)
        x, y = origin["x"], origin["y"]; speed = min(7., _distance(origin, before[carrier])/dt)
        path = []; clearance = 60.
        for step in range(1, 16):
            h = step/10; speed = min(7., speed+.35)
            x = float(np.clip(x+speed*vector[0]/10, 10., 110.))
            y = float(np.clip(y+speed*vector[1]/10, .5, 160/3-.5))
            people = at(h); gap = min(math.hypot(people[d]["x"]-x, people[d]["y"]-y) for d in defenders)
            path.append({"x": x, "y": y, "s": speed,
                         "dir": math.degrees(math.atan2(vector[0], vector[1])) % 360})
            clearance = min(clearance, gap)
            if gap <= 1.25 or x == 110 or y in (.5, 160/3-.5):
                break
        # Space traversed before a forecast close approach, not yards gained.
        return {"path": path, "space": x-origin["x"], "clearance": clearance}
    baseline = run_path(direction)
    lanes = {name: run_path(vector) for name, vector in
             (("left", (1., -.7)), ("middle", (1., 0.)), ("right", (1., .7)))}
    lane, best_run = max(lanes.items(), key=lambda pair: pair[1]["space"])
    advantage = best_run["space"]-baseline["space"]
    best_pass = None
    # Unlabeled video is only considered a pass when a stable carrier is still
    # well behind the line. Rushing plays with result ``R`` can use the lane
    # comparison, but cannot accidentally turn into receiver recommendations.
    pass_window = explicit_pass or (pass_result is None and dropback and origin["x"] <= los - 2.5)
    if pass_window and origin["x"] < los and missing_defenders == 0:
        for pid, info in roster.items():
            if pid == carrier or pid not in now or info["side"] != "offense":
                continue
            position = info.get("position")
            # With unknown positions, do not offer interior front players as
            # receivers simply because their backs are uncovered.
            if position and position not in ELIGIBLE:
                continue
            if not position and (abs(now[pid]["x"]-los) < 2.5 and abs(now[pid]["y"]-origin["y"]) < 6):
                continue
            for step in range(3, 16):
                h = step/10; people = at(h); target = people[pid]
                if _distance(origin, target) > 24*h:
                    continue
                sep = min(_distance(target, people[d]) for d in defenders)
                # A conservative corridor check; distance from the passer itself
                # is ignored because ground coordinates do not model release height.
                vec = np.array([target["x"]-origin["x"], target["y"]-origin["y"]])
                length = float(np.dot(vec, vec)); congestion = 0
                for d in defenders:
                    delta = np.array([people[d]["x"]-origin["x"], people[d]["y"]-origin["y"]])
                    u = float(np.dot(delta, vec)/max(length, 1e-9))
                    congestion += int(.15 < u < .9 and np.linalg.norm(delta-u*vec) < 1.5)
                if sep >= 3+1.5*error and not congestion:
                    candidate = {"receiver": pid, "separation": sep, "steps": step, "target": target}
                    if best_pass is None or sep > best_pass["separation"]:
                        best_pass = candidate
                break

    selected, decision, call = None, "no_clear_spatial_improvement", Call("unchanged", "spatial_review")
    reason = (f"Reviewed passing windows and three carrier lanes at this play's decision point. "
              "No alternative cleared the movement-uncertainty margin. This does not establish that the original choice was best.")
    target_id = 0
    if best_pass is not None:
        target_id = best_pass["receiver"]; selected = ("pass", best_pass)
        decision = "consider_earlier_pass"; call = Call("pass", "earlier_window")
        label = roster[target_id].get("name") or roster[target_id].get("trackId") or str(target_id)
        reason = f"Consider a pass to {label} at this decision point: forecast separation is {best_pass['separation']:.1f} yards with no projected defender in the passing corridor."
    elif advantage >= max(1.5, 1.5*error) and best_run["space"] >= 2 and missing_defenders == 0:
        selected = ("run", best_run); decision = "consider_run_lane"; call = Call("run", "carrier_lane", lane)
        reason = f"Consider the {lane} carrier lane: it offers {advantage:.1f} more yards of space before a forecast close approach than continuing the current heading. This is not predicted yards gained."
    evidence = {"method": METHOD, "decision_frame_id": doc["frames"][start]["frameId"],
        "carrier_id": carrier, "carrier_inferred": inferred, "snap_known": known_snap,
        "best_alternative_receiver_id": target_id, "targeted_receiver_id": 0,
        "forecast_horizon_seconds": 1.5, "movement_median_error_yards": error,
        "run_lane": lane, "run_space_advantage_yards": round(advantage, 2),
        "lanes_compared": 3, "tracked_player_count": len(now), "roster_complete": len(now) == 22,
        "missing_defenders": missing_defenders, "decision": decision,
        "reason": reason, "predicted_receiver_separation_yards": best_pass["separation"] if best_pass else None}
    rec = Recommendation(doc.get("playId"), doc.get("gameId"), call, "low",
                         assumptions=notes, evidence=evidence)
    flat = {"decision": decision, "targetNflId": target_id, "targetedNflId": 0,
            "reason": reason, "caveat": CAVEAT, "method": METHOD}
    result = copy.deepcopy(doc)
    result.update(reviewOnly=selected is None, recommendation=flat, dataNotes=notes,
                  realPlayDescription=doc.get("description", ""), description=reason)
    if selected is not None:
        kind, choice = selected
        steps = choice["steps"] if kind == "pass" else len(choice["path"])
        result["frames"] = copy.deepcopy(doc["frames"][:start+1])
        start_id = doc["frames"][start]["frameId"]
        for step in range(1, steps+1):
            h = step/10; people = at(h)
            if kind == "run":
                people[carrier] = choice["path"][step-1]
                ball = {**{a: people[carrier][a] for a in ("x", "y")}, "z": 1., "carrierNflId": carrier}
            else:
                u = step/steps; target = choice["target"]
                ball = {a: origin[a]*(1-u)+target[a]*u for a in ("x", "y")}
                ball["z"] = 2.2*(1-u)+1.5*u+5.365*(steps/10)**2*u*(1-u)
            ball["dataOrigin"] = "model"
            result["frames"].append({"frameId": start_id+step, "ball": ball,
                "players": [{**now[pid], **p, "nflId": pid, "dataOrigin": "model", "observed": False, "estimated": True}
                            for pid, p in people.items()], "events": [], "event": None})
            for p in result["frames"][-1]["players"]:
                p.pop("originalObservation", None)
        result.update(simulated=True, suggested=True, simulatedFrom=doc.get("playId"), simulationStartFrameId=start_id)
        result.setdefault("provenance", {})["modelReview"] = {"method": METHOD, "retrospective": True,
            "maxHorizonSeconds": 1.5, "decisionFrameId": start_id, "noOutcomePrediction": True}
    return result, rec.to_json()


def video_review(track, report):
    """Different inputs from pass-flight review; common geometry gates still apply."""
    registration = track.meta.get("registration") or {}
    if registration and not registration.get("trustworthy", True):
        raise ValueError("The field projection is untrustworthy.")
    if not report.sides or report.sides.confidence < .75:
        raise ValueError("The offensive and defensive teams could not be identified reliably.")
    role_check = track.meta.get("identity", {}).get("roleCheck")
    if role_check and (not role_check.get("available") or role_check.get("overCapacity")):
        raise ValueError("Automatic athlete/official roster verification needs recovery.")
    from gridiron_tracking.hindsight import to_play_json
    doc = to_play_json(track)
    doc["spatialVideo"] = True
    return review(doc)
