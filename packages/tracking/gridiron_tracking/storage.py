"""Publish complete JSON documents without exposing partial writes to readers."""
import json
import os
from pathlib import Path
import tempfile


def atomic_json(path,document,*,indent=None):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    pending=None
    try:
        with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',dir=path.parent,prefix='.'+path.name+'-',suffix='.tmp',delete=False) as stream:
            pending=Path(stream.name)
            json.dump(document,stream,indent=indent,allow_nan=False)
            stream.write('\n');stream.flush();os.fsync(stream.fileno())
        pending.replace(path)
    finally:
        if pending is not None:pending.unlink(missing_ok=True)
