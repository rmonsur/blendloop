## Example — shape keys (`set_shape_key`)

The task asks for a wider smile; Face has shape key `Smile` in [0.0, 1.0].

```json
{
  "candidates": [
    {"edits": [{"op": "set_shape_key", "object": "Face", "key": "Smile", "value": 0.65}], "rationale": "Raise Smile to 0.65 toward the requested expression."},
    {"edits": [{"op": "set_shape_key", "object": "Face", "key": "Smile", "value": 0.85}], "rationale": "Stronger Smile in case the reference is close to maximum."},
    {"edits": [{"op": "set_shape_key", "object": "Face", "key": "Smile", "value": 0.45}], "rationale": "Conservative Smile step."},
    {"edits": [{"op": "set_shape_key", "object": "Face", "key": "Smile", "value": 1.0}], "rationale": "Full Smile to test the upper bound."}
  ]
}
```
