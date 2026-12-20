import bpy


blue_couch = bpy.data.objects['blue_couch']
red_couch = bpy.data.objects['red_couch']
yellow_couch = bpy.data.objects['yellow_couch']
blue_pillow = bpy.data.objects['blue_pillow']
white_pillow = bpy.data.objects['white_pillow']


# These are the current locations of the movable objects
blue_couch.location = (-1.02253, 1.036965, 0.49324)
red_couch.location = (1.4163, 1.33517, 0.189324)
yellow_couch.location = (-0.8651, -1.63873, 0.29324)
blue_pillow.location = (2.81218, -.80372, -0.7542606)
white_pillow.location = (1.14637, 0.923878, -0.555071)

# Do not move any objects outside of the range below:
# x: (-2.5, 3.00)
# y: (-1.61, 1.3)
# z: (0.05, 1.18)

import math as _bl_math
_obj = bpy.data.objects.get('red_couch')
if _obj is not None:
    _obj.location = (1.1199999999999999, 1.02, 0.2693240064382553)
_obj = bpy.data.objects.get('blue_couch')
if _obj is not None:
    _obj.location = (0.2, 0.2, 0.0)

