"""Finding people in a frame.

A COCO-pretrained detector already knows what a person looks like, and a football
player is a person, so this works on the first video it sees without any training.
It will not be *good* — a general model on a wide sideline shot misses players in the
pile, loses the ones at the far hash when they get small, and cheerfully boxes the
referee, a coach on the sideline and anyone in the front row of the stand.

That is the expected starting point, not a failure, and the pipeline is arranged so
it can be measured rather than argued about: every box is projected into field
coordinates before tracking, so a detection in the stands lands off the field and can
be dropped on geometry instead of on a confidence threshold.

The upgrades, in the order worth doing them:

1. fine-tune on football frames — the single biggest win, and the public helmet and
   player datasets already exist for it
2. a pose model, which gives shoulder keypoints and so a *measured* ``o`` instead of
   one inferred from direction of travel
3. a helmet detector, which survives the pile far better than a body box, at the cost
   of needing the height correction in ``registration/camera.py`` to be right
"""

from __future__ import annotations

from typing import Any
from functools import lru_cache
import os
from pathlib import Path
import threading

import numpy as np

from . import Detection

PERSON_CLASS = 0


_load_lock = threading.Lock()


def cuda_half(weights, device):
    if (os.environ.get("HINDSIGHT_CUDA") != "1" or os.environ.get("HINDSIGHT_DESKTOP") != "1"
            or device not in (None, "cuda", "cuda:0") or Path(weights).name != "yolo11s.pt"):
        return False
    import torch
    return torch.cuda.is_available()


def _fp16_options():
    from ultralytics.cfg import DEFAULT_CFG_DICT
    return {"quantize": 16} if "quantize" in DEFAULT_CFG_DICT else {"half": True}


def _cuda_predictor(predictor, blank):
    """Reuse a batch's CUDA launch sequence; never reuse detections or video."""
    import torch
    # Ultralytics serializes preprocess/inference/postprocess on this predictor.
    # Capture only the default fixed-shape detection path. A different shape,
    # augmented call or custom model follows the original predictor.
    with torch.inference_mode():
        base = predictor.inference
        stream = torch.cuda.Stream()
        stream.wait_stream(torch.cuda.current_stream())
        with torch.cuda.stream(stream):
            static = predictor.preprocess([blank]*4)
            for _ in range(3):
                base(static)
        torch.cuda.current_stream().wait_stream(stream)
        graph = torch.cuda.CUDAGraph()
        with torch.cuda.graph(graph, stream=stream):
            output = base(static)
        fence = torch.cuda.Event()
        stream.record_event(fence)
        def infer(x, *args, **kwargs):
            opts = predictor.args
            if (x.size() != static.size() or x.device != static.device or x.dtype != static.dtype
                    or args or kwargs or opts.augment or opts.visualize or opts.embed or opts.mode != "predict"):
                return base(x, *args, **kwargs)
            torch.cuda.current_stream().wait_event(fence)
            static.copy_(x)
            graph.replay()
            # The caller can mutate predictions during NMS. Each dispatch
            # overwrites the complete prediction tensor before the next read.
            fence.record()
            return output

        predictor.inference = infer
        print("CUDA detector graph ready", tuple(static.shape), flush=True)


@lru_cache(maxsize=1)
def _service_model(path, modified, warm_device):
    from ultralytics import YOLO
    model = YOLO(path)
    if warm_device:
        import torch
        # Blank warmup frames contain no candidates. Without this import,
        # the first crowded frame loads torchvision's NMS kernels on demand
        # and blocks both camera workers waiting for its player masks.
        import torchvision  # noqa: F401

        # Initialize the cached predictor once under the load lock. No film
        # or user data is opened while Unity displays the library.
        blank = np.zeros((720, 1280, 3), dtype=np.uint8)
        model.predict([blank] * 4, imgsz=1280, conf=.05, classes=[PERSON_CLASS],
                      device=warm_device, verbose=False, **_fp16_options())
        if warm_device == "cuda":
            if os.name == "nt" and os.getenv("HINDSIGHT_CUDA_GRAPH","1") == "1":
                try:
                    _cuda_predictor(model.predictor, blank)
                except (RuntimeError, AttributeError, TypeError, ValueError) as exc:
                    print(f"Using standard CUDA execution: {exc}", flush=True)
            torch.cuda.synchronize()
            name = torch.cuda.get_device_name()
        else:
            torch.mps.synchronize()
            name = "Apple Metal"
        print(f"Detector ready: {name} {model.predictor.device} "
              f"{next(model.predictor.model.model.parameters()).dtype} {Path(path).name}", flush=True)
    return model


