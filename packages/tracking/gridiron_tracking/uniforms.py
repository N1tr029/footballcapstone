"""Estimate team kit colours from the early tracked poses, without changing any tracks.

Lighting and small/occluded bodies make exact textile colours underdetermined.
Sample each athlete independently and require several different athletes per team.
Never assign an identity, team, number or position from these colours.
"""
from __future__ import annotations

from collections import defaultdict
from functools import lru_cache
import math
from pathlib import Path

import cv2
import numpy as np


def estimate(track, video: Path) -> list[dict]:
    """Use trusted clip storage for the video and only numeric boxes from the tracker."""
    identity = track.meta.get("identity") or {}
    boxes = identity.get("sourceBoxes") or {}
    if not boxes:
        return []
    anchor = int(identity.get("anchorSourceFrame", 0))
    fps = max(1, float(track.meta.get("fps_in", 30)))
    times = sorted(int(k) for k in boxes if str(k).isdigit() and anchor <= int(k) <= anchor + min(120, fps * 2))
    if len(times) < 3:
        return []
    stride = max(1, math.ceil(len(times) / 7))
    picks = []
    for frame in times[::stride]:
        players = []
        for key, box in boxes[str(frame)].items():
            if key not in track.roster or not isinstance(box, (tuple, list)) or len(box) != 4:
                continue
            team = track.roster[key].team
            if not team or team in ("unknown", "?") or not all(math.isfinite(n) for n in box):
                continue
            players.append((key, team, tuple(round(n) for n in box)))
        if players:
            picks.append((frame, tuple(players)))
    if len(picks) < 3:
        return []
    stat = video.stat()
    return _sample(str(video), stat.st_size, stat.st_mtime_ns, tuple(picks))


@lru_cache(maxsize=48)
def _sample(video, size, modified, picks):
    from .video import decoded_frames
    regions = defaultdict(lambda: defaultdict(list))
    choice = dict(picks)
    shared = decoded_frames(Path(video), list(choice))
    for frame, image in (shared.items() if shared is not None else _read_picks(video, choice)):
        for key, team, (x, y, right, bottom) in choice[frame]:
            w, h = right - x, bottom - y
            if h < 34 or w < 12 or h < w or x < 0 or y < 0 or right > image.shape[1] or bottom > image.shape[0]:
                continue
            crop = cv2.resize(image[y:bottom, x:right], (32, 72), interpolation=cv2.INTER_AREA)
            regions[team][key].append(crop)
    return from_crops(regions)


def _read_picks(video, choice):
    cap = cv2.VideoCapture(video)
    try:
        first = min(choice)
        if first and not cap.set(cv2.CAP_PROP_POS_FRAMES, first):
            return
        for frame in range(first, max(choice) + 1):
            if not cap.grab():
                break
            if frame not in choice:
                continue
            ok, image = cap.retrieve()
            if ok:
                yield frame, image
    finally:
        cap.release()


def _hex(color):
    return '#' + ''.join(f'{v:02X}' for v in np.clip(np.rint(color), 0, 255).astype(int))


