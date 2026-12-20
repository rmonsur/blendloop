import bpy

wall_light = bpy.data.objects['wall light']
top_light = bpy.data.objects['top light']

wall_light.data.energy = 28
top_light.data.energy = 58

wall_light.data.color = (0.85, 0.65, 0.4)
top_light.data.color = (0.75, 0.72, 0.98)

import math as _bl_math
_obj = bpy.data.objects.get('wall light')
if _obj is not None and _obj.data is not None:
    _obj.data.energy = 35.0
    _obj.location = (-1.5, -0.5, 2.2)