def service_model(path, device=None):
    # The preload thread shares the inference worker's lock. Never reuse
    # an initialized GPU predictor for a CPU or full precision request.
    path = Path(path).resolve()
    with _load_lock:
        warm = "cuda" if cuda_half(path, device) else None
        if (not warm and device in (None, "mps") and path.name == "yolo11s.pt"
                and os.getenv("HINDSIGHT_PREWARM_MPS") == "1" and os.getenv("HINDSIGHT_DESKTOP") == "1"):
            import torch
            if torch.backends.mps.is_available():
                warm = "mps"
        return _service_model(str(path), path.stat().st_mtime_ns, warm)


class YoloDetector:
    """Ultralytics YOLO, restricted to people.

    ``on_field`` is the useful filter and it is not a confidence threshold: a box is
    kept if its ground point projects to somewhere on the football field. A steward
    on the touchline and a spectator in row three are both confidently people, and
    both land outside the sidelines once the homography is applied.
    """

    def __init__(
        self,
        weights: str = "yolo11n.pt",
        conf: float = 0.25,
        imgsz: int = 1280,
        device: str | None = None,
        registration: Any = None,
        field_margin: float = 4.0,
        max_players: int | None = None,
        tiles: int = 1,
        tile_overlap: float = 0.2,
        merge_iou: float = 0.55,
    ) -> None:
        try:
            from ultralytics import YOLO
        except ImportError as e:  # pragma: no cover - depends on the install
            raise ImportError(
                "detection needs ultralytics: pip install 'gridiron-tracking[detect]'"
            ) from e
        if os.environ.get("HINDSIGHT_DESKTOP") == "1" and Path(weights).is_file():
            self.model = service_model(weights, device)
        else:
            self.model = YOLO(weights)
        self.conf = conf
        self.imgsz = imgsz
        if device is None:
            import torch
            device="cuda" if torch.cuda.is_available() else "mps" if torch.backends.mps.is_available() else "cpu"
        self.device = device
        self.half = cuda_half(weights, device) or (
            device == "mps" and Path(weights).name == "yolo11s.pt"
            and os.environ.get("HINDSIGHT_DESKTOP") == "1")
        self.registration = registration
        self.field_margin = field_margin
        self.max_players = max_players
        self.tiles = max(1, int(tiles))
        self.tile_overlap = tile_overlap
        self.merge_iou = merge_iou

    def detect(self, frame_index: int, image: Any = None) -> list[Detection]:
        if image is None:
            raise ValueError(
                f"YoloDetector needs pixels for frame {frame_index}; it was handed None. "
                "Pass images= to the pipeline."
            )
        kw: dict[str, Any] = dict(
            conf=self.conf, imgsz=self.imgsz, classes=[PERSON_CLASS], verbose=False
        )
        if self.device:
            kw["device"] = self.device
        kw.update(self._precision())
        out = self._predict(image, frame_index, kw)
        if self.tiles > 1:
            out = merge_boxes(out + self._tiled(image, frame_index, kw), iou=self.merge_iou)

        if self.registration is not None:
            out = self._keep_on_field(out, frame_index)
        if self.max_players is not None and len(out) > self.max_players:
            out.sort(key=lambda d: -d.score)
            out = out[: self.max_players]
        return out

    def detect_batch(self, samples):
        """Preserve the exact sample order, including frames with no people."""
        if not samples:
            return []
        if self.tiles != 1 or self.registration is not None or self.max_players is not None:
            return [self.detect(index, image) for index, image in samples]
        results = self.model.predict([image for _, image in samples],
                                     conf=self.conf, imgsz=self.imgsz, classes=[PERSON_CLASS],
                                     device=self.device, verbose=False, **self._precision())
        if len(results) != len(samples):
            raise RuntimeError("Incomplete detector batch")
        return [self._boxes(result, index) for (index, _), result in zip(samples, results)]

    def _precision(self):
        return _fp16_options() if getattr(self, "half", False) else {}

    # ------------------------------------------------------------------ tiling

    def _predict(self, image, frame_index: int, kw, dx: float = 0.0, dy: float = 0.0):
        return self._boxes(self.model.predict(image, **kw)[0], frame_index, dx, dy)

    @staticmethod
    def _boxes(res, frame_index, dx=0., dy=0.):
        out: list[Detection] = []
        if res.boxes is None or len(res.boxes) == 0:
            return out
        for (x1, y1, x2, y2), c in zip(res.boxes.xyxy.cpu().numpy(), res.boxes.conf.cpu().numpy()):
            out.append(Detection(
                frame=frame_index, x1=float(x1) + dx, y1=float(y1) + dy,
                x2=float(x2) + dx, y2=float(y2) + dy, score=float(c), kind="body",
            ))
        return out

    def _tiled(self, image, frame_index: int, kw) -> list[Detection]:
        """The same model again, over overlapping crops.

        A broadcast wide shot gives a far-hash player about twenty pixels of height, and
        after the letterboxing that ``imgsz`` does he is a handful. He is not a hard
        detection — he is a small one, and running the identical model on a crop where
        he is four times bigger finds him without any retraining. The cost is N² forward
        passes per frame and duplicate boxes wherever crops overlap, which is what
        :func:`merge_boxes` is for.

        The crops overlap on purpose: a player split across a tile boundary is detected
        as two halves or not at all, and an overlap wider than a player means every
        player is whole in at least one tile.
        """
        h, w = image.shape[:2]
        n = self.tiles
        tw, th = w / n, h / n
        ox, oy = tw * self.tile_overlap, th * self.tile_overlap
        out: list[Detection] = []
        for r in range(n):
            for c in range(n):
                x0 = int(max(0, c * tw - ox))
                y0 = int(max(0, r * th - oy))
                x1 = int(min(w, (c + 1) * tw + ox))
                y1 = int(min(h, (r + 1) * th + oy))
                if x1 - x0 < 32 or y1 - y0 < 32:
                    continue
                out.extend(self._predict(image[y0:y1, x0:x1], frame_index, kw, dx=x0, dy=y0))
        return out

    def _keep_on_field(self, dets: list[Detection], frame_index: int) -> list[Detection]:
        from ..field import NFL

        pts = np.array([d.anchor()[0] for d in dets], dtype=float)
        got = np.atleast_2d(self.registration.to_field(frame_index, pts, height_yards=0.0))
        spec = getattr(self.registration, "spec", NFL)
        m = self.field_margin
        keep = []
        for d, (x, y) in zip(dets, got):
            if not (np.isfinite(x) and np.isfinite(y)):
                continue
            if -m <= x <= spec.length + m and -m <= y <= spec.width + m:
                keep.append(d)
        return keep


def merge_boxes(dets: list[Detection], iou: float = 0.55) -> list[Detection]:
    """One box per person, when several passes found the same one.

    Plain non-maximum suppression, with one choice worth naming: boxes are kept in
    score order and a lower-scoring box survives only if it overlaps nothing already
    kept. Two players genuinely standing on each other in a pile overlap far less than
    two detections of one player, so the threshold separates duplicates from a crowd
    rather than thinning the crowd.
    """
    if len(dets) < 2:
        return list(dets)
    order = sorted(dets, key=lambda d: -d.score)
    kept: list[Detection] = []
    for d in order:
        if all(_iou(d, k) < iou for k in kept):
            kept.append(d)
    return kept


def _iou(a: Detection, b: Detection) -> float:
    x1, y1 = max(a.x1, b.x1), max(a.y1, b.y1)
    x2, y2 = min(a.x2, b.x2), min(a.y2, b.y2)
    inter = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    if inter <= 0:
        return 0.0
    union = a.width * a.height + b.width * b.height - inter
    return inter / union if union > 0 else 0.0
