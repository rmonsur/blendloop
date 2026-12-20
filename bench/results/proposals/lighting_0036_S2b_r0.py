import bpy

corner_lamp = bpy.data.objects['corner lamp']
floor_light = bpy.data.objects['floor light']

corner_lamp.data.energy = 100
floor_light.data.energy = 50

corner_lamp.data.color = (.2, 1, .45)
floor_light.data.color = (.8, .7, .45)

import math as _bl_math
_obj = bpy.data.objects.get('corner lamp')
if _obj is not None and _obj.data is not None:
    _obj.data.color = (1.0, 0.9, 0.6)
    _obj.data.energy = 138.82714843749997
_obj = bpy.data.objects.get('floor light')
if _obj is not None and _obj.data is not None:
    _obj.data.color = (1.0, 0.85, 0.6)
    _obj.data.energy = 113.0296875

