"""Reading frames, and the one step a human has to do.

Two jobs. Decoding is the boring one. The interesting one is
:func:`calibration_sheet`: a frame written out with a labelled pixel grid over it,
so whoever is registering the video can read the coordinates of a yard-line
intersection straight off the image and type them in. That is the whole of the
operator-assisted registration workflow — no GUI, no click handler, one PNG and six
numbers — and it is what makes this runnable on any field on the first try.

OpenCV is imported lazily. Everything else in this package works without it, and a
teammate who only wants the contract or the benchmark should not need a CV stack.
"""

from __future__ import annotations

from dataclasses import dataclass
from collections import OrderedDict
from collections.abc import Mapping
from pathlib import Path
from typing import Iterator

import numpy as np


def _cv2():
    try:
        import cv2
    except ImportError as e:  # pragma: no cover - depends on the install
        raise ImportError(
            "reading video needs opencv: pip install 'gridiron-tracking[video]' "
            "(or pip install opencv-python)"
        ) from e
    return cv2


@dataclass
class VideoInfo:
    path: str
    fps: float
    width: int
    height: int
    n_frames: int

    @property
    def size(self) -> tuple[int, int]:
        return (self.width, self.height)

    @property
    def duration(self) -> float:
        return self.n_frames / self.fps if self.fps else 0.0

    def describe(self) -> str:
        return (
            f"{Path(self.path).name}: {self.width}x{self.height}, "
            f"{self.fps:.2f} fps, {self.n_frames} frames ({self.duration:.1f}s)"
        )


class VideoSource:
    """A video file, opened once and read by frame index."""

    def __init__(self, path: str | Path) -> None:
        cv2 = _cv2()
        self.path = str(path)
        if not Path(self.path).exists():
            raise FileNotFoundError(self.path)
        self._cap = cv2.VideoCapture(self.path)
        if not self._cap.isOpened():
            raise RuntimeError(f"could not open {self.path} — unsupported codec?")

        fps = float(self._cap.get(cv2.CAP_PROP_FPS)) or 0.0
        n = int(self._cap.get(cv2.CAP_PROP_FRAME_COUNT))
        self.info = VideoInfo(
            path=self.path,
            # A container with a broken fps field is common; 30 is the safest guess
            # and the caller is told so it can be overridden.
            fps=fps if 1.0 < fps < 1000.0 else 30.0,
            width=int(self._cap.get(cv2.CAP_PROP_FRAME_WIDTH)),
            height=int(self._cap.get(cv2.CAP_PROP_FRAME_HEIGHT)),
            n_frames=n if n > 0 else 0,
        )
        self._pos = -1

    # ------------------------------------------------------------------ reading

    def frame(self, index: int) -> np.ndarray | None:
        """One frame as BGR. Sequential reads avoid a seek, which matters: seeking
        per frame on a long-GOP file is slower than decoding the whole thing."""
        if not self.advance(index):
            return None
        ok, img = self._cap.retrieve()
        if not ok:
            self._pos = -1
        return img if ok else None

    def advance(self, index: int) -> bool:
        """Decode through this source index, deferring BGR conversion until needed."""
        cv2 = _cv2()
        # Sparse player samples and paint checks often skip just a few frames.
        # Seek would decode the entire preceding GOP for every sample.
        if self._pos >= 0 and 1 < index-self._pos <= 24:
            while self._pos+1 < index:
                if not self._cap.grab():
                    self._pos = -1
                    return False
                self._pos += 1
        elif index != self._pos + 1:
            self._cap.set(cv2.CAP_PROP_POS_FRAMES, index)
        ok = self._cap.grab()
        self._pos = index if ok else -1
        return ok

    def frames(self, start: int = 0, stop: int | None = None, step: int = 1) -> Iterator[tuple[int, np.ndarray]]:
        i = start
        stop = stop if stop is not None else (self.info.n_frames or 10 ** 9)
        while i < stop:
            img = self.frame(i)
            if img is None:
                return
            yield i, img
            if step > 1:
                for _ in range(step - 1):
                    if not self.advance(self._pos + 1):
                        return
            i += step

    def close(self) -> None:
        self._cap.release()

    def __enter__(self) -> "VideoSource":
        return self

    def __exit__(self, *exc) -> None:
        self.close()


