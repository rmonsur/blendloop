import bpy

corner_lamp = bpy.data.objects['corner lamp']
floor_light = bpy.data.objects['floor light']

corner_lamp.data.energy = 500
floor_light.data.energy = 1000

corner_lamp.data.color = (1, 0, .5)
floor_light.data.color = (.8, .8, .45)

import math as _bl_math
_obj = bpy.data.objects.get('corner lamp')
if _obj is not None and _obj.data is not None:
    _obj.data.color = (1.0, 0.9, 0.6)
    _obj.data.energy = 222.04375000000005
_obj = bpy.data.objects.get('floor light')
if _obj is not None and _obj.data is not None:
    _obj.data.energy = 1019.9156250000001

