# Gestures

## Recognition pipeline

Each frame produces stable left/right `HandObservation` records. Static geometry, temporal trajectories, recorded samples, and two-hand composition produce confidence-scored detections. A separate state machine applies confidence, hysteresis, dwell, cooldown, handedness, stability, and safety mode before routing an action.

Landmark geometry is normalized to palm scale. Dynamic trajectories are translation/scale normalized and bounded to a short history. Recorded sequences use normalized 63-value landmark frames and dynamic-time-warping distance. No cloud or additional opaque model is used.

## Built-in static gestures

| Name | Meaning |
|---|---|
| `open_palm` | Five extended fingers |
| `fist` | Closed hand |
| `thumbs_up` | Extended thumb, other fingers folded |
| `peace` | Index and middle extended |
| `point` | Index extended |
| `pinch` | Thumb and index tips together |
| `three_fingers` | Index, middle, ring extended |
| `rock` | Index and little finger extended |

## Dynamic gestures

`swipe_left`, `swipe_right`, `swipe_up`, `swipe_down`, `circle_clockwise`, `circle_counterclockwise`, `push`, `pull`, `wrist_rotate`, `move_left_right`, `move_right_left`, `raise_hand`, and `lower_hand` use recent wrist/palm trajectories. Direction reversal and circles require sufficient path length and reject high-jitter histories.

## Two-hand gestures

Composite expressions use handed sides, for example `left:fist+right:open_palm` and `left:pinch+right:pinch`. `two_hands:spread` measures increasing hand separation. `two_hands:stop` (two fists held for one second) is reserved and cannot be remapped or deleted.

## Continuous channels

The engine publishes `pinch_distance`, `hand_rotation`, `palm_height`, `hand_spread`, and `fist_squeeze` as smoothed 0–1 values at up to 10 Hz. These are intended for proportional volume, scroll, zoom, or future plugin controls; they do not bypass the safety state.

## Safety and false positives

- Start state is disarmed.
- `open_palm` held for the configured arm dwell arms commands.
- `fist` held for the configured disarm dwell disarms commands.
- Two fists trigger reserved STOP and pause execution.
- A lost hand releases held buttons and disarms after the grace period.
- Re-entry requires a stable hand before mouse movement resumes.
- Each gesture owns its threshold, dwell, cooldown, hysteresis, enabled state, and allowed hand.
- The active camera rectangle excludes unwanted image edges.

Tune in Test Mode first. Increase dwell/cooldown and confidence before modifying detector geometry.

## Recording a custom gesture

In **Gestures**, create a custom gesture, choose **Record**, perform it several times, then **Save recording**. Samples are normalized and stored in SQLite. Good recordings begin and end consistently, remain inside the active zone, and contain several repetitions under the expected lighting. The recognizer compares a short live sequence against every stored example and uses the nearest normalized DTW distance.

The API equivalents are `/api/recording/start`, `/api/recording/stop`, `/api/recording/cancel`, and `/api/gestures/{id}/samples`.

## Extending detectors

Static detectors are `GestureDefinition` instances in `gestures/static.py`. Dynamic recognition lives in `gestures/dynamic.py`; composition is isolated in `two_hand.py`. Add a detector, seed its database definition, add artificial-landmark positive/negative tests, then expose its description in the dashboard. Detector functions must remain side-effect free.
