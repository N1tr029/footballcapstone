"""Opt-in release forecasts. The rest of the API can run without ML packages."""
from __future__ import annotations

import json
import logging
import math
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .store import PlayStore

log = logging.getLogger(__name__)
Id = Annotated[int, Field(ge=0, le=2**53 - 1)]
Name = Annotated[str, Field(min_length=1, max_length=128)]
Horizon = Annotated[int, Query(ge=1, le=30, description="Assumed flight duration in tenths of a second")]


class _Input(BaseModel):
    model_config = ConfigDict(strict=True, allow_inf_nan=False, str_strip_whitespace=True)


class _Player(_Input):
    nflId: Id
    side: Literal["offense", "defense"]
    club: Name
    name: Name
    position: Name
    jerseyNumber: int = Field(ge=0, le=99)


class _Point(_Input):
    x: float = Field(ge=0, le=120)
    y: float = Field(ge=0, le=53.34)


class _State(_Point):
    nflId: Id
    o: float = Field(ge=0, le=360)
    dir: float = Field(ge=0, le=360)
    s: float = Field(ge=0, le=15)
    oSource: str | None = None


class _Frame(_Input):
    frameId: Id = Field(ge=1)
    event: str | None = None
    frameType: str
    players: list[_State] = Field(min_length=22, max_length=22)
    ball: _Point | None = None


class _Release(_Input):
    schemaVersion: Literal[1]
    gameId: Id
    playId: Id
    frameRate: Literal[10]
    snapFrameId: Id
    possessionTeam: Name
    defensiveTeam: Name
    homeTeam: Name | None = None
    visitorTeam: Name | None = None
    down: int = Field(ge=1, le=4)
    yardsToGo: int = Field(ge=1, le=100)
    lineOfScrimmage: float = Field(ge=10, le=110)
    players: list[_Player] = Field(min_length=22, max_length=22)
    frames: list[_Frame] = Field(min_length=11)


def _release(doc: dict) -> _Release:
    provenance = doc.get("provenance", {})
    if not isinstance(provenance, dict):
        raise ValueError("Invalid tracking provenance.")
    coordinates = provenance.get("coordinates", {})
    if not isinstance(coordinates, dict):
        raise ValueError("Invalid tracking coordinates.")
    if (doc.get("simulated", False) is not False or doc.get("simulatedFrom") is not None
            or doc.get("simulationStartFrameId") is not None or coordinates.get("simulated")
            or coordinates.get("source") == "simulated"):
        raise ValueError("A forecast requires observed tracking. Simulated input cannot be scored.")
    if provenance.get("contract_valid", True) is not True:
        raise ValueError("The input tracking failed validation. Correct its contract problems before scoring.")
    if (doc.get("frameRate") != 10 or coordinates.get("rate_hz", 10) != 10
            or doc.get("playDirection", "right") != "right"):
        raise ValueError("Provide a 10 Hz play with positions in yards and offense attacking +x.")
    if not isinstance(doc.get("frames"), list):
        raise ValueError("Provide tracking frames through the pass release.")
    frames = []
    for frame in doc["frames"]:
        if not isinstance(frame, dict):
            raise ValueError("Invalid tracking frame.")
        frames.append(frame)
        if frame.get("event") in ("pass_forward", "pass_shovel"):
            break
    else:
        raise ValueError("No pass release was recorded. Choose a pass with a pass_forward or pass_shovel event.")
    # No validation, feature extraction or scenario selection depends on a
    # frame after the release, even if the client supplies the entire game.
    play = _Release.model_validate({**doc, "frames": frames})
    snaps = [f for f in play.frames if f.event == "ball_snap"]
    if (len(snaps) != 1 or snaps[0].frameId != play.snapFrameId or snaps[0].frameType != "SNAP"
            or play.frames[-1].frameId <= play.snapFrameId):
        raise ValueError("A ball_snap event matching snapFrameId must precede the throw.")
    if (not snaps[0].ball or not play.frames[-1].ball
            or abs(snaps[0].ball.x - play.lineOfScrimmage) > 2):
        raise ValueError("Provide the ball at snap and release and a matching line of scrimmage.")
    ids = {p.nflId for p in play.players}
    if len(ids) != 22 or play.possessionTeam == play.defensiveTeam:
        raise ValueError("Provide two distinct teams and 22 unique player IDs.")
    if ((play.homeTeam or play.visitorTeam)
            and {play.homeTeam, play.visitorTeam} != {play.possessionTeam, play.defensiveTeam}):
        raise ValueError("Home and visitor clubs must match the offensive and defensive teams.")
    for side, team in (("offense", play.possessionTeam), ("defense", play.defensiveTeam)):
        group = [p for p in play.players if p.side == side]
        if len(group) != 11 or any(p.club != team for p in group):
            raise ValueError("Provide 11 players per side with clubs matching possessionTeam and defensiveTeam.")
    for index, frame in enumerate(play.frames, start=play.frames[0].frameId):
        if frame.frameId != index or {s.nflId for s in frame.players} != ids:
            raise ValueError("Tracking needs contiguous frames with the same 22 IDs through the throw.")
        phase = "BEFORE_SNAP" if index < play.snapFrameId else "SNAP" if index == play.snapFrameId else "AFTER_SNAP"
        if frame.frameType != phase:
            raise ValueError("Frame types must agree with the snap and release sequence.")

    # Refuse common tracking failures, including flipped fields, a stray
    # ball detection or player ID switches during the model's history window.
    qbs = [p.nflId for p in play.players if p.side == "offense" and p.position == "QB"]
    if len(qbs) != 1:
        raise ValueError("Provide one offensive quarterback.")
    snap_qb = next(s for s in snaps[0].players if s.nflId == qbs[0])
    release = play.frames[-1]
    release_qb = next(s for s in release.players if s.nflId == qbs[0])
    if snap_qb.x > play.lineOfScrimmage:
        raise ValueError("Normalize the field so the quarterback starts behind the line and offense attacks +x.")
    if math.hypot(release.ball.x - release_qb.x, release.ball.y - release_qb.y) > 5:
        raise ValueError("The ball at release must be near the quarterback.")
    previous = {}
    for frame in play.frames[-11:]:
        if len({(s.x, s.y) for s in frame.players}) != 22:
            raise ValueError("Some player locations coincide in the release window.")
        if previous and any(math.hypot(s.x - previous[s.nflId].x, s.y - previous[s.nflId].y) > 2
                            for s in frame.players):
            raise ValueError("Check for player ID switches or position jumps in the last second of tracking.")
        previous = {s.nflId: s for s in frame.players}
    return play


