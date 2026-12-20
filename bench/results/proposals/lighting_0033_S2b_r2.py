import bpy

wall_light = bpy.data.objects['wall light']
top_light = bpy.data.objects['top light']

wall_light.data.energy = 80
top_light.data.energy = 70

wall_light.data.color = (1, 1, 0)
top_light.data.color = (0.82, 0.75, 0.92)

import math as _bl_math
_obj = bpy.data.objects.get('top light')
if _obj is not None and _obj.data is not None:
    _obj.data.energy = 37.55
_obj = bpy.data.objects.get('wall light')
if _obj is not None and _obj.data is not None:
    _obj.data.energy = 49.42656249999999

