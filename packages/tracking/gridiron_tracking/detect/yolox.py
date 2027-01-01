"""Local CPU inference for the OpenCV Zoo YOLOX-S 2022nov ONNX export.

Model and input/output layout: https://huggingface.co/opencv/object_detection_yolox
The weights are downloaded separately. The generic COCO classes distinguish
people and sports balls but do not identify a team, jersey or specific sport.
"""

from pathlib import Path

import numpy as np


class OpenCVYoloX:
    size = 640

    def __init__(self, weights: str):
        import cv2

        if not Path(weights).is_file():
            raise FileNotFoundError(f"Missing local YOLOX-S weights: {weights}")
        self.net = cv2.dnn.readNetFromONNX(str(weights))
        # One grid per feature map. The network predicts offsets from grid
        # corners and log sizes, both in units of the corresponding stride.
        grids = []
        for stride in (8, 16, 32):
            n = self.size // stride
            rows, cols = np.indices((n, n))
            grids.append(np.column_stack((cols.ravel(), rows.ravel(), np.full(n*n, stride))))
        self.grid = np.vstack(grids).astype(np.float32)

    def boxes(self, image, category: int, conf: float, iou: float = .55):
        """Return (x1, y1, x2, y2, score) in source pixels, padding removed."""
        import cv2

        if not 0 <= category < 80:
            raise ValueError("YOLOX-S expects a COCO class index in [0, 79]")
        height, width = image.shape[:2]
        ratio = self.size / max(height, width)
        w, h = max(1, int(width * ratio)), max(1, int(height * ratio))
        square = np.full((self.size, self.size, 3), 114, np.uint8)
        square[:h, :w] = cv2.resize(image, (w, h))
        self.net.setInput(cv2.dnn.blobFromImage(square, swapRB=True))
        raw = self.net.forward()
        if raw.shape != (1, len(self.grid), 85):
            raise ValueError(f"Expected raw OpenCV Zoo YOLOX-S output, got {raw.shape}")
        rows = raw[0]
        scores = rows[:, 4] * rows[:, 5 + category]
        take = scores > conf
        if not take.any():
            return []
        rows, scores, grid = rows[take], scores[take], self.grid[take]
        scale = grid[:, 2:] * np.array([width / w, height / h])
        center = (rows[:, :2] + grid[:, :2]) * scale
        extent = np.exp(rows[:, 2:4]) * scale * .5
        lo = np.maximum(center - extent, 0)
        hi = np.minimum(center + extent, [width, height])
        valid = (hi > lo).all(axis=1)
        lo, hi, scores = lo[valid], hi[valid], scores[valid]
        if not len(scores):
            return []
        boxes = np.hstack((lo, hi - lo))
        keep = cv2.dnn.NMSBoxes(boxes.tolist(), scores.tolist(), conf, iou)
        return [(*lo[j].tolist(), *hi[j].tolist(), float(scores[j])) for j in keep]
