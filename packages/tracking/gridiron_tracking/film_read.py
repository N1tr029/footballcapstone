"""Measurements for situational review, before replay smoothing and gap filling.

All coordinates are in the offense's frame of reference. Positions come from
the prepared observations, never a suggested timeline or a simulated outcome.
"""
from __future__ import annotations

from math import hypot, isfinite
from statistics import median


def _lane(y, middle):
    return "middle" if abs(y-middle) <= 3 else "right" if y > middle else "left"


def _defense(track, report, los):
    meta = track.meta
    snap = meta.get("clip", {}).get("snap_source_frame")
    fps = meta.get("fps_in")
    if snap is None or not fps or (meta.get("snap_estimate") or {}).get("confidence", 1) < .6:
        return {"reason": "The snap could not be timed reliably."}
    team, other = meta.get("possessionTeam"), meta.get("defensiveTeam")
    if not team or not other or team == other or not report.sides or report.sides.confidence < .7:
        return {"reason": "Possession is unclear."}
    identity = meta.get("identity", {})
    roles = identity.get("roleCheck")
    if roles and (not roles.get("available") or roles.get("overCapacity")):
        return {"reason": "The athlete and official check was inconclusive."}

    # Require a real source box near each replay sample. Resampling alone can
    # bridge a missed detection, and display tracks can bridge much longer gaps.
    boxes = sorted((int(k), v) for k, v in identity.get("sourceBoxes", {}).items()
                   if -.36*fps <= int(k)-snap <= 1.16*fps)
    hidden = identity.get("observationChecks", {}).get("hiddenFeet", {})
    if not boxes:
        return {"reason": "No source detections around the snap."}
    frames = []
    for f in track.frames:
        if f.t < -.3:
            continue
        if f.t > 1.1 or set(f.events) & {"pass_forward", "pass_shovel", "fumble", "tackle",
                                       "qb_sack", "pass_arrived", "pass_outcome_caught"}:
            break
        want = snap + f.t*fps
        idx, found = min(boxes, key=lambda pair: abs(pair[0]-want))
        if abs(idx-want) > .052*fps or (frames and idx == frames[-1][1]):
            continue
        seen = {k:p for k,p in f.players.items() if k in found and idx not in hidden.get(k, ())
                and k in track.roster and 0 <= p.x <= 120 and 0 <= p.y <= 53.34}
        frames.append((f.t, idx, seen))
    before = [(t,i,p) for t,i,p in frames if t <= 0]
    after = [(t,i,p) for t,i,p in frames if t > 0]
    if len(before) < 2 or before[-1][0] < -.1 or len(after) < 5 or after[-1][0] < .6:
        return {"reason": "Need observations before the snap and through the first step."}

    def location(points):
        return median(p.x for p in points), median(p.y for p in points)

    align, motion = {}, {}
    for pid, player in track.roster.items():
        start = [p[pid] for _, _, p in before if pid in p]
        path = [(t,p[pid]) for t,_,p in after if pid in p]
        if len(start) < 2 or pid not in before[-1][2]:
            continue
        x, y = location(start)
        if hypot(x-start[-1].x, y-start[-1].y) > 1.25:
            continue
        align[pid] = x,y
        if player.team != other or len(path) < max(5, len(after)*.65) or path[-1][0] < after[-1][0]-.11:
            continue
        trace = [(before[-1][0],start[-1]), *path]
        if any(b-a > .31 or hypot(p.x-q.x,p.y-q.y) > .56+11*(b-a)
               for (a,p), (b,q) in zip(trace, trace[1:])):
            continue
        motion[pid] = location([p for t,p in path if t >= after[-1][0]-.21])

    offense = {k:p for k,p in align.items() if track.roster[k].team == team}
    defense = {k:p for k,p in align.items() if track.roster[k].team == other}
    if (sum(los-9 < x < los+.75 for x,_ in offense.values()) < 5
            or sum(los-.75 < x < los+22 for x,_ in defense.values()) < 5 or len(motion) < 4):
        return {"reason": "Too few consistent defenders or offensive landmarks around the snap."}
    front = [y for x,y in offense.values() if los-2.6 <= x <= los+.65]
    if len(front) < 3:
        return {"reason": "The offensive front is unclear."}
    # Densest nine-yard section near the line, excluding split receivers.
    cluster = min(([z for z in front if y <= z <= y+9] for y in front),
                  key=lambda group:(-len(group), abs(median(group)-26.67)))
    if len(cluster) < 3:
        return {"reason": "The offensive front is unclear."}
    middle = (min(cluster)+max(cluster)) / 2
    rush, cushion, shift = [], [], []
    for pid,(u,v) in motion.items():
        x,y = defense[pid]
        if not -.5 <= x-los <= 18:
            continue
        if u <= los-.8 and x-u >= 1.65:
            rush.append((x-u, pid))
        if 1.5 <= x-los <= 12 and u-x >= 1.45 and abs(y-middle) >= 5:
            matches = [k for k,(a,b) in offense.items() if abs(b-y) <= 3.5 and los-4 < a <= los+.6]
            if matches:
                cushion.append((u-x, pid))
        if abs(v-y) >= 2 and abs(x-u) < abs(v-y) and x-los >= 1.25:
            shift.append((abs(v-y), pid))

    if rush:
        # Report inside penetration first when an edge player is also upfield.
        # A wide arc past the tackle alone need not be a pressure on the QB.
        kind = "penetration"
        _, key = max(rush, key=lambda item: (abs(defense[item[1]][1]-middle) <= 3, item[0]))
    elif cushion:
        kind, (_, key) = "bail", max(cushion)
    elif shift:
        kind, (_, key) = "shift", max(shift)
    else:
        return {"reason": "No clear penetration, outside retreat or lateral break in the observed tracks."}
    x,y = defense[key]
    u,v = motion[key]
    # A film pointer must land on the measured player, including when the
    # decoder is showing the original full-resolution file or a scaled copy.
    # No rectangles for hidden feet, missing intervals or synthetic poses.
    marks = []
    size = meta["clip"].get("image_size")
    if size and len(size)==2 and min(size)>0:
        w,h = size
        source = dict(boxes)
        for _,frame,players in frames:
            if key not in players:
                continue
            x1,y1,x2,y2 = source[frame][key]
            if 0 <= x1 < x2 <= w and 0 <= y1 < y2 <= h:
                marks.append(dict(frame=frame, box=[round(n,6) for n in (x1/w,y1/h,x2/w,y2/h)]))
    return dict(marks=marks, kind=kind, lane=_lane(y,middle), defender=key, startDepth=round(x-los,1),
                endDepth=round(u-los,1), lateral=round(v-y,1), tracked=len(motion),
                front=sum(-.5 <= a-los <= 2.5 and abs(b-middle) <= 6 for a,b in defense.values()),
                rushers=len(rush), snapSourceFrame=snap, readSourceFrame=after[-1][1],
                seconds=round(after[-1][0],2), fps=fps, sideSource=report.sides.method)


