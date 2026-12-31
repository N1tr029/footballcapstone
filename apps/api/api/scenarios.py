"""User-selected illustrations in the existing replay JSON, never model verdicts.

Only the selected runner and/or ball changes. Other players keep their measured
or estimated tracks; no defensive response, catch, tackle or score is predicted.
"""
from __future__ import annotations

import copy
import math

THROWS = {"pass_forward", "pass_shovel"}
LINE = {"C", "G", "T", "OL", "OT", "OG"}


def _events(frame):
    return set(frame.get("events") or []) | {frame.get("event")}


def _player(frame, pid):
    return next((p for p in frame.get("players", []) if p["nflId"] == pid), None)


def _context(doc):
    if doc.get("simulated") or not doc.get("frames"):
        raise ValueError("Choose the original play before creating a what-if.")
    # Video readiness also verifies sides and field projection. An illustration
    # must not turn uncertain teams or a guessed throw into accepted evidence.
    if "analysisReady" in doc or doc.get("sourceVideo"):
        if not doc.get("analysisReady"):
            raise ValueError("This clip needs reliable team, field and pass evidence before creating a what-if.")
    frames = doc["frames"]
    throw = next((i for i, f in enumerate(frames) if _events(f) & THROWS), None)
    snap = next((i for i, f in enumerate(frames) if f["frameId"] == doc.get("snapFrameId")), None)
    if throw is None and snap is None:
        raise ValueError("This play has no supported snap or throw to start a what-if.")
    # For runs use the handoff when available; otherwise the first half-second
    # after the snap. Pass scenarios always branch at the supported release.
    start = throw if throw is not None else next(
        (i for i, f in enumerate(frames) if "handoff" in _events(f)),
        min(snap + max(1, round((doc.get("frameRate") or 10) * .5)), len(frames) - 1))
    frame = frames[start]
    offense = [p for p in doc.get("players", []) if p.get("side") == "offense"]
    defense = [p for p in doc.get("players", []) if p.get("side") == "defense"]
    if not offense or not defense or len(offense) > 11 or len(defense) > 11:
        raise ValueError("The play needs two valid teams with at most 11 players each.")
    ball = frame.get("ball")
    candidates = [(p, _player(frame, p["nflId"])) for p in offense if p.get("position") not in LINE]
    candidates = [(p, s) for p, s in candidates if s is not None]
    if not ball or not candidates or not all(math.isfinite(float(ball.get(k, math.nan))) for k in ("x", "y")):
        raise ValueError("The ball carrier cannot be located at the decision point.")
    holder, pos = min(candidates, key=lambda pair: math.hypot(pair[1]["x"]-ball["x"], pair[1]["y"]-ball["y"]))
    if math.hypot(pos["x"]-ball["x"], pos["y"]-ball["y"]) > 4:
        raise ValueError("The ball is too far from a known offensive player at the decision point.")
    return start, throw, holder, offense


def options(doc):
    try:
        start, throw, holder, offense = _context(doc)
    except (ValueError, TypeError, KeyError) as e:
        return {"available": False, "reason": str(e), "receivers": []}
    receivers = [p for p in offense if p["nflId"] != holder["nflId"] and p.get("position") not in LINE
                 and _player(doc["frames"][start], p["nflId"]) is not None]
    return {"available": True, "passAvailable": throw is not None and bool(receivers),
            "runAvailable": start < len(doc["frames"]) - 1, "carrier": holder,
            "receivers": receivers, "startFrameId": doc["frames"][start]["frameId"],
            "reason": "Illustration only. Other players keep their original paths; reactions and outcomes are not predicted."}


