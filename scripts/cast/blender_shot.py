"""Blender side of render_3d_shot.py: one animated shot of a rigged CC0 character on a transparent background.

Run by render_3d_shot.py as:  blender -b <character.blend> --python blender_shot.py -- <json settings>
Settings: textures (folder), action, kind (wide|medium|close_up|side), seconds, fps, width, height, out (folder),
turn (degrees the character faces from the camera; + = toward image-left), engine.
Frames are written as RGBA PNGs (film_transparent) so the caller composites them over any background.
"""
import json
import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector

settings = json.loads(sys.argv[sys.argv.index("--") + 1])
scene = bpy.context.scene

# Textures sit in a sibling folder in Quaternius packs; relink by file name.
textures = Path(settings["textures"])
for image in bpy.data.images:
    name = Path(image.filepath.replace("\\", "/")).name
    if name and (textures / name).is_file():
        image.filepath = str(textures / name)
        image.reload()

armature = next(obj for obj in bpy.data.objects if obj.type == "ARMATURE")
action = bpy.data.actions.get(settings["action"])
if action is None:
    raise SystemExit(f"No action {settings['action']}; have {[a.name for a in bpy.data.actions]}")
armature.animation_data_create()
armature.animation_data.action = action
armature.rotation_euler[2] += math.radians(settings.get("turn", 0))

fps = settings["fps"]
frames = round(settings["seconds"] * fps)
start, end = (round(value) for value in action.frame_range)
loop = max(1, end - start)
scene.render.fps = fps
scene.frame_start, scene.frame_end = 1, frames
# Loop the action over the shot by driving the frame through an NLA strip repeated as needed.
armature.animation_data.action = None
track = armature.animation_data.nla_tracks.new()
strip = track.strips.new(action.name, 1, action)
strip.repeat = max(1.0, frames / loop + 1)

# Bounds of the visible meshes at rest (world space) frame the camera.
meshes = [obj for obj in bpy.data.objects if obj.type == "MESH" and obj.visible_get() and max(obj.dimensions) > 0]
corners = [obj.matrix_world @ Vector(corner) for obj in meshes for corner in obj.bound_box]
low = Vector((min(c.x for c in corners), min(c.y for c in corners), min(c.z for c in corners)))
high = Vector((max(c.x for c in corners), max(c.y for c in corners), max(c.z for c in corners)))
height = high.z - low.z
centre = (low + high) / 2

camera_data = bpy.data.cameras.new("ShotCamera")
camera_data.lens = 50
camera = bpy.data.objects.new("ShotCamera", camera_data)
scene.collection.objects.link(camera)
scene.camera = camera
aspect = settings["height"] / settings["width"]
kind = settings["kind"]
# (share of the body height in frame, target z as a share of the height, camera azimuth in degrees)
framing = {"wide": (1.35, 0.5, 0), "medium": (0.75, 0.68, 0), "close_up": (0.42, 0.84, 0),
           "side": (1.2, 0.52, 90)}[kind]
visible, target_share, azimuth = framing
target = Vector((centre.x, centre.y, low.z + height * target_share))
head = next((bone for bone in armature.pose.bones if bone.name.lower() in ("head", "head.x", "mixamorig:head")), None)
if head is not None and kind == "close_up":  # stylised heads are big: frame on the head bone, not body height
    head_z = (armature.matrix_world @ head.head).z
    neck_to_top = high.z - head_z if high.z > head_z else height * 0.25
    target = Vector((centre.x, centre.y, head_z + neck_to_top * 0.35))
    visible = neck_to_top * 2.6 / height
# Sensor fit AUTO: the sensor spans the longer side, so the vertical field of view shrinks only on landscape.
vertical_fov = 2 * math.atan(camera_data.sensor_width * min(1.0, aspect) / 2 / camera_data.lens)
distance = (height * visible / 2) / math.tan(vertical_fov / 2)
# Quaternius characters face -Y; the camera sits in front of them (or to the side).
angle = math.radians(azimuth)
camera.location = target + Vector((distance * math.sin(angle), -distance * math.cos(angle), height * 0.04))
camera.rotation_euler = (target - camera.location).to_track_quat("-Z", "Y").to_euler()

world = scene.world or bpy.data.worlds.new("World")
scene.world = world
world.use_nodes = True
world.node_tree.nodes["Background"].inputs[0].default_value = (0.8, 0.82, 0.86, 1)
world.node_tree.nodes["Background"].inputs[1].default_value = 0.6
for name, energy, rotation in (("Key", 3.0, (50, 0, -35)), ("Fill", 1.0, (60, 0, 50)), ("Rim", 2.0, (40, 0, 170))):
    light = bpy.data.objects.new(name, bpy.data.lights.new(name, "SUN"))
    light.data.energy = energy
    light.rotation_euler = tuple(math.radians(value) for value in rotation)
    scene.collection.objects.link(light)

scene.render.engine = settings.get("engine", "BLENDER_EEVEE_NEXT")
scene.render.film_transparent = True
scene.render.resolution_x, scene.render.resolution_y = settings["width"], settings["height"]
scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = "PNG"
scene.render.image_settings.color_mode = "RGBA"
scene.render.filepath = str(Path(settings["out"]) / "frame_")
bpy.ops.render.render(animation=True)
print("SHOT_DONE", json.dumps({"frames": frames, "height_m": round(height, 3), "distance_m": round(distance, 3)}))
