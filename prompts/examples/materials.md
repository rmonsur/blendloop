## Example — materials (`set_material_input`)

Vase material `Glaze` is too pale in Q5; Base Color is a 4-component socket
and Roughness is a scalar socket.

```json
{
  "candidates": [
    {"edits": [{"op": "set_material_input", "object": "Vase", "material": "Glaze", "node": "Principled BSDF", "input": "Base Color", "value": [0.2, 0.3, 0.8, 1.0]}], "rationale": "Shift Glaze toward blue to match the reference vase."},
    {"edits": [{"op": "set_material_input", "object": "Vase", "material": "Glaze", "node": "Principled BSDF", "input": "Roughness", "value": 0.25}], "rationale": "Lower Roughness for a glossier highlight."},
    {"edits": [{"op": "set_material_input", "object": "Vase", "material": "Glaze", "node": "Principled BSDF", "input": "Base Color", "value": [0.3, 0.3, 0.6, 1.0]}, {"op": "set_material_input", "object": "Vase", "material": "Glaze", "node": "Principled BSDF", "input": "Roughness", "value": 0.35}], "rationale": "Combined colour and roughness step."},
    {"edits": [{"op": "set_material_input", "object": "Vase", "material": "Glaze", "node": "Principled BSDF", "input": "Base Color", "value": [0.15, 0.2, 0.9, 1.0]}], "rationale": "Stronger blue shift."}
  ]
}
```
