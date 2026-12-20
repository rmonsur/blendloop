import bpy

top_area = bpy.data.objects['top_area']
side_area_1 = bpy.data.objects['side_area_1']
side_area_2 = bpy.data.objects['side_area_2']
top_point = bpy.data.objects['top_point']
side_point_1 = bpy.data.objects['side_point_1']
side_point_2 = bpy.data.objects['side_point_2']

top_area.data.energy = 0
side_area_1.data.energy = 0
side_area_2.data.energy = 0
top_point.data.energy = 0
side_point_1.data.energy = 0
side_point_2.data.energy = 0

top_area.data.color = (1, 1, 1)
side_area_1.data.color = (1, 1, 1)
side_area_2.data.color = (1, 1, 1)
top_point.data.color = (1, 1, 1)
side_point_1.data.color = (1, 1, 1)
side_point_2.data.color = (1, 1, 1)

top_area.location = (0, 0, 8)
side_area_1.location = (0, -5, 3)
side_area_2.location = (0, 5, 3)
top_point.location = (0, 0, 8)
side_point_1.location = (0, -5, 3)
side_point_2.location = (0, 5, 3)

import math as _bl_math
_obj = bpy.data.objects.get('top_area')
if _obj is not None and _obj.data is not None:
    _obj.data.color = (1.0, 0.92, 0.82)
    _obj.data.energy = 1019.9375
_obj = bpy.data.objects.get('side_area_1')
if _obj is not None and _obj.data is not None:
    _obj.data.color = (1.0, 0.92, 0.82)
    _obj.data.energy = 509.92500000000007
_obj = bpy.data.objects.get('side_area_2')
if _obj is not None and _obj.data is not None:
    _obj.data.color = (1.0, 0.92, 0.82)
    _obj.data.energy = 510.125

