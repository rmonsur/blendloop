import bpy

wall_light = bpy.data.objects['wall light']
top_light = bpy.data.objects['top light']

wall_light.data.energy = 30
top_light.data.energy = 0

wall_light.data.color = (0.88, 0.66, 0.35)
top_light.data.color = (0.76, 0.78, 0.94)

import math as _bl_math
_obj = bpy.data.objects.get('top light')
if _obj is not None and _obj.data is not None:
    _obj.data.color = (1.0, 0.93, 0.82)
    _obj.data.energy = 16.552945312500004
_obj = bpy.data.objects.get('wall light')
if _obj is not None and _obj.data is not None:
    _obj.data.energy = 97.18375000000002

