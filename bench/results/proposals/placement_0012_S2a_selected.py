import bpy
import math
import numpy as np

# a set of helper functions that you can use
# 1) move_to: move the object to location
# 2) move_by: move the object by the vector of change

# DO NOT SURPASS the range for the x, y, z coordinates of all objects:
# x: (-1.5, 1.5)
# y: (-1.8, 1.8)
# z: (0, 2)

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
basket = bpy.data.objects['Basket']
soccer_ball = bpy.data.objects['Soccer Ball']

basket.location = (0.0, 0.0, 0.0)
soccer_ball.location = (0.38, -0.95, 0)

# DO NOT SURPASS the range for the x, y, z coordinates of all objects:
# x: (-1.5, 1.5)
# y: (-1.8, 1.8)
# z: (0, 2)

import math as _bl_math
_obj = bpy.data.objects.get('Soccer Ball')
if _obj is not None:
    _obj.location = (-0.05, 0.05, 0.21)
_obj = bpy.data.objects.get('Basket')
if _obj is not None:
    _obj.location = (0.0, 0.0, -0.05)

