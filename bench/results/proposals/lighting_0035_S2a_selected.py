import bpy

wall_light = bpy.data.objects['wall light']
top_light = bpy.data.objects['top light']

wall_light.data.energy = 0
top_light.data.energy = 62

wall_light.data.color = (0.81, 0.72, 0.39)
top_light.data.color = (0.83, 0.69, 0.97)

import math as _bl_math
_obj = bpy.data.objects.get('wall light')
if _obj is not None and _obj.data is not None:
    _obj.data.color = (1.0, 0.8, 0.5)
    _obj.data.energy = 55.0
    _obj.location = (-1.5, -0.55, 2.0)
_obj = bpy.data.objects.get('top light')
if _obj is not None and _obj.data is not None:
    _obj.data.color = (1.0, 0.9, 0.75)
    _obj.data.energy = 50.0

