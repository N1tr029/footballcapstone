"""Automatic paint OCR must read the two digits without the stripe between them."""

import numpy as np
import pytest

from gridiron_tracking import jerseys
from gridiron_tracking.registration import lines, paint_auto


@pytest.mark.parametrize("pitch,slope", [(100, 0), (200, .37), (400, -.72)])
def test_strip_follows_the_angled_yard_line_without_moving_the_image(pitch, slope):
    image = np.zeros((60, 2 * pitch, 3), np.uint8)
    line = lines.FieldLine(0, pitch, pitch + 60 * slope, 0, 60, 1)
    for y in range(60):
        x = round(line.x_at(y))
        image[y, x - 2:x + 3, 1] = 255  # Stripe
        image[y, x - pitch // 4:x - pitch // 8, 0] = 255
        image[y, x + pitch // 8:x + pitch // 4, 2] = 255
    original = image.copy()
    digits = paint_auto._paired_digits(image, line, 4, 55, pitch)
    assert np.array_equal(original, image)
    assert digits.shape[0] == 51
    assert not digits[:, :, 1].any()
    assert np.all(digits == digits[:1])
    assert np.count_nonzero(digits[:, :, 0]) == np.count_nonzero(image[4:55, :, 0])
    assert np.count_nonzero(digits[:, :, 2]) == np.count_nonzero(image[4:55, :, 2])


@pytest.mark.parametrize("x", [12, 190])
def test_partial_digit_pair_cannot_wrap_around_image_edge(x):
    line = lines.FieldLine(0, x, x, 0, 50, 1)
    assert paint_auto._paired_digits(np.zeros((50, 200, 3)), line, 5, 45, 100) is None


@pytest.fixture
def paired_numeral(monkeypatch):
    pytest.importorskip("cv2")
    image = np.zeros((540, 960, 3), np.uint8)
    yard_lines = [lines.FieldLine(i, x, x, 0, 540, 1) for i, x in enumerate((280, 480, 680))]
    monkeypatch.setattr(lines, "find_yard_lines", lambda *a, **k: yard_lines)
    image[:, 479:482] = 255
    image[120:140, 420:458] = 255
    image[120:140, 502:540] = 255
    return image


def test_number_reader_preserves_original_coordinates_and_respects_player_masks(monkeypatch, paired_numeral):
    image = paired_numeral
    attempts = []

    def read(crop, native):
        # Reproduce the OCR error when the central stripe resembles a 1.
        attempts.append(crop)
        number = 10 if crop[:, crop.shape[1] // 2].mean() > 128 else 50
        return [{"number": number, "confidence": 1.}]

    monkeypatch.setattr(jerseys, "read_crop", read)
    labels, rows, _ = paint_auto.number_candidates(image)
    assert rows == [[480., 130.]]
    assert labels == [{"number": 50, "confidence": 1., "pixel": rows[0], "gridIndex": 1}]
    assert len(attempts) == 2
    # Mask one entire digit. The stripe alone must not count as its replacement.
    labels, rows, _ = paint_auto.number_candidates(image, [(410, 100, 465, 150)])
    assert not labels and not rows
    assert len(attempts) == 2


def test_conflicting_crops_stop_at_the_existing_ocr_budget(monkeypatch, paired_numeral):
    attempts = []

    def read(crop, native):
        attempts.append(crop.shape)
        return [{"number": 50 if len(attempts) % 2 else 10, "confidence": .99}]

    monkeypatch.setattr(jerseys, "read_crop", read)
    labels, rows, _ = paint_auto.number_candidates(paired_numeral)
    assert not labels
    assert rows == [[480., 130.]]
    assert len(attempts) == 8


def test_background_search_skips_ocr_when_a_single_glyph_cannot_anchor(monkeypatch, paired_numeral):
    monkeypatch.setattr(jerseys, "read_crop", lambda *a, **kw: pytest.fail("redundant OCR"))
    labels, rows, _ = paint_auto.number_candidates(paired_numeral, require_reference=True)
    assert not labels and not rows


def test_background_search_spreads_attempts_across_a_shot(monkeypatch, tmp_path):
    monkeypatch.setattr(jerseys, "native_binary", lambda _: None)
    calls = []

    def read(frame, masks, native, **kwargs):
        calls.append(frame)
        return [], [], []

    monkeypatch.setattr(paint_auto, "number_candidates", read)
    frames = {n: n for n in range(600)}
    assert paint_auto.calibrate(frames, {}, fps=30, cache_dir=tmp_path, quick=True) is None
    assert 2 <= len(calls) <= 6 and max(calls) >= 60
    calls.clear()
    assert paint_auto.calibrate(frames, {}, fps=30, cache_dir=tmp_path) is None
    assert len(set(calls)) == 45


@pytest.mark.parametrize("radius", [0, 1, 6, 12])
def test_paint_samples_share_the_same_dilated_mask(radius):
    cv2 = pytest.importorskip("cv2")
    from gridiron_tracking.registration.vision import _paint_band
    rng = np.random.default_rng(209)
    mask = (rng.random((104, 128)) > .997).astype(np.uint8) * 255
    before = cv2.dilate(mask, np.ones((3, 3), np.uint8))
    expected = cv2.dilate(before, np.ones((2*radius+1, 2*radius+1), np.uint8))
    assert np.array_equal(_paint_band(mask, radius), expected)
