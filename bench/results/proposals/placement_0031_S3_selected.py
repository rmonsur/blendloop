import bpy
import math
import numpy as np

# a set of helper functions that you can use
# 1) move_to: move the object to location
# 2) move_by: move the object by the vector of change

# DO NOT SURPASS the range for the x, y, z coordinates of all objects:
# x: (-1, 3.4)
# y: (-3,1.5)
# z: (0.5, 4)

def move_to(obj, location):
    """ Set the object location.
    """
    obj.location = location
    bpy.context.view_layer.update()
    return obj
    
def move_by(obj, vector):
    """ Shift the object location by a 3D vector
    """
    obj.location[0] += vector[0]
    obj.location[1] += vector[1]
    obj.location[2] += vector[2]
    bpy.context.view_layer.update()
    return obj

# These are movable objects. 
sofa = bpy.data.objects['sofa']
plant = bpy.data.objects['plant']
painting = bpy.data.objects['painting']
stereo_player = bpy.data.objects['stereo player']
tv = bpy.data.objects['tv']

# These are the current locations of the movable objects
sofa.location = (2.0, -1.5, 1.2) 
plant.location = (1.1842, 1.1830, 0.6878)
painting.location = (-1.4388, -0.7083, 2.4916)
stereo_player.location = (-1.2832, -1.3700, 0.8137)
tv.location = (-0.6470, 0.3830, 1.0870)


# DO NOT SURPASS the range for the x, y, z coordinates of all objects:
# x: (-1, 3.4)
# y: (-3,1.5)
# z: (0.5, 4)

import math as _bl_math
_obj = bpy.data.objects.get('sofa')
if _obj is not None:
    _obj.location = (0.7866666666666668, -1.0533333333333335, 1.346666666666667)
    _obj.rotation_euler = (_bl_math.radians(-8.0), _bl_math.radians(0.0), _bl_math.radians(25.0))