def analyze(track, report):
    meta = track.meta
    score = dict(meta.get("scoreboard") or {})
    result = {"scoreboard": score, "scanned": "scoreboard" in meta}
    if meta.get("clip", {}).get("snap_source_frame") is not None and meta.get("fps_in"):
        result.update(snapSourceFrame=meta["clip"]["snap_source_frame"], fps=meta["fps_in"])
    los = report.line_of_scrimmage
    if (not meta.get("registration", {}).get("trustworthy", False)
            or meta.get("tracking_quality", {}).get("cameraWarnings")):
        result["reason"] = "Field alignment is unreliable."
    elif not los or not isfinite(los) or not 10 < los < 110 or not report.line_source:
        result["reason"] = "No reliable line of scrimmage."
    else:
        gap = (meta.get("broadcast") or {}).get("measured_gap_yards")
        distance = score.get("distance", "")
        if distance.isdigit() and (int(distance)+los > 110.6 or
                                   (gap is not None and abs(int(distance)-gap) > 1.5)):
            result["reason"] = "The graphic and the field markers disagree. Check the spot."
        elif distance == "Goal" and los < 85:
            result["reason"] = "Check the goal line against the graphic."
        else:
            result.update(line=los, lineSource=report.line_source)
            result.update(_defense(track, report, los))
    return result
