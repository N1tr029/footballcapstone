"""Image-only follow never supplies field coordinates or fills missing boxes."""
import numpy as np

from gridiron_tracking.detect import Detection
from gridiron_tracking.film_tracks import film_tracks


def test_links_only_observed_people_and_stops_at_loss():
    frames = {i: np.full((100, 200, 3), 100, np.uint8) for i in range(100, 131)}
    boxes = {i: [Detection(i, 40, 10, 80, 94, score=.93),
                 Detection(i, 50, 10, 94, 94, score=.2)] for i in range(100, 131, 3)}
    boxes[115] = []
    result = film_tracks(frames, boxes, 30)
    assert result['mode'] == 'image'
    assert (result['startFrame'], result['stopFrame']) == (100, 131)
    assert len(result['tracks']) == 2
    assert [x['frame'] for x in result['tracks'][0]['samples']] == [100, 103, 106, 109, 112]
    assert result['tracks'][1]['samples'][0] == dict(frame=118, box=[.2, .1, .4, .94], score=.93)


def test_does_not_guess_which_person_exits_an_overlap():
    frames = {i: np.full((100, 200, 3), 100, np.uint8) for i in range(0, 24, 3)}
    boxes = {i: [Detection(i, 70, 10, 130, 94)] if i < 12 else
                [Detection(i, 50, 10, 110, 94), Detection(i, 90, 10, 150, 94)] for i in frames}
    tracks = film_tracks(frames, boxes, 30)['tracks']
    assert len(tracks) == 3
    assert all(len(t['samples']) == 4 for t in tracks)
