"""Smoke tests for the public workspace and its Studio preview files."""

import pytest
from fastapi.testclient import TestClient

from api.main import app
from api.video import Calibration

client = TestClient(app)


def test_workspace_serves_its_linked_assets():
    page = client.get("/")
    assert page.status_code == 200
    assert "Hindsight" in page.text
    for path in ("/workspace/style.css", "/workspace/app.js", "/studio/Player.html"):
        assert path in page.text
        asset = client.get(path)
        assert asset.status_code == 200 and asset.content


def test_player_studio_has_the_runtime_rig_and_motion():
    import struct
    page = client.get("/studio/Player.html")
    assert page.status_code == 200 and "Compare.html" in page.text
    for asset in ("player.js", "model.js", "field.js", "Afternoon.jpg", "Sunset.jpg",
                  "Digits.png", "Compare.html", "Hindsight.mp4"):
        assert client.get(f"/studio/{asset}", headers={"Range": "bytes=0-15"}).status_code in (200, 206)
    for asset, signature in (("Varsity", b"HSA2"), ("Leather", b"HSB1"), ("Folds", b"HSF1")):
        assert client.get(f"/studio/{asset}.bytes").content[:4] == signature
    motion = client.get("/studio/Cut.bin").content
    assert struct.unpack_from("<4sIII", motion) == (b"HSP1", 72, 48, 376)
    assert len(motion) == 16 + 72 * 376 * 4
    assert client.get("/studio/Athlete.shader").status_code == 404


def test_studio_calibration_matches_upload_contract():
    response = client.get("/studio/Calibration.json")
    assert response.status_code == 200
    Calibration.model_validate(response.json())


@pytest.mark.parametrize("name,signature", [
    ("Drill.mp4", b"ftyp"), ("Scrimmage.mp4", b"ftyp"),
    ("Cut.mp4", b"ftyp"), ("Cut.png", b"\x89PNG\r\n\x1a\n"),
])
def test_studio_preview_bytes(name, signature):
    response = client.get(f"/studio/{name}", headers={"Range": "bytes=0-15", "Accept-Encoding": "identity"})
    # Older Starlette versions return the complete file for a range request.
    assert response.status_code in (200, 206)
    assert signature in response.content[:16]
    if response.status_code == 206:
        assert response.headers["content-range"].startswith("bytes 0-15/")
        assert len(response.content) == 16


@pytest.mark.parametrize("name", ["Varsity.blend", "Cut.blend"])
def test_studio_keeps_blender_sources_private(name):
    assert client.get(f"/studio/{name}", headers={"Range": "bytes=0-15"}).status_code == 404
