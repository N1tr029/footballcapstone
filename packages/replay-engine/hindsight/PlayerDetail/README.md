# Detailed athlete

This matched mesh and jersey pair adds the open helmet, face, cage, pads and uniform folds
from the [Windows athlete revision](https://github.com/N1tr029/footballcapstone/commit/e6b174596ece3dc34334ac738a36aa730b8df01d).
The Unity player reads both files once at launch. Pass the absolute path to this
directory with `-hindsightAthlete`. Launch without the flag for the original
packaged rig. The same field coordinates, joint inputs and replay controls drive both.

The authoring source for these exports is `tools/build_athlete.py` and
`tools/helmet_detail.py` at the linked revision. Regenerate in an isolated
checkout of that revision. Copy only `Varsity.bytes` and `Folds.bytes` from
its `Assets/Resources/Hindsight` directory into this folder together. Preserve
the main project's embedded resources, scene and playback adapters.
