"""Bounded Windows desktop CPU pool. Share one short upload, never a CUDA model."""
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from multiprocessing.shared_memory import SharedMemory

import numpy as np


_pool = None


def _ready():
    import cv2
    from . import auto_identity, ball_motion, jerseys, shots
    from .registration import homography
    from .detect import color
    cv2.setNumThreads(1)
    cv2.cvtColor(np.zeros((4,4,3), np.uint8), cv2.COLOR_BGR2LAB)


def start():
    global _pool
    if _pool is None:
        import os
        workers = min(4, max(2, (os.cpu_count() or 4)//3))
        pool = ProcessPoolExecutor(workers, mp_context=get_context("spawn"), initializer=_ready)
        try:
            for future in [pool.submit(int, i) for i in range(workers)]:
                future.result()
        except Exception:
            pool.shutdown(cancel_futures=True)
            raise
        _pool = pool


def allocate(count, height, width):
    if _pool is None:
        return None
    try:
        return SharedMemory(create=True, size=count*height*width*3)
    except (OSError, MemoryError):
        return None


def _compute(job, name, shape, keys, args):
    block = SharedMemory(name=name)
    try:
        view = np.ndarray(shape, np.uint8, buffer=block.buf)
        view.flags.writeable = False
        pixels = {i:view[i] for i in keys}
        if job == "thumbnails":
            import cv2
            from .shots import _thumbnail, _features
            images = ((i,_thumbnail(pixels[i],cv2)) for i in keys)
            return [row for row in _features(images,cv2) if row[0] >= args[0]]
        if job == "features":
            from .auto_identity import prepare_association
            boxes, fps, sample, panels = args
            return prepare_association(pixels, boxes, fps, sample=sample, panels=panels)
        if job == "numbers":
            from .auto_identity import _number_reads
            messages = []
            result = _number_reads(*args, pixels, messages.append)
            return result, messages
        if job == "flight":
            from .ball_motion import measure
            masks, transforms, start = args
            class Camera:
                def at(self, index):
                    return transforms[index]
            return measure(pixels, masks, Camera(), start=start)
        raise ValueError(job)
    finally:
        block.close()


def submit(source, job, keys, *args):
    # All requested frames have already been published by the sole decoder.
    return _pool.submit(_compute, job, source.block.name, source.buffer.shape, keys, args)


def flight(source, indices, masks, camera, fps):
    """Supply each chunk's predecessor for motion. Link the whole play once."""
    from .ball_motion import finalize
    from concurrent.futures.process import BrokenProcessPool
    n = len(indices)
    chunk = max(48, (n+2)//3)
    jobs = []
    audit = {}
    try:
        for i in range(0, n, chunk):
            keys = indices[max(0,i-1):i+chunk]
            jobs.append(submit(source, "flight", keys, {k: masks.get(k, []) for k in keys},
                               {k: camera.at(k) for k in keys}, indices[i]))
        parts = [job.result() for job in jobs]
        return finalize(parts, fps, audit=audit, context=(source, masks, camera)), audit
    except (BrokenProcessPool, OSError):
        from .ball_motion import detect
        return detect({k:source[k] for k in indices}, masks, camera, fps, audit=audit), audit
