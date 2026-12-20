import bpy


blue_couch = bpy.data.objects['blue_couch']
red_couch = bpy.data.objects['red_couch']
yellow_couch = bpy.data.objects['yellow_couch']
blue_pillow = bpy.data.objects['blue_pillow']
white_pillow = bpy.data.objects['white_pillow']


# These are the current locations of the movable objects
blue_couch.location = (-1.82253, 0.736965, 0.39324)
red_couch.location = (1.23163, 1.33517, 0.39324)
yellow_couch.location = (0.088651, -1.63873, 0.39324)
blue_pillow.location = (0.21218, 1.0372, -0.742606)
white_pillow.location = (1.32637, -0.723878, 1.255071)

# Do not move any objects outside of the range below:
# x: (-2.5, 1.84)
# y: (-1.61, 1.3)
# z: (0.05, 1.18)

import math as _bl_math
_obj = bpy.data.objects.get('blue_couch')
if _obj is not None:
    _obj.location = (0.12000000000000004, 0.11000000000000004, -0.08)
_obj = bpy.data.objects.get('red_couch')
if _obj is not None:
    _obj.location = (0.12000000000000004, 0.25, 0.0)