def _region(patches):
    # Keep saturated green fabric. Reject the low-saturation green of common turf.
    hsv = np.stack([cv2.cvtColor(pic, cv2.COLOR_BGR2HSV) for pic in patches])
    h, s, v = hsv.transpose(3, 0, 1, 2).astype(float)
    grass = (h >= 31) & (h <= 89) & (s < 168) & (v < 190)
    use = ~grass & (v > 12)
    rgb = patches[:, :, :, ::-1]
    def proportion(mask):
        return float(np.median((mask & use).sum(axis=(1,2)) / np.maximum(1, use.sum(axis=(1,2)))))
    white = (v > 178) & (s < 60)
    dark = (v < 90)
    warm = (h >= 9) & (h < 27) & (v >= 165) & (s > 78)
    # Pick a coherent, saturated colour rather than averaging grass, skin and fabric.
    vivid = (s > 103) & (v > 88) & ((h < 8) | (h >= 18)) & use
    peak = np.bincount(((h[vivid] + 5) % 180 // 10).astype(int), minlength=18).argmax()
    color = vivid & (((h + 5) % 180 // 10) == peak)
    return dict(light=proportion(white), dark=proportion(dark), gold=proportion(warm),
                chroma=proportion(color), rgb=np.median(rgb[color],axis=0) if color.any() else None,
                shade=np.median(rgb[dark & use],axis=0) if (dark & use).any() else None)


def _paint(stats):
    if stats['chroma'] > .23:
        return stats['rgb']
    if stats['light'] > .25 and stats['light'] > stats['dark']:
        return [241, 241, 238]
    if stats['dark'] > .41:
        # Preserve the cast of dark fabric while compensating for direct sun.
        return np.clip(np.array(stats['shade']) * .68, 17, 67)
    if stats['chroma'] > .13:
        return stats['rgb']
    return None


def _repeated_tone(chests, light):
    """Recover diluted ink on white or the colour cast of dark fabric.

    Count players, not pixels. Ignore skin, turf and the arm edges. Each
    player's three crops have to agree in at least two views.
    """
    patches = chests[:, :, 2:-2]
    hsv = np.stack([cv2.cvtColor(p, cv2.COLOR_BGR2HSV) for p in patches])
    h, s, v = hsv.transpose(3, 0, 1, 2).astype(float)
    use = ((h < 8) | (h >= 25)) & ((h < 35) | (h > 90) | (s > 168))
    if light:
        use &= (s > 76) & (v > 120)
    else:
        use &= (s > 36) & (v > 39) & (v < 93)
    if not use.any():
        return None
    bins = ((h + 7) % 180 // 15).astype(int)
    peak = np.bincount(bins[use], minlength=12).argmax()
    pixels = use & (np.abs((h - peak*15 + 90) % 180 - 90) <= 11)
    votes = (pixels.sum((1, 2)) >= 4).reshape(-1, 3).sum(1) >= 2
    if votes.sum() < max(3, len(votes)*.5):
        return None
    tone = np.median(patches[pixels], axis=0)[::-1]
    # Undo part of the white bleed from downsampling small coloured strokes.
    if light:
        return np.clip(tone - .72*tone.min(), 0, 255)
    return np.clip(tone*.84 - .75*(tone.max()-tone), 14, 78)


def from_crops(regions):
    kits = []
    for club, tracks in sorted(regions.items()):
        players = [crops for crops in tracks.values() if len(crops) >= 2]
        if len(players) < 3:
            continue
        # Balance track contributions so one persistent identity cannot dominate.
        boxes = np.stack([crops[i] for crops in players for i in (0,len(crops)//2,-1)])
        head = _region(boxes[:, 1:12, 6:26])
        chest = _region(boxes[:, 13:29, 7:25])
        thigh = _region(boxes[:, 31:44, 6:26])
        jersey = _paint(chest)
        if jersey is None:
            continue
        light = np.mean(jersey) > 155
        tone = _repeated_tone(boxes[:, 13:29, 7:25], light)
        if not light and chest['dark'] > .41 and tone is not None and np.ptp(jersey) < 12:
            jersey = tone
        helmet = _paint(head)
        pants = _paint(thigh)
        if head['dark'] > .32 and head['dark'] > head['light'] and not light:
            helmet = jersey
        # Gold shells and pants in sun have a wide spread of highlights.
        if thigh['gold'] > .13 and head['gold'] > .04:
            pants = [207, 162, 100]
            helmet = [211, 166, 105]
        elif not light and thigh['light'] > .18 and thigh['light'] > chest['light'] + .065:
            pants = [179, 182, 189]
        accent = chest['rgb'] if chest['chroma'] > .017 else None
        if light and chest['chroma'] > .006 and chest['rgb'] is not None:
            # Red number edges often wash pink in a downsampled white shirt.
            r,g,b = chest['rgb']
            if r > g * 1.7 and r > b * 1.35:
                accent = np.clip([r * .81, g * .23, b * .33],0,255)
        elif light and tone is not None:
            accent = tone
        if accent is None or np.linalg.norm(np.array(jersey) - accent) < 88:
            accent = [36,42,57] if light else [239,241,244]
        if helmet is None:
            helmet = jersey
        if pants is None:
            pants = jersey
        kits.append(dict(club=club, jersey=_hex(jersey), helmet=_hex(helmet),
                         pants=_hex(pants), trim=_hex(accent), sampledPlayers=len(players)))
    if len(kits) != 2:
        return []
    a,b = [np.array(list(bytes.fromhex(k['jersey'][1:]))) for k in kits]
    if np.linalg.norm(a - b) < 60:
        return []
    return kits


def pad_scales(track):
    """Mild visual variation only. Squatting and motion also affect the box ratio."""
    ratios = defaultdict(list)
    identity = track.meta.get("identity") or {}
    start = identity.get("anchorSourceFrame", 0)
    for frame, group in (identity.get("sourceBoxes") or {}).items():
        if not 0 <= int(frame) - start <= track.meta.get("fps_in", 30) * 2:
            continue
        for key, (x, y, right, bottom) in group.items():
            if bottom - y > 38 and right - x > 12:
                ratio = (right - x) / (bottom - y)
                if .25 <= ratio <= 1.25:
                    ratios[key].append(ratio)
    return {key: round(float(np.clip(1 + (np.median(values) - .47) * .31, .975, 1.135)), 3)
            for key, values in ratios.items() if len(values) >= 5}