class VideoFrames(Mapping):
    """Exact source pixels with a bounded decoded-frame LRU, rather than a clip in RAM."""
    def __init__(self, source: VideoSource, start: int, stop: int, step=1, max_bytes=256*1024*1024):
        if max_bytes <= 0:
            raise ValueError("decoded frame cache must have a positive memory budget")
        self.source = source
        self.indices = range(start, stop, step)
        self.max_bytes = max_bytes
        self.cached_bytes = 0
        self.cache = OrderedDict()
        self.closed = False

    def __len__(self):
        return len(self.indices)

    def __iter__(self):
        return iter(self.indices)

    def __contains__(self, index):
        if self.closed:
            raise RuntimeError("video frame store is closed")
        return index in self.indices

    def discover_available(self, *, keep=None):
        """Discover the decoded prefix without retaining the whole clip in RAM.

        Container frame counts can overstate a truncated upload's readable tail.
        Freeze the actual index range before downstream mapping consumers use it.
        """
        advance = getattr(self.source, "advance", None)
        for index in self.indices:
            if keep is not None and index not in keep and advance is not None:
                if advance(index):
                    continue
                self.indices = range(self.indices.start, index, self.indices.step)
                break
            image = self.source.frame(index)
            if image is None:
                self.indices = range(self.indices.start, index, self.indices.step)
                break
            if keep is None or index in keep:
                self._remember(index, image)
        return self

    def __getitem__(self, index):
        if self.closed:
            raise RuntimeError("video frame store is closed")
        if index not in self.indices:
            raise KeyError(index)
        if index in self.cache:
            self.cache.move_to_end(index)
            return self.cache[index]
        image = self.source.frame(index)
        if image is None:
            raise ValueError(f"source video cannot decode frame {index}")
        self._remember(index, image)
        return image

    def _remember(self, index, image):
        if index in self.cache:
            self.cached_bytes -= self.cache.pop(index).nbytes
        while self.cache and self.cached_bytes + image.nbytes > self.max_bytes:
            _, old = self.cache.popitem(last=False)
            self.cached_bytes -= old.nbytes
        if image.nbytes <= self.max_bytes:
            self.cache[index] = image
            self.cached_bytes += image.nbytes

    def close(self):
        self.closed = True
        self.cache.clear()
        self.cached_bytes = 0
        self.source.close()


# ------------------------------------------------------------------ calibration


def calibration_sheet(
    source: VideoSource | str | Path,
    out_path: str | Path,
    frame_index: int = 0,
    grid: int = 100,
) -> Path:
    """Write a frame with a labelled pixel grid over it.

    This is the registration UI. Open the PNG, find a point on the field you can
    name — the 50 where it meets the near sideline, the corner of the end zone, a
    yard line crossing a hash — read its pixel coordinates off the grid, and pass it
    as ``landmark=x,y``. Six of those, spread wide, and the video is registered.

    Spread matters more than precision: four points clicked close together fit
    perfectly and then put a receiver in the car park, because the fit has no
    evidence about the direction nobody marked. Take points from both sidelines and
    from opposite ends of the visible field.
    """
    cv2 = _cv2()
    src = source if isinstance(source, VideoSource) else VideoSource(source)
    img = src.frame(frame_index)
    if img is None:
        raise ValueError(f"no frame {frame_index} in {src.info.path}")

    canvas = img.copy()
    h, w = canvas.shape[:2]

    for x in range(0, w, grid):
        heavy = x % (grid * 5) == 0
        cv2.line(canvas, (x, 0), (x, h), (0, 255, 255) if heavy else (0, 160, 160), 2 if heavy else 1)
        if heavy:
            cv2.putText(canvas, str(x), (x + 4, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 0), 4)
            cv2.putText(canvas, str(x), (x + 4, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 255), 1)
    for y in range(0, h, grid):
        heavy = y % (grid * 5) == 0
        cv2.line(canvas, (0, y), (w, y), (0, 255, 255) if heavy else (0, 160, 160), 2 if heavy else 1)
        if heavy:
            cv2.putText(canvas, str(y), (6, y - 6), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 0), 4)
            cv2.putText(canvas, str(y), (6, y - 6), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 255), 1)

    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out_path), canvas)
    if not isinstance(source, VideoSource):
        src.close()
    return out_path


def motion_energy(source: VideoSource, start: int = 0, stop: int | None = None, step: int = 1) -> np.ndarray:
    """Mean absolute frame difference, per frame.

    The snap is the sharpest rise in this signal: twenty-two men who were nearly
    still all start moving inside a tenth of a second, and nothing else in a play
    looks like that. Used by :func:`find_snap` when nobody says where the snap is.
    """
    cv2 = _cv2()
    prev = None
    out: list[float] = []
    for _, img in source.frames(start, stop, step):
        small = cv2.resize(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), (160, 90))
        if prev is not None:
            out.append(float(np.mean(cv2.absdiff(small, prev))))
        else:
            out.append(0.0)
        prev = small
    return np.asarray(out)


def find_snap(energy: np.ndarray, smooth: int = 5) -> int:
    """Index of the largest sustained jump in motion.

    A heuristic, and it fails on film that starts mid-play or holds a long pre-snap
    shot with the camera drifting. It reports an index, not a certainty — pass
    ``--snap-frame`` whenever you know it, because everything in the contract is
    timed from the snap and an offset clock makes every event wrong together.
    """
    if len(energy) < smooth * 2 + 2:
        return 0
    k = np.ones(smooth) / smooth
    sm = np.convolve(energy, k, mode="same")
    rise = np.diff(sm)
    return int(np.argmax(rise)) + 1
