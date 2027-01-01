"""Offline single-shot registration from football paint in a sideline view.

Five-yard stripes determine the longitudinal coordinate up to translation.
Regular one-yard dashes or both sidelines constrain the other dimension.
The estimator keeps that translation explicit when it cannot see both goals.
"""

from __future__ import annotations

from dataclasses import dataclass
from itertools import combinations

import numpy as np

from .. import field
from .homography import transform


class FieldNotFound(ValueError):
    """The shot does not constrain a safe field map."""


@dataclass
class FieldEstimate:
    matrix: list[list[float]]
    frame: int
    level: str
    relative: bool
    rms_yards: float
    method: str
    warnings: list[str]
    line_count: int


_LEVELS = {"nfl": field.NFL, "college": field.NCAA, "high_school": field.HIGH_SCHOOL}
_FAILURE = (
    "No reliable field map. Use a clear sideline view with several five-yard "
    "lines and both rows of hash marks, or supply calibration points."
)


def _mask(image):
    import cv2

    h, w = image.shape[:2]
    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
    grass = cv2.inRange(hsv, (25, 30, 24), (94, 255, 255))
    if cv2.countNonZero(grass) < 0.15 * w * h:
        raise FieldNotFound(_FAILURE)
    # Require a neighborhood of actual grass. This excludes the scoreboard,
    # white clothing in the stands, and sky while preserving a sideline edge.
    radius = max(7, h // 35)
    support = cv2.boxFilter(grass, -1, (2 * radius + 1,) * 2)
    white = cv2.inRange(hsv, (0, 0, 125), (179, 86, 255))
    white[support < 51] = 0
    if cv2.countNonZero(white) < h * 1.7:
        raise FieldNotFound(_FAILURE)
    return white


def _lines(mask, *, horizontal=False):
    """Consensus center of a painted stripe, excluding its breaks and crossings.

    Return center intercept, slope, support and observed extent along the
    primary axis. Transposing the image gives the sideline candidates.
    """
    import cv2

    if horizontal:
        mask = mask.T.copy()
    h, w = mask.shape
    span = (0.22 if horizontal else 0.14) * h
    segments = cv2.HoughLinesP(
        mask,
        1,
        np.pi / 720,
        max(25, int(span * 0.55)),
        minLineLength=span,
        maxLineGap=max(5, int(0.04 * h)),
    )
    if segments is None:
        return np.empty((0, 5))
    segments = segments.reshape(-1, 4).astype(float)
    ordered = sorted(segments, key=lambda s: -abs(s[3] - s[1]))
    radius = max(5, int(min(w, h) * 0.013))
    y = np.arange(h)
    offsets = np.arange(-radius, radius + 1)
    lines = []
    for x1, y1, x2, y2 in ordered[:180]:
        if abs(y2 - y1) < span or abs(x2 - x1) > (0.48 if horizontal else 2.0) * abs(y2 - y1):
            continue
        slope = (x2 - x1) / (y2 - y1)
        center = x1 + (h * 0.5 - y1) * slope
        if any(abs(center - c) < radius and abs(slope - s) < 0.035 for c, s, *_ in lines):
            continue
        for _ in range(3):
            x = np.rint(center + (y - h * 0.5) * slope).astype(int)[:, None] + offsets
            hit = (x >= 0) & (x < w) & (mask[y[:, None], x.clip(0, w - 1)] > 0)
            size = hit.sum(axis=1)
            valid = (size > 0) & (size < len(offsets) * 0.9)
            if valid.sum() < span:
                break
            coords = (hit * x).sum(axis=1) / np.maximum(1, size)
            error = coords - center - (y - h * 0.5) * slope
            valid &= np.abs(error - np.median(error[valid])) < max(2.0, radius * 0.46)
            if valid.sum() < span:
                break
            slope, center = np.polyfit(y[valid] - h * 0.5, coords[valid], 1)
        else:
            if not any(abs(center - c) < radius and abs(slope - s) < 0.035 for c, s, *_ in lines):
                lines.append((center, slope, int(valid.sum()), y[valid][0], y[valid][-1]))
    return np.array(sorted(lines, key=lambda z: -z[2])[:28], float).reshape(-1, 5)


def _stripes(lines, w, h):
    """Find a family of converging, regularly spaced lines and index it.

    Intersect each line with the center image row. On a level sideline
    camera these intercepts are affine in yard number. Refine to a full
    projective mapping so a small camera roll is allowed.
    """
    if len(lines) < 3:
        raise FieldNotFound(_FAILURE)
    lines = lines[np.argsort(lines[:, 0])]
    u, slope, support = lines[:, :3].T
    best, score = None, 0.0
    for i, j in combinations(range(len(lines)), 2):
        gap = u[j] - u[i]
        if gap < max(20, w / 38) or gap > w * 0.48:
            continue
        k = np.rint((u - u[i]) / gap).astype(int)
        ok = (np.abs(u - u[i] - gap * k) <= 0.16 * gap) & (
            np.abs(slope - slope[i] - (slope[j] - slope[i]) * k) < 0.07
        )
        inds = np.flatnonzero(ok)
        if len(inds) < 3:
            continue
        if len(np.unique(k[inds])) != len(inds):
            continue
        span = np.ptp(k[inds])
        if span > 24 or span > 1.75 * len(inds) or np.sum(np.diff(k[inds]) == 1) < 2:
            continue
        quality = np.sum(support[inds] / h + 0.25) - 0.18 * (span + 1 - len(inds))
        if quality > score:
            best, score = (inds, k), quality
    if best is None:
        raise FieldNotFound(_FAILURE)

    inds, k = best
    k -= k[np.argmin(abs(u - w / 2))]
    # A pencil of image lines has the form
    # u = (a + b*v + k*(c + d*v)) / (1 + e*k).
    # Solve at each end of the observed stripe in normalized image units.
    normalize = np.array([[1 / w, 0, -0.5], [0, 1 / h, -0.5], [0, 0, 1.0]])
    for _ in range(3):
        v = lines[:, 3:5] - h / 2
        x = (u[:, None] + slope[:, None] * v) / w - 0.5
        y = v / h
        index = np.repeat(k[inds], 2)
        yy, xx = y[inds].ravel(), x[inds].ravel()
        design = np.column_stack([np.ones(len(xx)), yy, index, index * yy, -index * xx])
        a, b, c, d, e = np.linalg.lstsq(design, xx, rcond=None)[0]
        pencil = np.array([[1.0, -b, -a], [-e, d, c]]) @ normalize
        samples = np.stack([x * w + w / 2, v + h / 2, np.ones_like(x)], axis=-1)
        t = samples @ pencil.T
        if np.min(t[inds, :, 1]) < 0.001:
            raise FieldNotFound(_FAILURE)
        reading = t[:, :, 0] / np.maximum(t[:, :, 1], 1e-6)
        k = np.rint(reading.mean(axis=1)).astype(int)
        residual = np.max(np.abs(reading - k[:, None]), axis=1)
        inds = np.flatnonzero(residual < 0.085)
        if len(inds) < 3 or len(np.unique(k[inds])) != len(inds):
            raise FieldNotFound(_FAILURE)

    if np.ptp(u[inds]) < 0.24 * w or np.ptp(k[inds]) > 24:
        raise FieldNotFound(_FAILURE)
    return pencil, lines[inds], k[inds], np.sqrt(np.mean(residual[inds] ** 2)) * 5


def _row_marks(mask, pencil, indices):
    """Extract rows of compact dashes with one-yard phase between stripes."""
    import cv2

    h, w = mask.shape
    _, _, stats, centers = cv2.connectedComponentsWithStats(mask, 8)
    bw, bh, area = stats.T[2:]
    valid = (area >= 3) & (bw < w * 0.035) & (bh < h * 0.09) & (bh > 1)
    pts = np.column_stack([centers[valid], np.ones(valid.sum())])
    coord = pts @ pencil.T
    yard = 5 * coord[:, 0] / np.maximum(coord[:, 1], 1e-6)
    hit = (
        (np.abs(yard - np.rint(yard)) < 0.20)
        & (np.rint(yard) % 5 != 0)
        & (yard >= 5 * indices.min() - 5)
        & (yard <= 5 * indices.max() + 5)
    )
    data = np.column_stack([pts[:, :2], np.rint(yard), bh[valid], area[valid]])[hit]
    data = data[np.argsort(-data[:, 4])[:300]]
    rows = []
    tolerance = max(2.2, h * 0.004)
    # A row needs a long baseline. Use pairs on opposite sides of the
    # visible area, then refit the centers of its consensus dashes.
    for _ in range(5):
        if len(data) < 5:
            break
        u, v = data[:, 0] - w / 2, data[:, 1]
        i, j = np.triu_indices(min(110, len(data)), k=1)
        good = (np.abs(u[i] - u[j]) > 0.19 * w) & (np.abs(v[i] - v[j]) < 0.48 * np.abs(u[i] - u[j]))
        i, j = i[good], j[good]
        if not len(i):
            break
        slopes = (v[i] - v[j]) / (u[i] - u[j])
        intercept = v[i] - slopes * u[i]
        deviations = np.abs(slopes[:, None] * u + intercept[:, None] - v)
        count = (deviations <= tolerance).sum(axis=1)
        inlier = deviations[np.argmax(count)] <= tolerance
        if np.sum(inlier) < 5:
            break
        slope, center = np.polyfit(u[inlier], v[inlier], 1)
        inlier = np.abs(u * slope + center - v) <= tolerance
        line = data[inlier]
        data = data[~inlier]
        if len(line) < 5 or np.ptp(line[:, 0]) < 0.21 * w:
            continue
        unique = np.unique(line[:, 2])
        if len(unique) < 5 or np.ptp(unique) < 5 or len(unique) < 0.35 * np.ptp(unique):
            continue
        rows.append((center, slope, line))
    return sorted(rows, key=lambda row: row[0])


def _camera_error(H, w, h):
    # Under a centered square-pixel camera the two field axes have equal
    # length and are perpendicular after undoing the unknown focal length.
    a = H[:2, :2] - np.array([[w / 2], [h / 2]]) * H[2, :2]
    f = np.geomspace(0.25 * w, 8 * w, 100)
    cols = np.empty((len(f), 3, 2))
    cols[:, :2] = a
    cols[:, 2] = f[:, None] * H[2, :2]
    norm = np.linalg.norm(cols, axis=1)
    cosine = np.sum(cols[:, :, 0] * cols[:, :, 1], axis=1) / norm.prod(axis=1)
    return float(np.min(np.hypot(cosine, np.log(norm[:, 0] / norm[:, 1]))))


def _bounds(mask, lines):
    """Long horizontal paint at several stripe endpoints, measured at its inside edge."""
    h, w = mask.shape
    candidates = {}
    for center, slope, support, low, high in _lines(mask, horizontal=True):
        if support < 0.28 * w or high - low < 0.30 * w:
            continue
        for side, edge, sign in [(0.0, lines[:, 3], 1), (field.WIDTH, lines[:, 4], -1)]:
            predicted = center + slope * (lines[:, 0] + lines[:, 1] * (edge - h / 2) - w / 2)
            if np.sum(np.abs(predicted - edge) < 0.035 * h) < 3:
                continue
            # A yard stripe can terminate in a thick border. Locate the
            # inside transition to grass, not the middle of that border.
            u = np.arange(low, high + 1).astype(int)
            v = center + slope * (u - w / 2)
            offsets = sign * np.arange(-int(0.025 * h), int(0.04 * h) + 1)
            ix = np.rint(v + offsets[:, None]).astype(int)
            coverage = ((ix >= 0) & (ix < h) & (mask[ix.clip(0, h - 1), u] > 0)).mean(axis=1)
            if coverage.max() < 0.60:
                continue
            pick = np.flatnonzero(coverage > 0.50)[-1]
            margin = max(2, int(0.004 * h))
            drop = coverage[max(0, pick - margin)] - coverage[min(len(offsets) - 1, pick + margin)]
            if drop < 0.30:
                continue
            strength = (coverage.max() + drop) * (high - low) / w
            if side in candidates and candidates[side][0] >= strength:
                continue
            x = np.linspace(low, high, 12)
            # On a thin line the center is more precise than a single
            # threshold crossing. On a broad painted border use its inside.
            inset = offsets[pick] if abs(offsets[pick]) > max(3, h * 0.005) else 0
            y = center + slope * (x - w / 2) + inset
            candidates[side] = (strength, np.column_stack([x, y]))
    return [(side, xy) for side, (_, xy) in candidates.items()]


def _refine_boundary(H, lines, indices, rows, bounds, x0, spec, w, h):
    """Use an independent sideline to correct extrapolation from the hashes.

    Some fields align the inner tips of the short ticks to the hash row,
    while others center them. A small error in their spacing grows markedly
    when extrapolated to the sideline. Refit all three rows jointly whenever
    a measured boundary shows this drift.
    """
    inv = np.linalg.inv(H)
    edges = [float(np.median(abs(transform(inv, xy)[:, 1] - y))) for y, xy in bounds]
    if not edges or max(edges) < 0.75:
        return H, 0.0
    if max(edges) > 5.0:
        raise FieldNotFound(_FAILURE)
    samples, target = [], []
    for value in spec.hashes:
        cost = [np.median(abs(transform(inv, r[2][:, :2])[:, 1] - value)) for r in rows]
        if min(cost) > 0.5:
            raise FieldNotFound(_FAILURE)
        xy = rows[int(np.argmin(cost))][2][:, :2]
        samples.append(xy)
        target.extend([value] * len(xy))
    for value, xy in bounds:
        samples.append(xy)
        target.extend([value] * len(xy))

    v = (lines[:, 3:4] + (lines[:, 4:5] - lines[:, 3:4]) * np.linspace(0.1, 0.9, 8)).ravel()
    u = np.repeat(lines[:, 0], 8) + np.repeat(lines[:, 1], 8) * (v - h / 2)
    stripes = np.column_stack([u, v])
    geometry = np.vstack(samples)
    normalize = np.array([[1.0 / w, 0, -0.5], [0, 1.0 / h, -0.5], [0, 0, 1.0]])
    p = np.column_stack([stripes, np.ones(len(stripes))]) @ normalize.T
    q = np.column_stack([geometry, np.ones(len(geometry))]) @ normalize.T
    x = 5 * np.repeat(indices, 8)
    y = np.array(target) - spec.mid_y
    best = None
    for shift in (0.0, 1.0 / 3):
        adjusted = y.copy()
        adjusted[: len(samples[0])] -= shift
        adjusted[len(samples[0]) : len(samples[0]) + len(samples[1])] += shift
        # Each stripe point measures only X, each lane point only Y.
        # Reweight in yards so the distant part of the field still counts.
        A = np.vstack(
            [
                np.column_stack([p, 0 * p, -x[:, None] * p[:, :2]]),
                np.column_stack([0 * q, q, -adjusted[:, None] * q[:, :2]]),
            ]
        )
        b = np.r_[x, adjusted]
        weights = np.ones_like(b)
        for _ in range(5):
            params = np.linalg.lstsq(A * weights[:, None], b * weights, rcond=None)[0]
            D = np.r_[params, 1.0].reshape(3, 3)
            depth = np.vstack([p, q]) @ D[2]
            if depth.min() <= 0.01:
                raise FieldNotFound(_FAILURE)
            residual = abs((A @ params - b) / depth)
            weights = 1 / np.sqrt(np.maximum(1, residual / 0.35)) / depth
        D[0] += x0 * D[2]
        D[1] += spec.mid_y * D[2]
        fitted = np.linalg.inv(D @ normalize)
        rms = float(np.sqrt(np.mean(residual**2)))
        if _camera_error(fitted, w, h) < 0.25 and (best is None or rms < best[1]):
            best = fitted / np.max(abs(fitted[2])), rms
    if best is None or best[1] > 0.5:
        raise FieldNotFound(_FAILURE)
    return best


def _model(pencil, x0, w, h, lanes):
    # The stripe family determines the projective denominator for both
    # coordinates. Fit the remaining numerator to the measured cross rows.
    points = np.concatenate([xy for _, xy in lanes])
    q = np.column_stack([points, np.ones(len(points))])
    y = np.concatenate([np.full(len(xy), value) for value, xy in lanes])
    depth = q @ pencil[1]
    if np.min(depth) <= 0.001:
        raise FieldNotFound(_FAILURE)
    row = np.linalg.lstsq(q / depth[:, None], y, rcond=None)[0]
    inv = np.stack([5 * pencil[0] + x0 * pencil[1], row, pencil[1]])
    H = np.linalg.inv(inv)
    reference = np.array(
        [[x0, field.WIDTH / 2], [x0 + 1, field.WIDTH / 2], [x0, field.WIDTH / 2 + 1]]
    )
    px = transform(H, reference)
    if not np.isfinite(px).all() or px[1, 0] <= px[0, 0] or px[2, 1] <= px[0, 1]:
        raise FieldNotFound(_FAILURE)
    residual = np.sqrt(np.mean((transform(inv, points)[:, 1] - y) ** 2))
    return H / np.max(np.abs(H[2])), inv, float(residual), _camera_error(H, w, h)


def _candidates(mask, pencil, x0, rows, bounds, level):
    h, w = mask.shape
    levels = [level] if level else list(_LEVELS)
    for left, right in combinations(rows, 2):
        if right[0] - left[0] < max(12, h * 0.04):
            continue
        marks = np.vstack([left[2], right[2]])
        p = marks[:, :2]
        for name in levels:
            lanes = [(value, r[2][:, :2]) for value, r in zip(_LEVELS[name].hashes, [left, right])]
            try:
                H, inv, rms, camera = _model(pencil, x0, w, h, lanes)
            except (np.linalg.LinAlgError, FieldNotFound):
                continue
            side_error = [float(np.median(abs(transform(inv, xy)[:, 1] - y))) for y, xy in bounds]
            edge = min(side_error, default=0.0)
            pixels = np.column_stack([np.zeros(len(p)), marks[:, 3] * 0.5])
            dy = transform(inv, p + pixels)[:, 1] - transform(inv, p - pixels)[:, 1]
            stroke = np.median(dy)
            if not (0.22 < stroke < 1.6 and camera < 0.28 and rms < 0.6 and edge <= 5.0):
                continue
            err_x = transform(inv, p)[:, 0] - x0 - marks[:, 2]
            rms = float(np.hypot(rms, np.sqrt(np.mean(err_x**2))))
            score = (
                2.5 * camera
                + rms
                + 0.70 * abs(np.log(stroke / 0.70))
                + min(edge / 4, 1.5)
                - min(len(p), 60) * 0.002
            )
            yield score, H, rms, name, "yard_stripes_hashes"
    for (y1, p1), (y2, p2) in combinations(bounds, 2):
        if y1 == y2 or abs(p1[:, 1].mean() - p2[:, 1].mean()) < 0.2 * h:
            continue
        try:
            H, inv, rms, camera = _model(pencil, x0, w, h, [(y1, p1), (y2, p2)])
        except (np.linalg.LinAlgError, FieldNotFound):
            continue
        if camera > 0.22 or rms > 0.7:
            continue
        inferred = [float(np.median(transform(inv, r[2][:, :2])[:, 1])) for r in rows]
        name = min(
            levels, key=lambda k: sum(min(abs(y - v) for v in _LEVELS[k].hashes) for y in inferred)
        )
        yield 0.35 + 2 * camera + rms, H, rms, name, "yard_stripes_sidelines"


def _estimate(image, frame, level):
    import cv2

    height, width = image.shape[:2]
    scale = min(1.0, 1920 / width, 1080 / height)
    if scale < 1:
        image = cv2.resize(
            image, (round(width * scale), round(height * scale)), interpolation=cv2.INTER_AREA
        )
    h, w = image.shape[:2]
    mask = _mask(image)
    pencil, lines, indices, stripe_error = _stripes(_lines(mask), w, h)
    rows = _row_marks(mask, pencil, indices)
    bounds = _bounds(mask, lines)
    # A run of all twenty-one five-yard lines fixes both goals. A shorter
    # repetition contains no absolute yard number, even with perfect paint.
    starts = [int(i) for i in indices if set(range(int(i), int(i) + 21)).issubset(indices)]
    if len(starts) > 1:
        raise FieldNotFound(_FAILURE)
    relative = not starts
    x0 = 60.0 if relative else 10.0 - 5 * starts[0]
    options = sorted(_candidates(mask, pencil, x0, rows, bounds, level), key=lambda r: r[0])
    if not options or options[0][0] > 1.25:
        raise FieldNotFound(_FAILURE)
    score, H, rms, name, method = options[0]
    if method.endswith("sidelines") and len(indices) < 4:
        raise FieldNotFound(_FAILURE)
    # Reject similarly supported alternatives with incompatible cross-field
    # scales. Different rule sets can explain the same two rows in isolation.
    sample = np.array([[w * 0.5, h * 0.4], [w * 0.5, h * 0.6]])
    for alternative, other, *_ in options[1:]:
        if alternative > score + 0.10:
            break
        error = abs(transform(np.linalg.inv(H), sample) - transform(np.linalg.inv(other), sample))
        if error.max() > 1.0:
            raise FieldNotFound(
                "The hash spacing is ambiguous. Choose the field level or mark landmarks."
            )
    if method.endswith("hashes"):
        H, edge_rms = _refine_boundary(H, lines, indices, rows, bounds, x0, _LEVELS[name], w, h)
        rms = max(rms, edge_rms)
    warnings = []
    if relative:
        warnings.append(
            "Relative field coordinates. The center visible stripe is placed at x=60 yards. "
            "The absolute yard line and direction of play are unknown."
        )
    if level is None and method.endswith("sidelines"):
        warnings.append("Field level is uncertain. The map uses the common sideline width.")
    rms = float(np.hypot(stripe_error, rms))
    if not np.isfinite(rms) or rms > 0.75 or not np.isfinite(H).all():
        raise FieldNotFound(_FAILURE)
    if scale < 1:
        sx, sy = width / w, height / h
        H = np.array([[sx, 0, 0.5 * sx - 0.5], [0, sy, 0.5 * sy - 0.5], [0, 0, 1.0]]) @ H
    result = FieldEstimate(
        H.tolist(), int(frame), name, relative, rms, method, warnings, len(indices)
    )
    return score + rms, result


def estimate_field(frames: dict[int, np.ndarray], *, level: str | None = None) -> FieldEstimate:
    """Estimate field yards to source pixels from up to five BGR frames.

    Supply frames keyed by their actual source index. Use the returned frame as
    the anchor for camera propagation. A relative estimate preserves distances
    and has an arbitrary longitudinal translation. The RMS assesses marking
    consistency within this view and cannot measure absolute yardage error.
    """
    if level is not None and level not in _LEVELS:
        raise ValueError("level must be nfl, college, high_school or None")
    choices = []
    for fi in sorted(frames)[:5]:
        image = frames[fi]
        if (
            not isinstance(image, np.ndarray)
            or image.dtype != np.uint8
            or image.ndim != 3
            or image.shape[2] != 3
            or min(image.shape[:2]) < 100
        ):
            continue
        try:
            choices.append(_estimate(image, fi, level))
        except (FieldNotFound, np.linalg.LinAlgError):
            continue
    if not choices:
        raise FieldNotFound(_FAILURE)
    if level is None:
        votes = [candidate.level for _, candidate in choices if candidate.method.endswith("hashes")]
        if votes:
            winner = max(set(votes), key=votes.count)
            if 2 * votes.count(winner) <= len(votes):
                raise FieldNotFound(
                    "Frames disagree about hash spacing. Select a field level or supply landmarks."
                )
            choices = [(score, r) for score, r in choices if r.level == winner]
    return min(choices, key=lambda c: c[0])[1]
