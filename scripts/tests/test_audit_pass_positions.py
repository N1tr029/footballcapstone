import pytest

from scripts.audit_pass_positions import audit


def test_roles_are_automatic_and_missing_observations_stay_in_denominator():
    raw = dict(meta=dict(clip=dict(snap_source_frame=10), rate=10, fps_in=30,
                         identity=dict(operatorAnchors=[]),
                         automatic_pass=dict(passerId="b", receiverId="a")),
               frames=[dict(t=.1, players=dict(b=dict(x=2, y=1), a=dict(x=3, y=1, observed=False)))])
    review = {"pass": {"passerId": "a", "receiverId": "b"},
              "identityAnchors": [{"playerId": "a", "frame": 113, "field": [3, 1]},
                                  {"playerId": "b", "frame": 113, "field": [3, 1]},
                                  {"playerId": "a", "frame": 160, "field": [2, 1]}]}
    score = audit(raw, review, 100)
    assert score["summary"] == dict(reviewed=3, available=1, withinOneYard=1,
                                    medianYards=1., worstYards=1.)
    assert score["points"][0]["track"] == "b"
    del raw["meta"]["automatic_pass"]
    assert audit(raw, review, 100)["summary"]["available"] == 0
    raw["meta"]["identity"]["operatorAnchors"].append(113)
    with pytest.raises(ValueError, match="assisted"):
        audit(raw, review, 100)
