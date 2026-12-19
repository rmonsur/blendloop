"""Baseline scene-state capture/restore for the Blender daemon.

Takes the bpy module as an argument (no top-level bpy import) so the logic
stays testable outside Blender.
"""


def _shape_key_blocks(obj):
    data = getattr(obj, "data", None)
    shape_keys = getattr(data, "shape_keys", None)
    blocks = getattr(shape_keys, "key_blocks", None)
    return blocks if blocks is not None else ()


def _iter_material_sockets(bpy):
    for obj in bpy.data.objects:
        data = getattr(obj, "data", None)
        for material in getattr(data, "materials", ()) or ():
            if material is None or not getattr(material, "use_nodes", False):
                continue
            node_tree = getattr(material, "node_tree", None)
            if node_tree is None:
                continue
            for node in node_tree.nodes:
                for index, socket in enumerate(node.inputs):
                    # Socket names can repeat (Mix/Math nodes); index keeps them distinct.
                    yield (obj.name, material.name, node.name, index), socket


def _format_key(key):
    return ".".join(str(part) for part in key)


def _socket_value(socket):
    value = socket.default_value
    if isinstance(value, int):
        return int(value)
    if isinstance(value, float):
        return float(value)
    return tuple(float(v) for v in value)


def capture_baseline(bpy):
    objects = {}
    lights = {}
    shape_keys = {}
    for obj in bpy.data.objects:
        objects[obj.name] = (tuple(obj.location), tuple(obj.rotation_euler), tuple(obj.scale))
        if obj.type == "LIGHT" and obj.data is not None:
            lights[obj.name] = (tuple(obj.data.color), float(obj.data.energy))
        for block in _shape_key_blocks(obj):
            shape_keys[(obj.name, block.name)] = float(block.value)
    material_inputs = {}
    skipped_sockets = []
    for key, socket in _iter_material_sockets(bpy):
        if not hasattr(socket, "default_value"):
            continue  # shader/vector sockets without a restorable value
        try:
            material_inputs[key] = _socket_value(socket)
        except (TypeError, ValueError) as exc:
            skipped_sockets.append("%s: %s" % (_format_key(key), exc))
    return {
        "objects": objects,
        "lights": lights,
        "shape_keys": shape_keys,
        "material_inputs": material_inputs,
        "skipped_material_sockets": tuple(skipped_sockets),
    }


def restore_baseline(baseline, bpy):
    """Restore baseline state; returns a list of socket restore failures (never raises)."""
    failures = []
    for obj in bpy.data.objects:
        saved = baseline["objects"].get(obj.name)
        if saved is not None:
            obj.location, obj.rotation_euler, obj.scale = saved
        light = baseline["lights"].get(obj.name)
        if light is not None and obj.data is not None:
            obj.data.color, obj.data.energy = light
        for block in _shape_key_blocks(obj):
            value = baseline["shape_keys"].get((obj.name, block.name))
            if value is not None:
                block.value = value
    material_inputs = baseline["material_inputs"]
    for key, socket in _iter_material_sockets(bpy):
        if key not in material_inputs:
            continue
        try:
            socket.default_value = material_inputs[key]
        except (AttributeError, TypeError, ValueError) as exc:
            failures.append("%s: %s" % (_format_key(key), exc))
    return failures
