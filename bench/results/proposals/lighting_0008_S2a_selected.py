import bpy

front_area = bpy.data.objects['front_area']
side_area_1 = bpy.data.objects['side_area_1']
side_area_2 = bpy.data.objects['side_area_2']
top_area = bpy.data.objects['top_area']
top_point = bpy.data.objects['top_point']

front_area.data.energy = 50.27
side_area_1.data.energy = 10.83
side_area_2.data.energy = 12.15  
top_area.data.energy = 8.32  
top_point.data.energy = 5.4

front_area.data.color = (1, 0.296, 0)
side_area_1.data.color = (0.876, 0.555, 0.857)
side_area_2.data.color = (0.25, 0.88, 1)  
top_area.data.color = (1, 0.88, 0.25)  
top_point.data.color = (1, 0.300, 0.834)

front_area.location = (-0.3151, -0.4322, 0.361)
side_area_1.location = (-0.4267, 0.3767, 0.4435)
side_area_2.location = (0.7558, -0.2978, 0.295)
top_area.location = (0, 0, 1.1032)
top_point.location = (0.0071, 0.1756, 0.4689)

import math as _bl_math
_obj = bpy.data.objects.get('front_area')
if _obj is not None and _obj.data is not None:
    _obj.data.color = (1.0, 0.42, 0.6)
    _obj.data.energy = 13.0
_obj = bpy.data.objects.get('top_area')
if _obj is not None and _obj.data is not None:
    _obj.data.energy = 3.0
_obj = bpy.data.objects.get('top_point')
if _obj is not None and _obj.data is not None:
    _obj.data.energy = 5.0

