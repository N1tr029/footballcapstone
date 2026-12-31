"""Review missing exports on demand; cached against the play and fitted model.

Precomputed reviews remain authoritative. No season/game allowlist is used.
"""
import copy
import json
import logging
from collections import OrderedDict
from threading import RLock

from .scenarios import create

log = logging.getLogger(__name__)
_cache = OrderedDict()
_lock = RLock()


def flat_recommendation(rec):
    if rec is None:
        return None
    evidence = rec.evidence
    call = rec.call.type
    decision = {"unchanged":"target_was_reasonable", "run":"suggest_run_play", "punt":"suggest_punt"}.get(call, "consider_alternative")
    target = evidence.get("best_alternative_receiver_id") if decision == "consider_alternative" else evidence.get("targeted_receiver_id")
    reason = {"target_was_reasonable":"The model found no clear receiver improvement over the actual target.",
              "suggest_run_play":"The model found no open receiver window and suggests considering a run.",
              "suggest_punt":"The model suggests considering a punt on fourth down."}.get(decision,
              "A different receiver was predicted to have more separation at arrival.")
    return {"decision":decision, "targetNflId":int(target or 0),
            "targetedNflId":int(evidence.get("targeted_receiver_id") or 0), "reason":reason,
            "separationAdvantageYards":evidence.get("alternative_separation_advantage_yards", 0),
            "caveat":f"{rec.confidence} confidence; retrospective separation heuristic, not an outcome prediction.",
            "evidence":evidence}


def generate(doc, saved_report=None):
    from gridiron_tracking.hindsight import read_play, to_play_json
    from gridiron_counterfactual.review import review_play
    from gridiron_counterfactual.forecast import with_alternative_ball
    track = read_play(copy.deepcopy(doc))
    result = review_play(track)
    if saved_report:
        from gridiron_counterfactual.recommendation import from_report
        result.recommendation = from_report(saved_report)
    if result.recommendation is None:
        raise ValueError("No supported receiver decision was found for this play.")
    rec = flat_recommendation(result.recommendation)
    if saved_report and saved_report.get("recommendation_reason"):
        rec["reason"] = saved_report["recommendation_reason"]
    if rec["decision"] == "suggest_punt":
        raise ValueError("The model suggests a punt; punt trajectories are not supported.")
    if rec["decision"] == "suggest_run_play":
        combined = create(doc, "run")
        combined["scenario"]["author"] = "model"
        combined["scenario"]["assumptions"][0] = "The model suggests considering a run; this path is an unscored illustration."
    else:
        scenario = with_alternative_ball(track, result.forecast, result.recommendation)
        combined = to_play_json(scenario)
        start = result.forecast.frames[0].t
        combined["simulationStartFrameId"] = next(f["frameId"] for f in combined["frames"]
            if (f["frameId"]-combined["snapFrameId"])/combined["frameRate"] >= start-1e-5)
    combined.update(suggested=True, recommendation=rec, realPlayDescription=doc.get("description", ""),
                    description=rec["reason"], dataNotes=result.notes + result.recommendation.assumptions)
    for key in ("players", "possessionTeam", "defensiveTeam", "homeTeam", "visitorTeam", "quarter", "gameClock", "driveNumber", "down", "yardsToGo", "sourceVideo"):
        if key in doc:
            combined[key] = copy.deepcopy(doc[key])
    combined.setdefault("provenance", {})["modelReview"] = {"method":"coordinate_model_runtime", "retrospective":True,
        "verdictSource":"saved_decision_report" if saved_report else "coordinate_model_runtime"}
    return combined, result.recommendation.to_json()


def dynamic_review(store, play_id):
    from gridiron_counterfactual.review import DEFAULT_MODEL
    path = store.play_path(play_id)
    if path is None or play_id in store.suggested:
        return None
    stamp = path.stat()
    model_stamp = DEFAULT_MODEL.stat() if DEFAULT_MODEL.is_file() else None
    from gridiron_counterfactual.motion import DEFAULT_MODEL as MOTION_MODEL
    motion_stamp = MOTION_MODEL.stat() if MOTION_MODEL.is_file() else None
    saved_report = store.report(play_id)
    # A saved receiver verdict may need its missing illustration rebuilt. A
    # play-by-play-only recommendation has no receiver or trajectory to rebuild,
    # even if a lateral was also tagged pass_forward in the tracking export.
    if saved_report is not None and saved_report.get("decision") not in {
        "target_was_reasonable", "consider_alternative", "suggest_run_play"
    }:
        return None
    key = (str(path.resolve()), stamp.st_mtime_ns, stamp.st_size,
           str(DEFAULT_MODEL), model_stamp.st_mtime_ns if model_stamp else None,
           str(MOTION_MODEL), motion_stamp.st_mtime_ns if motion_stamp else None,
           json.dumps(saved_report, sort_keys=True))
    with _lock:
        if key in _cache:
            _cache.move_to_end(key)
            return _cache[key]
        doc = json.loads(path.read_text())
        events = {e for f in doc.get("frames", []) for e in [f.get("event"), *(f.get("events") or [])]}
        result = None
        if not doc.get("simulated"):
            try:
                if events & {"pass_forward", "pass_shovel"}:
                    try:
                        result = generate(doc, saved_report) if saved_report is not None else generate(doc)
                    except (ValueError, FileNotFoundError) as e:
                        log.info("Pass review for %s unavailable: %s", play_id, e)
                # An unavailable animation must never replace a saved verdict
                # with a different spatial decision for the same play.
                if result is None and saved_report is None:
                    from gridiron_counterfactual.spatial_review import review as spatial_review
                    result = spatial_review(doc)
            except (ValueError, FileNotFoundError, OSError, KeyError, TypeError) as e:
                log.info("Play %s cannot be reviewed: %s", play_id, e)
        _cache[key] = result
        while len(_cache) > 128:
            _cache.popitem(last=False)
        return result


def suggested(store, play_id):
    if play_id in store.suggested:
        return store.suggested[play_id]
    result = dynamic_review(store, play_id)
    return result[0] if result and not result[0].get("reviewOnly") else None


def entries(store):
    # Only indexed actual plays, plus the existing exports. Never review the
    # other model's simulated outputs or video placeholders as recorded data.
    ids = set(store.suggested)
    ids.update(p.id for game in store.games.values() for p in game.plays)
    for pid in sorted(ids):
        try:
            play = store.suggested.get(pid)
            if play is None:
                result = dynamic_review(store, pid)
                play = result[0] if result else None
        except (OSError, ValueError, KeyError, TypeError, ImportError) as error:
            log.warning("Skipping unavailable review for %s: %s", pid, error)
            continue
        if play:
            yield pid, play


def summaries(store):
    """A model verdict remains available even when it has no animated version."""
    result = {}
    for pid, play in entries(store):
        rec = play["recommendation"]
        result[pid] = {"playId":pid, "decision":rec["decision"], "targetNflId":rec["targetNflId"],
                       "reason":rec["reason"], "caveat":rec.get("caveat"),
                       "reviewOnly":bool(play.get("reviewOnly"))}
    for pid, report in store.reports.items():
        if pid in result or store.play_path(pid) is None:
            continue
        from gridiron_counterfactual.recommendation import from_report
        rec = flat_recommendation(from_report(report))
        result[pid] = {"playId":pid, "decision":report["decision"], "targetNflId":rec["targetNflId"],
                       "reason":report.get("recommendation_reason") or rec["reason"],
                       "caveat":report.get("caveat") or rec["caveat"], "reviewOnly":True}
    return [result[pid] for pid in sorted(result)]
