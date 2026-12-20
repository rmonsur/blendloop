import bpy

corner_lamp = bpy.data.objects['corner lamp']
floor_light = bpy.data.objects['floor light']

corner_lamp.data.energy = 0
floor_light.data.energy = 100

corner_lamp.data.color = (.9, 1, .45)
floor_light.data.color = (.8, .8, .45)

import math as _bl_math
_obj = bpy.data.objects.get('corner lamp')
if _obj is not None and _obj.data is not None:
    _obj.data.energy = 255.93828124999996
_obj = bpy.data.objects.get('floor light')
if _obj is not None and _obj.data is not None:
    _obj.data.energy = 226.24921875

