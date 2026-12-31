"""Video decisions require observed players and a live possession."""
import pytest

from gridiron_counterfactual.spatial_review import _context


def dropback():
    roster = [dict(nflId=i, side="offense" if i < 6 else "defense",
                   position="QB" if i == 0 else "WR" if i < 6 else "CB")
              for i in range(12)]
    frames = [dict(frameId=k + 1, event="ball_snap" if k == 0 else None,
                   players=[dict(nflId=i, x=32 if i == 0 else 40 if i < 6 else 48, y=20+i)
                            for i in range(12)],
                   ball=dict(x=32, y=20, dataOrigin="detected"))
              for k in range(32)]
    return dict(spatialVideo=True, players=roster, frames=frames,
                lineOfScrimmage=40, frameRate=10)


def test_decision_uses_first_complete_observed_window():
    play = dropback()
    assert _context(play)[2] == 18 and not _context(play)[8]
    play["frames"][18]["players"][-1]["estimated"] = True
    play["frames"][14]["players"][0]["observed"] = False
    assert _context(play)[2] == 20
    play["frames"][20]["event"] = "pass_forward"
    with pytest.raises(ValueError):
        _context(play)


def test_estimated_ball_cannot_confirm_carrier_or_bridge_a_fumble():
    play = dropback()
    for frame in play["frames"]:
        frame["ball"] = dict(x=40, y=21, dataOrigin="carrier")
    review = _context(play)
    assert review[3] == 0 and review[8]
    play["frames"][15]["event"] = "fumble"
    with pytest.raises(ValueError):
        _context(play)
    play["frames"][21]["event"] = "fumble_offense_recovered"
    assert _context(play)[2] >= 21
