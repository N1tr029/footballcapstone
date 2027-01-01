"""Reopening the just-uploaded play should reuse only the same reviewed revision."""
import os
import pytest
from api import video


@pytest.mark.parametrize("edit", ["track", "spec", "model"])
def test_library_reuses_one_review_and_rechecks_replaced_files(monkeypatch, tmp_path, edit):
    for name in ("RUNS", "SPEC_DIR", "REPO_ROOT"):
        monkeypatch.setattr(video,name,tmp_path)
    paths = {"track": tmp_path/"play/track.json", "spec": tmp_path/"play.json",
             "model": tmp_path/"packages/counterfactual/models/short_motion.joblib"}
    for path in paths.values():
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_bytes(b"abc")
    def encode(name,summary):
        summary.update(analysisReady=True,rosterSize=22)
        return {},b"{}"
    monkeypatch.setattr(video, "_encode_play",encode)
    monkeypatch.setattr(video, "_recent_summary",None)
    monkeypatch.setattr(video, "_cached_review_summary",lambda *args: {"analysisReady":False})
    version = tuple(video._file_version(p) for p in paths.values()) + (None,)
    video._latest_payload("play",version)
    assert video._review_summary("play") == {"analysisReady":True,"rosterSize":22}
    changed = paths[edit]
    old = changed.stat()
    replacement = tmp_path/"new"
    replacement.write_bytes(b"xyz")
    os.utime(replacement, ns=(old.st_atime_ns, old.st_mtime_ns))
    replacement.replace(changed)
    assert not video._review_summary("play")["analysisReady"]
