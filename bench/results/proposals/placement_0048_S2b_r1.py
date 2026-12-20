import bpy


blue_couch = bpy.data.objects['blue_couch']
red_couch = bpy.data.objects['red_couch']
yellow_couch = bpy.data.objects['yellow_couch']
blue_pillow = bpy.data.objects['blue_pillow']
white_pillow = bpy.data.objects['white_pillow']


# These are the current locations of the movable objects
blue_couch.location = (-1.02253, 1.036965, 0.49324)
red_couch.location = (1.4163, 1.33517, 0.189324)
yellow_couch.location = (-1.28651, -1.63873, 0.89324)
blue_pillow.location = (2.81218, 1.6372, -0.7542606)
white_pillow.location = (1.14637, 0.923878, -0.255071)

# Do not move any objects outside of the range below:
# x: (-2.5, 3.00)
# y: (-1.61, 1.3)
# z: (0.05, 1.18)









