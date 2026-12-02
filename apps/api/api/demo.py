"""Local review desk: upload, replay and compare through the same API as Unity."""
from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import FileResponse
from .store import REPO_ROOT

router = APIRouter()
STATIC = REPO_ROOT / "apps/api/api/web"


@router.get("/demo", include_in_schema=False)
def demo():
    return FileResponse(STATIC / "index.html")


@router.get("/demo/app.js", include_in_schema=False)
def demo_script():
    return FileResponse(STATIC / "app.js", media_type="text/javascript")
