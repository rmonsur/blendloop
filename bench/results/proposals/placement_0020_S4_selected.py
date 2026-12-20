import bpy
import math
import numpy as np

# DO NOT SURPASS the range for the x, y, z coordinates of all objects:
# x: (0.5 , 5.5)
# y: (3.5,7)
# z: (0, 2.5)

# a set of helper functions that you can use
# 1) get bounding boxes
# 2) get locations 
# 3) calculate xyz coordinate using xyz coordinate/bounding box of another object.
# 4) get distance + direction along one axis between bounding box of 1 object and bounding box of another
# 5) move up/down/sidetoside (delta x,y,z)
# 6) rotate degrees around z
# 7) move_to: move the object to location
# 8) move_by: move the object by the vector of change

def get_bounding_box(object):
    """
    Get the bounding box for the object
    Returns a dict with keys:
        "minpoint" for the minimum xyz point as numpy array
        "maxpoint" for the minimum xyz point as numpy array
    """
    print('20: ', type(object.data))
    vertices = np.array([(object.matrix_world @ v.co).to_tuple() for v in object.data.vertices])
    # vertices = np.array([v.co.to_tuple() for v in object.data.vertices])
    min_point = np.min(vertices, axis=0)
    max_point = np.max(vertices, axis=0)
    return {"minpoint": min_point, 
            "maxpoint": max_point}
        
def get_bounding_box_center(object):
    print(object.data)
    bounding_box = get_bounding_box(object)
    return 0.5*bounding_box["minpoint"] + 0.5*bounding_box["maxpoint"]

def get_bounding_box_top(object):
    """
    Get the bounding box for the top of the object
    Returns a dict with keys:
        "minpoint" for the minimum xyz point as numpy array
        "maxpoint" for the minimum xyz point as numpy array
    """
    print()
    bounding_box = get_bounding_box(object)
    bounding_box["minpoint"][2] = bounding_box["maxpoint"][2]
    return bounding_box

def get_bounding_box_top_center(object):
    """ Get the coordinate for the center of the bounding box of the top of the object.
    Returns: a 3D numpy array.
    """
    bounding_box = get_bounding_box_top(object)
    return 0.5*bounding_box["minpoint"] + 0.5*bounding_box["maxpoint"]

# functions to talk about the top/bottom/left/right/front/back

def bottom_of(obj):
    """ Get the bottom of an object in a 3D vector
    """
    print('56: ', obj.data)
    min_point = get_bounding_box(obj)["minpoint"]
    z_coordinate = min_point[2]
    return np.array([0, 0, z_coordinate])

def top_of(obj):
    """ Get the top of an object in a 3D vector
    """
    max_point = get_bounding_box(obj)["maxpoint"]
    z_coordinate = max_point[2]
    print('top_of: ', np.array([0, 0, z_coordinate]))
    return np.array([0, 0, z_coordinate])

def left_of(obj, otherleft=False):
    """
    get_bounding_box(obj)
    """
    # left on the screen corresponds to positive x axis
    
    if otherleft:
        left_x = get_bounding_box(obj)["minpoint"][0]
    else:
        left_x = get_bounding_box(obj)["maxpoint"][0]
    return np.array([left_x, 0, 0])

def right_of(obj, otherright=False):
    """
    """
    return left_of(obj, otherleft= not otherright)

def front_of_closer_to_camera(obj):
    """ Returns a 3D vector with the y component set to y coordinate closest to camera
    the camera view goes from positive y (closer to camera) to negative y
    """
    return np.array([0, get_bounding_box(obj)["maxpoint"][1], 0])

def back_of_further_from_camera(obj):
    """ Returns a 3D vector with the y component set to y coordinate furthest from camera
    the camera view goes from positive y (closer to camera) to negative y
    """
    return np.array([0, get_bounding_box(obj)["minpoint"][1], 0])
def move_to_side(obj1, obj2, distance, side,  move_along_one_axis=True): 
    """ Move obj1 such that it is `distance` away from the `side` side of obj2 
    Args:
        obj1: object being moved
        obj2: reference object
        distance: obj1 should be moved until it is `distance` units away from obj2
        side: "left", "right", "top", "bottom", "front", "back". These are sides of obj2 that obj1 moves in reference to.
    Returns:
        obj1
    """
    print('109: ', obj1, obj2)
    if not move_along_one_axis:
        obj1 = move_to(obj1, get_bounding_box_center(obj2))
    
    print('side:', side)
    if side == "left":
        diff = vector_diff(right_of(obj1), left_of(obj2), offset=distance)
    elif side == "right":
        diff = vector_diff(left_of(obj1), right_of(obj2), offset=distance)
    elif side == "top":
        print('Before bottom of: ', obj1.data, obj2.data)
        print('top here: ', bottom_of(obj1), top_of(obj2))
        diff = vector_diff(bottom_of(obj1), top_of(obj2), offset=distance)
    elif side == "bottom":
        diff = vector_diff(top_of(obj1), bottom_of(obj2), offset=distance)
    elif side == "front":
        diff = vector_diff(back_of_further_from_camera(obj1), front_of_closer_to_camera(obj2), offset=distance)
    elif side == "back":
        diff = vector_diff(front_of_closer_to_camera(obj1), back_of_further_from_camera(obj2), offset=distance)
    move_by(obj1, diff) 
    return obj1

def move_until_dist_away(obj1, obj2, distance, 
                        axis="z"):
    """ Move an object to some distance from another object along some axis
    Args:
        obj1: object being moved
        obj2: reference object
        distance: obj1 should be moved until it is `distance` units away from obj2
        axis: the axis along which the distance is measured.
    Returns:
        obj1
    """
    assert axis in ("x", "y", "z")
    indexof = {"x":0,  "y":1,  "z": 2}
    obj1_box = get_bounding_box(obj1)
    obj2_box = get_bounding_box(obj2)

    diff1 = obj2_box["maxpoint"] - obj1_box["minpoint"]
    diff2 = obj2_box["minpoint"] - obj1_box["maxpoint"] 
    dist1 = diff1[indexof[axis]]
    dist2 = diff2[indexof[axis]]
    
    if abs(dist1) > abs(dist2):
        dist = dist2
    else:
        dist = dist1
    diff = np.array([0 if axis!="x" else dist,
                     0 if axis!="y" else dist,
                     0 if axis!="z" else dist])

    norm = np.linalg.norm(diff)
    if norm > 0:
        normed_diff = diff/norm
    else:
        normed_diff = diff
    diff = diff - distance*normed_diff
    
    move_by(obj1, diff)
    return obj1    
    
def vector_diff(from_vec, to_vec, offset=0):
    """
    Get the vector going from one point (from_vec) to another (to_vec)
    that goes up until it's `offset` units away from the `to_vec` point.
    """
    # offset is the number of units along 
    diff = to_vec - from_vec 
    norm = np.linalg.norm(diff)
    if norm > 0:
        normed_diff = diff/norm
    else:
        normed_diff = diff
    return diff - offset*normed_diff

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
book = bpy.data.objects['Book']
rack = bpy.data.objects['Rack']

# These are the current locations of the movable objects
book.location = (0.281038, -0.064508, 0.785)
rack.location = (0, 0, 0)

# DO NOT SURPASS the range for the x, y, z coordinates of all objects:
# x: (0.5 , 5.5)
# y: (3.5,7)
# z: (0, 2.5)

import math as _bl_math
_obj = bpy.data.objects.get('Book')
if _obj is not None:
    _obj.location = (0.7, -0.0645, 0.11)
    _obj.rotation_euler = (_bl_math.radians(0.0), _bl_math.radians(0.0), _bl_math.radians(8.225))

