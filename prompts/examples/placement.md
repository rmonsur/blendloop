## Example — placement (`set_transform`)

Chair is in Q6 but the red residual lobe sits in Q4/Q5 and the projected box is
too far right.

```json
{
  "candidates": [
    {"edits": [{"op": "set_transform", "object": "Chair", "location": [-0.35, 0.0, 0.0]}], "rationale": "Shift Chair 0.35 m along -X toward the Q4/Q5 residual."},
    {"edits": [{"op": "set_transform", "object": "Chair", "location": [-0.2, 0.15, 0.0], "rotation_euler_deg": [0, 0, 12]}], "rationale": "Smaller move plus 12 deg yaw to match the silhouette."},
    {"edits": [{"op": "set_transform", "object": "Chair", "location": [-0.6, 0.0, 0.0], "rotation_euler_deg": [0, 0, -10]}], "rationale": "Larger -X jump in case the perspective error is underestimated."},
    {"edits": [{"op": "set_transform", "object": "Chair", "location": [-0.25, 0.0, 0.1]}], "rationale": "Lift Chair slightly to close the red band at the top of Q5."}
  ]
}
```
