# Half-second movement estimates from anonymous tracks

Given nine chronological field positions, `project(history)` returns the estimated change in x and y over the **next 0.5 seconds**, in yards. The samples must come from one continuous 10 Hz track. Each estimate uses 0.8 seconds of history. The caller checks visibility, timing, field registration and track continuity.

```python
from gridiron_counterfactual.motion import project, RADIUS_YARDS

dx, dy = project(history)
endpoint = (history[-1][0] + dx, history[-1][1] + dy)
```

This estimator needs only the Python standard library and the bundled `motion.json` coefficients. It uses no roster, team, ball, body orientation, snap timing or pass model. It cannot identify a player, infer a play call or recommend a throw.

## What the benchmark measures

The bundled 10 Hz game `2022090800` contributed 115 observed plays. The loader excluded five simulations and two vision imports. It retained all 22 tracks from the snap onward and used IDs only to align observations within each play. Every fifth play in numeric ID order was reserved for testing **before** making overlapping windows or adding noise. The remaining 92 plays yielded 90,068 histories. The 23 held-out plays yielded 18,876 histories. The JSON lists the held-out play IDs.

The score is the mean Euclidean distance in yards from the projected endpoint to the recorded position five frames later. Lower is better. All methods receive the same inputs and use the same clean target.

| Prediction method | Recorded inputs | Inputs with synthetic noise |
| --- | ---: | ---: |
| Learned displacement | **0.307** | **0.783** |
| Constant velocity over the last 0.5 s | 0.629 | 0.825 |
| Constant velocity over the last 0.4 s | 0.572 | 0.823 |
| Straight line fitted to the last six samples | 0.673 | 0.856 |

With synthetic noise, mean error fell by 0.042 yards compared with the half-second constant velocity estimate. That improvement held on each of the 23 test plays. The model's median error was 0.271 yards on recorded inputs and 0.732 yards with noise.

`RADIUS_YARDS` is **1.125 yards** rounded here. It is the 80th percentile of endpoint errors pooled across the noisy test histories. It describes this particular stress test. It cannot establish an 80% confidence region for a new video, player or situation.

## How the fit works

The eight successive two-dimensional changes in position form the inputs. Two scalar values adapt the weights to the trajectory. One measures overall displacement divided by 4 yards. The other measures root mean square change between successive steps divided by 0.4 yards. Each is capped at one. Multiplying the eight steps by each scalar and keeping the original eight gives 24 vector features. Ridge regression fits one coefficient per feature with a penalty of 0.0005 on the sum of squared coefficients, using mean squared error across both axes. The same weights apply to both coordinates, so moving, rotating or reflecting a path preserves the corresponding displacement.

Training used each recorded history and one noisy copy. For each track and axis the perturbation combines a persistent Gaussian offset with standard deviation 0.06 yards, independent jitter of 0.08 yards and a drifting Gaussian error of 0.18 yards with lag-one correlation 0.7. The components give about 0.21 yards of standard deviation per axis. These are stress-test assumptions. Actual errors depend on the clip. Noise is drawn on entire trajectories so overlapping histories share the same observations. The target is the recorded endpoint minus the final **input** position, including any input error.

Four independent noise draws per held-out trajectory gave 75,504 noisy test cases. Histories overlap, and repeated noise draws share recorded endpoints. The independent split is by play. Only one game is represented and the same athletes can appear on both sides of the split. This benchmark does not measure transfer to another game, camera, tracking system or level of play. Real video can contain perspective errors, missed detections and identity switches outside the noise model. Offline smoothing can also use later video frames. A projection at an earlier timestamp on those smoothed tracks is a retrospective illustration.

## Reproduce from the repository root

```bash
python packages/counterfactual/train_motion.py
python -m pytest packages/counterfactual/tests/test_motion.py -q
```

Training requires NumPy and the bundled game. There are no downloads. The first command prints the fit and evaluation without changing files. Add `--write` to replace the coefficients. The script requires lower mean error than all three noisy baselines before writing.
