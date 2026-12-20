import bpy

corner_lamp = bpy.data.objects['corner lamp']
floor_light = bpy.data.objects['floor light']

corner_lamp.data.energy = 500
floor_light.data.energy = 0

corner_lamp.data.color = (.9, 1, .45)
floor_light.data.color = (.8, .8, .45)

import math as _bl_math
_obj = bpy.data.objects.get('corner lamp')
if _obj is not None and _obj.data is not None:
    _obj.data.energy = 300.14238281249993

