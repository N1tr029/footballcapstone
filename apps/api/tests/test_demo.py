from fastapi.testclient import TestClient

from api.main import app


def test_review_desk_and_script_are_served_by_the_api():
    with TestClient(app) as client:
        page = client.get("/demo")
        assert page.status_code == 200
        assert "text/html" in page.headers["content-type"]
        assert 'id="upload"' in page.text
        assert 'id="alternative"' in page.text
        script = client.get("/demo/app.js")
        assert script.status_code == 200
        assert "javascript" in script.headers["content-type"]


def test_receiver_analysis_is_on_the_same_api_as_video():
    with TestClient(app) as client:
        assert client.get("/receiver-whatif").status_code == 200
        assert client.get("/video/examples").status_code == 200
