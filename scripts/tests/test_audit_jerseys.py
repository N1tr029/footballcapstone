from scripts.audit_jerseys import score, summarize


def test_missing_unreadable_and_ambiguous_numbers_do_not_inflate_score():
    boxes = {"one": [0, 0, 10, 20], "two": [10, 0, 20, 20], "three": [20, 0, 30, 20]}
    track = {"meta": {"identity": {"sourceBoxes": {"4": boxes}},
                      "jerseys": {"accepted": {"one": {"number": 0}, "two": {"number": 22}}}},
             "roster": {p: {"team": "A"} for p in boxes}}
    labels = {"frames": {"4": [dict(x=x, y=8, team="A", number=num)
                                for x,num in [(4,0), (15,23), (21,12), (28,8), (50,None)]],
                         "9": [dict(x=23, y=4, team="A", number=31)]}}
    assert summarize(score([track], labels)) == {
        "correct": 1, "abstained": 1, "wrong": 1, "missing": 2, "unreadable": 1,
        "readable": 5, "recognition": .2,
    }
