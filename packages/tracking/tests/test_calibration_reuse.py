"""Regression checks for paint calibration with bounded image lookahead."""
from threading import get_ident

import numpy as np
import pytest

from gridiron_tracking.registration import propagate, sideline, vision
from gridiron_tracking.registration.homography import Homography


@pytest.mark.parametrize("serial", [True, False])
def test_lookahead_stays_bounded_and_reads_only_on_decoder_thread(monkeypatch, serial):
    monkeypatch.setenv("HINDSIGHT_SERIAL_TRACKING", "1" if serial else "0")
    owner = get_ident()
    reads = []
    class Decoder:
        def __getitem__(self, k):
            assert get_ident() == owner
            reads.append(k)
            return k

    keys = [1, 5, 8, 30, 33, 97]
    def measure(k, image):
        assert (get_ident() == owner) == serial
        return image * 2

    work = propagate._checked_frames(Decoder(), keys, measure)
    for n, k in enumerate(keys):
        assert next(work) == (k, k, k * 2)
        assert len(reads) <= n + (1 if serial else 2)
    assert list(work) == []
    assert reads == keys


@pytest.mark.parametrize("accept", [True, False])
def test_pan_reuses_only_scores_for_selected_projection(monkeypatch, accept):
    reg = propagate.PropagatedRegistration(Homography(np.eye(3)), image_size=(320, 180))
    frames = dict(enumerate(range(13)))
    for k in frames:
        if k != 6:  # Missing motion at one sampled key.
            reg._H[k] = np.array([[1., 0., -8.*k], [0., 1., 0.], [0., 0., 1.]])
    step = np.eye(3)
    step[0, 2] = 1.

    def correction(k, h, spec):
        # One failed stripe estimate after two good corrections retains
        # the preceding residual, even at the far side of a motion gap.
        return None if k == 8 else step
    bands = []
    def band(k):
        bands.append(k)
        return k
    def check(k, h, spec):
        adjusted = h.H[0, 2] != -8.*k
        return 9. if adjusted == accept else 1.
    def anchor_only(k, h, spec):
        assert k == 0, "other scores should already exist"
        return 9.

    monkeypatch.setattr(propagate, "_stripe_correction", correction)
    monkeypatch.setattr(vision, "_alignment_band", band)
    monkeypatch.setattr(vision, "_score_paint", check)
    monkeypatch.setattr(vision, "paint_alignment", anchor_only)
    monkeypatch.setattr(vision, "snap_to_paint", lambda *a, **kw: pytest.fail("wrong score reused"))
    monkeypatch.setattr(sideline, "sideline_offset", lambda *a: None)
    monkeypatch.setattr(sideline, "refine_width", lambda *a: 0)
    result = reg.resnap(frames, stride=2)
    assert sorted(bands) == [2, 4, 8, 10, 12]
    assert result["frames"] == 0 and reg.at(6) is None
    assert reg.at(12).H[0, 2] == -96. + (4 if accept else 0)
