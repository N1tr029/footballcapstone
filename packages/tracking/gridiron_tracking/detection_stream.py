"""Feed camera registration the same detector masks while inference is running."""
from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from queue import SimpleQueue
from threading import Event


class MotionMasks:
    """Independent cursor for camera motion. Never call job callbacks here."""

    def __init__(self, nearest):
        self.nearest = nearest
        self.rows = {}
        self.producer_done = Event()
        self.queue = SimpleQueue()
        self.complete = False

    def get(self, frame, default=None):
        if frame not in self.nearest:
            return default
        index = self.nearest[frame]
        while not self.complete and index not in self.rows:
            packet = self.queue.get()
            if packet is None:
                self.complete = True
                break
            key, row = packet
            self.rows[key] = [(d.x1, d.y1, d.x2, d.y2) for d in row]
        if index not in self.rows:
            raise RuntimeError(f"detector omitted sample {index}")
        return self.rows[index]


class DetectionStream:
    """One producer feeds the paint and motion solvers in source order. Only small boxes cross threads.

    The consumer owns the analysis job, including its thread-local progress and
    cancellation handler. The producer owns a separate decoder and model. A
    frame with no people is a completed sample, distinct from a pending sample.
    """

    def __init__(self, producer, nearest, log):
        self.producer = producer
        self.nearest = nearest
        self.log = log
        self.messages = SimpleQueue()
        self.motion = MotionMasks(nearest)
        self.stopped = Event()
        self.masks = {}
        self.complete = False
        self.elapsed = 0.

    def __enter__(self):
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="hindsight-detector")
        self.task = self.pool.submit(self._run)
        return self

    def __exit__(self, *exc):
        self.stopped.set()
        self.pool.shutdown(wait=True)

    def _run(self):
        started = time.perf_counter()
        def publish(frame, detections):
            if self.stopped.is_set():
                raise InterruptedError("camera analysis stopped")
            self.messages.put((frame, detections))
            self.motion.queue.put((frame, detections))
        try:
            return self.producer(publish, lambda message: self.messages.put((None, message)))
        finally:
            self.elapsed = time.perf_counter()-started
            self.messages.put(None)
            self.motion.queue.put(None)
            self.motion.producer_done.set()

    def _receive(self):
        message = self.messages.get()
        if message is None:
            self.complete = True
            self.task.result()  # Propagate decoder or inference failure to the job.
            return
        index, value = message
        if index is None:
            self.log(value)
        else:
            self.masks[index] = [(d.x1, d.y1, d.x2, d.y2) for d in value]

    def get(self, frame, default=None):
        """A camera mask can use the nearest detection, including a later one."""
        if frame not in self.nearest:
            return default
        index = self.nearest[frame]
        while index not in self.masks and not self.complete:
            self._receive()
        if index not in self.masks:
            raise RuntimeError(f"detector omitted sample {index}")
        return self.masks[index]

    def finish(self):
        while not self.complete:
            self._receive()
        return self.task.result()
