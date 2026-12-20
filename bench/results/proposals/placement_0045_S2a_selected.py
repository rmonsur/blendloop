import bpy


blue_couch = bpy.data.objects['blue_couch']
red_couch = bpy.data.objects['red_couch']
yellow_couch = bpy.data.objects['yellow_couch']
blue_pillow = bpy.data.objects['blue_pillow']
white_pillow = bpy.data.objects['white_pillow']


# These are the current locations of the movable objects
blue_couch.location = (-1.82253, 1.036965, 0.49324)
red_couch.location = (0.4163, 1.33517, 0.789324)
yellow_couch.location = (-0.28651, -1.63873, 0.39324)
blue_pillow.location = (1.21218, 1.0372, 1.042606)
white_pillow.location = (1.14637, 0.923878, -0.255071)

# Do not move any objects outside of the range below:
# x: (-2.5, 1.84)
# y: (-1.61, 1.3)
# z: (0.05, 1.18)

import math as _bl_math
_obj = bpy.data.objects.get('blue_pillow')
if _obj is not None:
    _obj.scale = (0.35, 0.35, 0.35)