def create(doc, kind: str, player_id: int = 0, direction: str = "middle"):
    start, throw, holder, offense = _context(doc)
    if kind not in {"pass", "run"} or direction not in {"left", "middle", "right"}:
        raise ValueError("Choose pass or run, and a valid direction.")
    if start >= len(doc["frames"]) - 1:
        raise ValueError("There is no tracking after this decision point.")
    out = copy.deepcopy(doc)
    frames, fps = out["frames"], float(doc.get("frameRate") or 10)
    origin = _player(frames[start], holder["nflId"])
    end = None
    assumptions = ["Chosen by you, not the model's recommendation.",
                   "Other players keep their original paths, including tracking estimates. Defensive reactions are not predicted.",
                   "No catch, tackle, yards gained, points or win probability is predicted."]
    if kind == "pass":
        if throw is None:
            raise ValueError("This play has no supported throw. A pass illustration is unavailable.")
        eligible = {p["nflId"] for p in options(doc)["receivers"]}
        if player_id not in eligible:
            raise ValueError("Choose a visible eligible receiver on the offense.")
        for i in range(start + 1, len(frames)):
            receiver = _player(frames[i], player_id)
            if receiver and math.hypot(receiver["x"]-origin["x"], receiver["y"]-origin["y"]) <= 24 * (i-start)/fps:
                end = i
                break
        if end is None:
            raise ValueError("There is not enough tracked time for the ball to reach this receiver.")
        target = _player(frames[end], player_id)
        duration = (end-start)/fps
        for i in range(start, end+1):
            u = (i-start)/(end-start)
            frames[i]["ball"] = {"x": origin["x"]+(target["x"]-origin["x"])*u,
                                  "y": origin["y"]+(target["y"]-origin["y"])*u,
                                  "z": 2.2*(1-u)+1.5*u+5.365*duration**2*u*(1-u),
                                  "s": 0, "dataOrigin": "user_what_if", "carrierNflId": 0}
        title = "What if we passed to " + _label(next(p for p in offense if p["nflId"] == player_id)) + "?"
        assumptions.append("Ball speed is capped at 24 yards/second; the illustration stops at arrival without assuming a catch.")
    else:
        player_id = holder["nflId"]
        vx, vy = 1., {"left": .65, "middle": 0., "right": -.65}[direction]
        norm = math.hypot(vx, vy); vx /= norm; vy /= norm
        x, y, speed = origin["x"], origin["y"], min(7., max(0., float(origin.get("s") or 0)))
        end = min(len(frames)-1, start + int(3*fps))
        for i in range(start, end+1):
            if i > start:
                speed = min(7., speed+3.5/fps)
                x = min(110., max(10., x+speed*vx/fps)); y = min(160/3-.5, max(.5, y+speed*vy/fps))
            player = _player(frames[i], player_id)
            if player is None:
                player = copy.deepcopy(origin); frames[i]["players"].append(player)
            player.update(x=x, y=y, s=speed, dir=(90-math.degrees(math.atan2(vy,vx)))%360,
                          o=(90-math.degrees(math.atan2(vy,vx)))%360, dataOrigin="user_what_if", observed=False, estimated=True)
            player.pop("originalObservation", None)
            frames[i]["ball"] = {"x":x,"y":y,"z":1.,"s":speed,"carrierNflId":player_id,"dataOrigin":"user_what_if"}
            defenders = {p["nflId"] for p in doc["players"] if p.get("side") == "defense"}
            contact = any(math.hypot(p["x"]-x,p["y"]-y)<1. for p in frames[i]["players"] if p["nflId"] in defenders)
            if i > start and (contact or x >= 110. or y in (.5, 160/3-.5)):
                end = i; break
        title = "What if " + _label(holder) + " ran " + direction + "?"
        assumptions.append("The existing carrier keeps the ball. Speed caps at 7 yards/second with 3.5 yards/second² acceleration; stops near a defender, boundary or after 3 seconds. Contact is not a simulated tackle.")
    for i in range(start, end+1):
        frames[i]["events"] = list(_events(frames[i]) & THROWS) if i == start and kind == "pass" else []
        frames[i]["event"] = next(iter(frames[i]["events"]), None)
    out.update(frames=frames[:end+1], simulated=True, suggested=False,
               simulatedFrom=doc["playId"], simulationStartFrameId=frames[start]["frameId"],
               passResult="", description=title, realPlayDescription=doc.get("description", ""),
               scenario={"author":"user","kind":kind,"playerNflId":player_id,"direction":direction,
                         "title":title,"assumptions":assumptions}, dataNotes=assumptions)
    out.pop("recommendation", None)
    return out


def _label(p):
    return p.get("name") or p.get("trackId") or str(p["nflId"])