def _forecast(doc: dict, horizon: int, target: int | None):
    try:
        play = _release(doc)
    except ValidationError as exc:
        issue = exc.errors(include_input=False)[0]
        field = ".".join(map(str, issue["loc"]))
        raise HTTPException(422, f"Invalid release input at {field}. {issue['msg']}") from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    try:
        from gridiron_counterfactual.release import project

        result = project(play.model_dump(), horizon, target)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except (ImportError, OSError, RuntimeError) as exc:
        log.exception("Pass forecast unavailable")
        raise HTTPException(503, "The pass model or its ML dependencies are unavailable.") from exc
    coordinates = doc.get("provenance", {}).get("coordinates", {})
    if coordinates.get("measured") is False or coordinates.get("source") == "vision":
        result["notes"].append("Positions were estimated from video. Field calibration and tracking errors affect this projection.")
    if any(s.oSource not in (None, "measured") for s in play.frames[-1].players):
        result["notes"].append("Some release orientations are estimated.")
    return result


def forecast_router(store: PlayStore) -> APIRouter:
    router = APIRouter(tags=["Pass forecast"])

    @router.get("/plays/{play_id}/forecast")
    def bundled(play_id: str, horizonFrames: Horizon = 10, targetNflId: int | None = None):
        """Project a selected pass from the release. No post-throw inputs are used."""
        path = store.play_path(play_id.removesuffix(".json"))
        if path is None:
            raise HTTPException(404, "Play not found.")
        try:
            play = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise HTTPException(422, "Could not read the selected play.") from exc
        if not isinstance(play, dict):
            raise HTTPException(422, "Expected a Hindsight JSON object.")
        return _forecast(play, horizonFrames, targetNflId)

    @router.post("/forecast")
    def prepared(play: dict, horizonFrames: Horizon = 10, targetNflId: int | None = None):
        """Submit a Hindsight v1 play normalized to +x, with observed snap and pass events."""
        return _forecast(play, horizonFrames, targetNflId)

    return router
