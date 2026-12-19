## Example — lighting (`set_light`)

KeyLight renders too cool and dim: the reference is brighter and warmer in Q2.

```json
{
  "candidates": [
    {"edits": [{"op": "set_light", "light": "KeyLight", "color": [1.0, 0.85, 0.7], "energy": 850}], "rationale": "Warm KeyLight and raise energy to cut the red residual in Q2."},
    {"edits": [{"op": "set_light", "light": "KeyLight", "energy": 1100}], "rationale": "Energy-only step: boost brightness by about 30 percent."},
    {"edits": [{"op": "set_light", "light": "KeyLight", "location": [2.0, -3.0, 4.0], "rotation_euler_deg": [50, 0, 30]}], "rationale": "Re-aim KeyLight toward the Q2/Q3 residual lobe."},
    {"edits": [{"op": "set_light", "light": "KeyLight", "color": [1.0, 0.95, 0.88], "energy": 700}], "rationale": "Slightly warm colour and a smaller energy step."}
  ]
}
```
