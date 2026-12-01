"""Build the original Walkies sets, characters, and animated shots in Blender."""

import argparse
import json
import math
import random
import sys
from pathlib import Path

import bpy
from mathutils import Vector

parser = argparse.ArgumentParser()
parser.add_argument("cues", type=Path)
parser.add_argument("frames", type=Path)
parser.add_argument("shot")
parser.add_argument("first", type=int)
parser.add_argument("last", type=int)
parser.add_argument("width", type=int)
parser.add_argument("height", type=int)
parser.add_argument("--engine", choices=["eevee", "cycles"], default="eevee")
args = parser.parse_args(sys.argv[sys.argv.index("--") + 1 :])
cue_file = json.loads(args.cues.read_text(encoding="utf-8"))
rng = random.Random(17)
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene


def rgb(hex_code):
    return tuple((int(hex_code[i : i + 2], 16) / 255) ** 2.2 for i in (0, 2, 4))


def material(name, color, roughness=0.48, bump=0, metal=0, emission=0):
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = (*rgb(color), 1)
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    shader = nodes.get("Principled BSDF")
    shader.inputs["Base Color"].default_value = mat.diffuse_color
    shader.inputs["Roughness"].default_value = roughness
    shader.inputs["Metallic"].default_value = metal
    if emission:
        shader.inputs["Emission Color"].default_value = mat.diffuse_color
        shader.inputs["Emission Strength"].default_value = emission
    if bump:
        noise = nodes.new("ShaderNodeTexNoise")
        noise.inputs["Scale"].default_value = 42 if bump < 0.12 else 8
        noise.inputs["Detail"].default_value = 3
        rough = nodes.new("ShaderNodeBump")
        rough.inputs["Strength"].default_value = bump
        rough.inputs["Distance"].default_value = 0.035
        links.new(noise.outputs["Fac"], rough.inputs["Height"])
        links.new(rough.outputs["Normal"], shader.inputs["Normal"])
    return mat


def finish(obj, mat, name, parent=None):
    obj.name = name
    if parent:
        obj.parent = parent
    if mat:
        obj.data.materials.append(mat)
    return obj


def ball(name, loc, size, mat, parent=None, segments=24):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=segments, ring_count=16, location=loc)
    obj = finish(bpy.context.object, mat, name, parent)
    obj.scale = size
    for face in obj.data.polygons:
        face.use_smooth = True
    return obj


def box(name, loc, size, mat, bevel=0.035, parent=None):
    bpy.ops.mesh.primitive_cube_add(size=1, location=loc)
    obj = finish(bpy.context.object, mat, name, parent)
    obj.scale = size
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    if bevel:
        edge = obj.modifiers.new("Rounded edges", "BEVEL")
        edge.width = bevel
        edge.segments = 3
        obj.modifiers.new("Weighted normals", "WEIGHTED_NORMAL")
    return obj


def empty(name, position=(0, 0, 0), parent=None):
    obj = bpy.data.objects.new(name, None)
    scene.collection.objects.link(obj)
    obj.parent = parent
    obj.location = position
    return obj


def curve(name, points, radius, mat, parent=None, cyclic=False):
    data = bpy.data.curves.new(name, "CURVE")
    data.dimensions = "3D"
    data.resolution_u = 14
    data.bevel_depth = radius
    data.bevel_resolution = 3
    path = data.splines.new("BEZIER")
    path.bezier_points.add(len(points) - 1)
    for point, pos in zip(path.bezier_points, points, strict=True):
        point.co = pos
        point.handle_left_type = point.handle_right_type = "AUTO"
    path.use_cyclic_u = cyclic
    obj = bpy.data.objects.new(name, data)
    scene.collection.objects.link(obj)
    return finish(obj, mat, name, parent)


def ear(name, x, mat, parent, inset=False):
    sign = -1 if x < 0 else 1
    y = -0.21 if inset else -0.08
    scale = 0.72 if inset else 1
    coords = [
        (x + sign * u * scale, y, 0.38 + z * scale)
        for u, z in ((-0.18, -0.07), (0.17, -0.05), (0.25, 0.53))
    ]
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(coords, [], [(0, 1, 2)])
    obj = bpy.data.objects.new(name, mesh)
    scene.collection.objects.link(obj)
    finish(obj, mat, name, parent)
    solid = obj.modifiers.new("Ear volume", "SOLIDIFY")
    solid.thickness = 0.032 if inset else 0.14
    bevel = obj.modifiers.new("Soft contour", "BEVEL")
    bevel.width = 0.04 if inset else 0.087
    bevel.segments = 5
    obj.modifiers.new("Weighted normals", "WEIGHTED_NORMAL")
    return obj


cream = material("Warm cream plush", "f5d7a6", 0.6, 0.08)
caramel = material("Pip caramel plush", "af674a", 0.68, 0.16)
dark_fur = material("Pip deep cinnamon", "733c34", 0.62, 0.08)
orange = material("Miso marmalade plush", "e39a47", 0.66, 0.14)
tabby = material("Miso tabby stripes", "a35a32", 0.6, 0.09)
pink = material("Ear blush", "db927d", 0.58, 0.08)
dark = material("Nose and pupils", "292034", 0.21)
mouth_mat = material("Mouth shadow", "52293b", 0.54)
tongue = material("Tongue", "dd8b88", 0.42)
white = material("Soft ivory eye white", "fff0dc", 0.22)
iris_dog = material("Pip amber irises", "653725", 0.24)
iris_cat = material("Miso jade irises", "647f4b", 0.26)
eye_light = material("Eye catchlight", "ffffff", 0.22, emission=0.16)
teal = material("Woven teal collar", "3b8e88", 0.5, 0.13)
gold = material("Brass", "d5a25f", 0.31, metal=0.7)


def animal(name, x, cat):
    fur = orange if cat else caramel
    body = empty(name, (x, 0, 0))
    ball("Haunches", (0, 0.07, 0.53), (0.53, 0.45, 0.53), fur, body)
    ball("Chest bib", (0, -0.322, 0.56), (0.345, 0.20, 0.40), cream, body)
    for sign in (-1, 1):
        ball("Front leg", (sign * 0.265, -0.24, 0.255), (0.146, 0.18, 0.23), fur, body)
        ball(
            "Soft paw",
            (sign * 0.272, -0.37, 0.105),
            (0.20, 0.235, 0.109),
            cream if cat else fur,
            body,
        )
        for j in (-1, 0, 1):
            ball(
                "Toe crease",
                (sign * 0.272 + j * 0.054, -0.567, 0.13),
                (0.009, 0.019, 0.016),
                tabby if cat else dark_fur,
                body,
                12,
            )
    tail = empty("Tail pivot", ((0.42 if cat else -0.41), 0.18, 0.20), body)
    sign = 1 if cat else -1
    curve(
        "Curled tail",
        [
            (0, 0, 0),
            (sign * 0.36, 0.03, 0),
            (sign * 0.64, 0.02, 0.23),
            (sign * 0.58, -0.03, 0.48),
        ],
        0.115 if cat else 0.083,
        fur,
        tail,
    )
    ball("Collar", (0, -0.03, 0.835), (0.39, 0.36, 0.073), teal, body)
    ball("Brass tag", (0.11, -0.376, 0.781), (0.073, 0.019, 0.081), gold, body)
    head = empty("Head pivot", (0, -0.044, 1.23), body)
    ball("Head plush", (0, 0, 0), (0.555, 0.445, 0.452), fur, head, 32)
    if cat:
        for sign in (-1, 1):
            ear("Cat ear", sign * 0.29, tabby, head)
            ear("Cat ear inside", sign * 0.30, pink, head, True)
        for pos in (-0.15, 0, 0.15):
            curve(
                "Forehead stripe",
                [
                    (pos, -0.285, 0.329),
                    (pos * 0.84, -0.37, 0.233),
                    (pos * 0.65, -0.402, 0.185),
                ],
                0.022 if pos else 0.032,
                tabby,
                head,
            )
        for sign in (-1, 1):
            for drop in (0, -0.085):
                curve(
                    "Tabby cheek stripe",
                    [
                        (sign * 0.51, -0.14, 0.06 + drop),
                        (sign * 0.493, -0.237, 0.052 + drop),
                        (sign * 0.43, -0.314, 0.044 + drop),
                    ],
                    0.016,
                    tabby,
                    head,
                )
    else:
        for sign in (-1, 1):
            outer = ball(
                "Floppy ear",
                (sign * 0.49, -0.038, 0.19),
                (0.205, 0.171, 0.343),
                dark_fur,
                head,
            )
            outer.rotation_euler.y = sign * 0.40
            inner = ball(
                "Soft ear inset",
                (sign * 0.526, -0.169, 0.225),
                (0.123, 0.065, 0.224),
                pink,
                head,
            )
            inner.rotation_euler.y = sign * 0.38
        ball("Eye patch", (-0.22, -0.320, 0.034), (0.254, 0.096, 0.234), dark_fur, head)
        ball(
            "Forehead blaze", (0.018, -0.344, 0.227), (0.115, 0.074, 0.186), cream, head
        )
    eyes = []
    brows = []
    for sign in (-1, 1):
        pivot = empty("Eye expression pivot", (sign * 0.222, -0.406, 0.094), head)
        ball(
            "Eye sclera",
            (0, 0, 0),
            (0.111, 0.059, 0.128 if not cat else 0.093),
            white,
            pivot,
        )
        gaze = empty("Iris gaze", (0, -0.052, 0), pivot)
        ball(
            "Iris",
            (0, 0, 0),
            (0.056, 0.018, 0.081 if not cat else 0.067),
            iris_cat if cat else iris_dog,
            gaze,
        )
        ball(
            "Pupil", (0, -0.015, 0), (0.024 if cat else 0.030, 0.008, 0.054), dark, gaze
        )
        ball(
            "Main glint",
            (-0.017, -0.021, 0.027),
            (0.012, 0.004, 0.014),
            eye_light,
            gaze,
            12,
        )
        ball(
            "Secondary glint",
            (0.012, -0.022, -0.016),
            (0.007, 0.003, 0.007),
            eye_light,
            gaze,
            12,
        )
        eyes.append((pivot, gaze))
        brow = empty("Brow pivot", (sign * 0.224, -0.422, 0.225), head)
        curve(
            "Brow",
            [(-0.075, 0.008, -0.008), (0, -0.019, 0.018), (0.075, 0.008, -0.008)],
            0.021,
            tabby if cat else dark_fur,
            brow,
        )
        brows.append(brow)
    for sign in (-1, 1):
        ball(
            "Cheek pad",
            (sign * 0.125, -0.399, -0.14),
            (0.216, 0.175, 0.176),
            cream,
            head,
        )
    jaw = empty("Jaw", (0, -0.393, -0.202), head)
    ball("Lower muzzle", (0, -0.045, -0.077), (0.210, 0.129, 0.102), cream, jaw)
    opening = ball("Mouth", (0, -0.172, -0.054), (0.114, 0.022, 0.034), mouth_mat, jaw)
    small_tongue = ball(
        "Tongue", (0.004, -0.193, -0.077), (0.053, 0.008, 0.015), tongue, jaw
    )
    ball(
        "Nose",
        (0, -0.554, -0.079),
        (0.101 if cat else 0.145, 0.069, 0.061),
        mouth_mat if cat else dark,
        head,
    )
    ball(
        "Nose highlight",
        (-0.026, -0.613, -0.056),
        (0.040, 0.006, 0.013),
        pink if cat else iris_dog,
        head,
        12,
    )
    for sign in (-1, 1):
        for i in range(3):
            if cat:
                curve(
                    "Whisker",
                    [
                        (sign * 0.18, -0.546, -0.135 - i * 0.034),
                        (sign * 0.355, -0.581, -0.112 - i * 0.041),
                        (sign * (0.64 - i * 0.033), -0.501, -0.045 - i * 0.102),
                    ],
                    0.004,
                    cream,
                    head,
                )
            else:
                ball(
                    "Muzzle dot",
                    (
                        sign * (0.159 + i * 0.028),
                        -0.555 + i * 0.011,
                        -0.132 - i * 0.022,
                    ),
                    (0.012, 0.004, 0.012),
                    dark_fur,
                    head,
                    12,
                )
    return {
        "body": body,
        "head": head,
        "eyes": eyes,
        "brows": brows,
        "tail": tail,
        "jaw": jaw,
        "opening": opening,
        "tongue": small_tongue,
    }


wood = material("Walnut ledge", "593746", 0.37, 0.14)
wall = material("Midnight plaster", "363143", 0.72, 0.16)
frame_mat = material("Mahogany frame", "362436", 0.35, 0.10)
blue = material("Blue hour city", "1b3b68", 0.66, emission=0.22)
soft_blue = material("City silhouettes", "274464", 0.6, emission=0.17)
window_gold = material("Lit windows", "f8ae5e", 0.6, emission=2.1)
window_blue = material("Lit blue windows", "70bfc9", 0.6, emission=1.6)
shade = material("Lampshade silk", "e6a671", 0.44, 0.12, emission=0.7)
metal = material("Treadmill enamel", "354052", 0.32, metal=0.30)
belt = material("Treadmill belt", "212035", 0.74, 0.18)
green = material("Jade ceramic", "468888", 0.29)
leaf = material("Leaves", "4b7960", 0.45)
rug = material("Pip leash", "ac505b", 0.58, 0.12)
moon = material("Moon", "bce7e9", 0.53, emission=2.0)
rain = material("Rain in window", "81a6c0", 0.32, emission=0.42)
lamp = empty("Lamp")
gym = args.shot == "treadmill"
actor = None
rain_streaks = []

if not gym:
    box("Walnut windowsill", (0, -0.07, -0.133), (7.2, 3.94, 0.25), wood, 0.065)
    box("Ledge trim", (0, -1.75, -0.184), (7.2, 0.093, 0.189), frame_mat, 0.03)
    box("Wall above window", (0, 1.22, 3.52), (8, 0.25, 0.46), wall)
    for sign in (-1, 1):
        box("Wall beside window", (sign * 3.27, 1.23, 1.62), (1.23, 0.25, 3.75), wall)
    box("Room sill", (0, 1.22, 0.07), (6.1, 0.45, 0.2), frame_mat)
    for x in (-2.73, 0, 2.73):
        box("Window upright", (x, 1.28, 1.72), (0.105, 0.15, 3.3), frame_mat)
    for z in (0.25, 1.42, 3.27):
        box("Window rail", (0, 1.28, z), (5.55, 0.17, 0.10), frame_mat)
    box("Night sky", (0, 8.8, 4.0), (24, 0.13, 10), blue, 0)
    ball("Moon", (4.55, 8.58, 5.05), (0.47, 0.075, 0.47), moon, segments=32)
    for i in range(22):
        x = -10 + i * 0.94
        y = 5.8 + rng.uniform(-0.85, 1.5)
        h = rng.uniform(0.8, 3.35)
        w = rng.uniform(0.50, 0.83)
        bottom = -0.39
        box(
            "Apartment tower",
            (x, y, bottom + h / 2),
            (w, 0.4, h),
            soft_blue if i % 3 else frame_mat,
            0.015,
        )
        for ix in range(3):
            for iz in range(int(h / 0.29)):
                if rng.random() > 0.43:
                    box(
                        "Window glint",
                        (
                            x + (ix - 1) * w * 0.235,
                            y - 0.205,
                            bottom + 0.16 + iz * 0.29,
                        ),
                        (0.10, 0.017, 0.11),
                        window_gold if rng.random() > 0.58 else window_blue,
                        0.005,
                    )
    for i in range(32):
        x, z = rng.uniform(-2.62, 2.62), rng.uniform(0.35, 3.13)
        streak = curve(
            "Rain streak", [(x, 1.33, z), (x - 0.038, 1.33, z + 0.12)], 0.005, rain
        )
        rain_streaks.append(streak)
    box("Lamp foot", (-2.34, -0.10, 0.045), (0.58, 0.40, 0.09), gold, 0.045, lamp)
    curve(
        "Lamp stand",
        [(-2.39, -0.07, 0.07), (-2.39, -0.07, 0.75), (-2.25, -0.07, 1.24)],
        0.035,
        gold,
        lamp,
    )
    bpy.ops.mesh.primitive_cone_add(
        vertices=48,
        radius1=0.42,
        radius2=0.23,
        depth=0.45,
        location=(-2.25, -0.07, 1.51),
    )
    finish(bpy.context.object, shade, "Soft silk lampshade", lamp)
    for polygon in bpy.context.object.data.polygons:
        polygon.use_smooth = True
    ball("Glowing lower rim", (-2.25, -0.07, 1.29), (0.398, 0.398, 0.016), shade, lamp)
    box("Plant pot", (2.29, 0.04, 0.18), (0.44, 0.41, 0.35), green, 0.09)
    for i in range(6):
        x = 2.28 + math.sin(i * 2.3) * 0.32
        z = 0.53 + i * 0.065
        curve(
            "Plant stem",
            [(2.28, 0.035, 0.29), ((x + 2.28) / 2, 0.042, z - 0.17), (x, 0.042, z)],
            0.011,
            leaf,
        )
        petal = ball("Leaf", (x, 0.007, z), (0.068, 0.031, 0.148), leaf)
        petal.rotation_euler.y = math.sin(i * 2.31) * 0.91
    ball("Mug", (1.91, -0.79, 0.123), (0.095, 0.096, 0.123), green)
    curve(
        "Mug handle",
        [
            (1.996, -0.79, 0.18),
            (2.075, -0.79, 0.17),
            (2.077, -0.79, 0.095),
            (1.998, -0.79, 0.085),
        ],
        0.015,
        green,
    )
    curve(
        "Leash coil",
        [
            (-0.52, -1.04, 0.039),
            (-0.30, -1.20, 0.039),
            (0.04, -1.18, 0.040),
            (0.11, -1.03, 0.041),
            (-0.12, -0.978, 0.043),
            (-0.228, -1.08, 0.065),
            (0.05, -1.28, 0.042),
            (0.31, -1.12, 0.036),
            (0.40, -1.015, 0.039),
        ],
        0.024,
        rug,
    )
    box("Leash clasp", (0.405, -1.001, 0.037), (0.12, 0.061, 0.045), gold, 0.018)
    pip = animal("Pip", -0.89, False)
    miso = animal("Miso", 0.89, True)
else:
    box("Gym floor", (0, 0, -0.11), (12, 12, 0.2), wall)
    box("Gym wall", (0, 2.2, 2.2), (9, 0.24, 5), blue)
    for x in (-3, -1.5, 0, 1.5, 3):
        box("High gym window", (x, 2.04, 2.54), (1.2, 0.06, 2.8), soft_blue, 0.22)
        for z in (1.7, 2.34, 2.98):
            box("Window crossbar", (x, 2.005, z), (1.14, 0.06, 0.026), frame_mat)
    box("Treadmill outer deck", (0, 0, 0.17), (4.2, 1.05, 0.36), metal, 0.15)
    box("Treadmill belt", (0, 0, 0.35), (3.77, 0.81, 0.058), belt, 0.04)
    for x in (-1.72, 1.68):
        ball("Treadmill roller", (x, -0.5, 0.17), (0.15, 0.038, 0.10), frame_mat)
    for y in (-0.42, 0.42):
        curve(
            "Treadmill post",
            [(1.51, y, 0.35), (1.74, y, 1.47), (1.43, y, 1.48)],
            0.054,
            metal,
        )
    box("Treadmill console", (1.67, 0, 1.51), (0.29, 1.04, 0.16), frame_mat, 0.045)
    box("Control lights", (1.61, -0.20, 1.589), (0.15, 0.29, 0.019), window_blue, 0.023)
    actor = empty("Human", (0.09, 0, 0.37))
    skin = material("Terracotta skin", "d8a380", 0.52, 0.07)
    shirt = material("Rose running shirt", "bb6660", 0.58, 0.14)
    pants = material("Blue joggers", "48546c", 0.58, 0.12)
    hair = material("Curly auburn hair", "57404a", 0.6, 0.11)
    torso = empty("Torso", (0, 0, 1.03), actor)
    ball("Running shirt", (0, 0, 0.20), (0.28, 0.19, 0.34), shirt, torso)
    ball("Head", (0.05, 0, 0.63), (0.183, 0.151, 0.212), skin, torso)
    ball("Hair", (0.022, 0.035, 0.694), (0.173, 0.148, 0.163), hair, torso)
    ball("Nose", (0.221, -0.022, 0.629), (0.058, 0.042, 0.047), skin, torso)
    ball("Eye", (0.154, -0.109, 0.656), (0.025, 0.018, 0.023), dark, torso, 12)
    legs = []
    arms = []
    for sign in (-1, 1):
        leg = empty("Thigh", (0, sign * 0.105, 0.94), actor)
        ball("Thigh mesh", (0, 0, -0.253), (0.109, 0.095, 0.345), pants, leg)
        shin = empty("Shin", (0, 0, -0.48), leg)
        ball("Shin mesh", (0, 0, -0.19), (0.084, 0.076, 0.26), pants, shin)
        ball("Shoe", (0.101, 0, -0.425), (0.19, 0.092, 0.067), cream, shin)
        legs.append((leg, shin))
        arm = empty("Arm", (0.01, sign * 0.206, 0.38), torso)
        ball("Upper arm", (0, 0, -0.13), (0.067, 0.061, 0.19), skin, arm)
        forearm = empty("Forearm", (0, 0, -0.26), arm)
        ball("Forearm mesh", (0.14, 0, -0.023), (0.184, 0.057, 0.058), skin, forearm)
        arms.append(arm)


def aim(obj, point):
    obj.rotation_euler = (
        (Vector(point) - obj.location).to_track_quat("-Z", "Y").to_euler()
    )


def area(name, loc, target, watts, color, size):
    data = bpy.data.lights.new(name, "AREA")
    data.energy = watts
    data.color = rgb(color)
    data.shape = "DISK"
    data.size = size
    obj = bpy.data.objects.new(name, data)
    scene.collection.objects.link(obj)
    obj.location = loc
    aim(obj, target)


scene.world = bpy.data.worlds.new("Soft ambient room")
scene.world.use_nodes = True
scene.world.node_tree.nodes["Background"].inputs["Color"].default_value = (
    *rgb("77738f"),
    1,
)
scene.world.node_tree.nodes["Background"].inputs["Strength"].default_value = 0.32
area("Warm key", (-3.3, -3.8, 4.6), (-0.25, 0, 1.0), 685, "ffdaa9", 3.2)
area("Window rim", (1.45, 1.0, 3.55), (0, -0.6, 1.05), 1080, "a0cfff", 3.0)
area("Soft front fill", (3.8, -3.1, 3.3), (0, -0.2, 1.02), 185, "cdddff", 4.0)
area("Top catchlight", (-0.65, -1.6, 4.4), (0, 0, 1), 210, "ffeae5", 1.7)
data = bpy.data.cameras.new("Cinema camera")
cam = bpy.data.objects.new("Cinema camera", data)
scene.collection.objects.link(cam)
scene.camera = cam
data.dof.use_dof = True
data.dof.aperture_fstop = 2.8 if not gym else 5.6
focus = empty("Focus")


def eased(x):
    x = max(0, min(1, x))
    return x * x * (3 - 2 * x)


def pulse(t, a, b, edge=0.3):
    return eased((t - a) / edge) * eased((b - t) / edge)


VISEME_SHAPES = {
    "closed": (0.108, 0.004, 0.05),
    "narrow": (0.106, 0.028, 0.34),
    "wide": (0.142, 0.045, 0.52),
    "round": (0.072, 0.067, 0.68),
    "open": (0.112, 0.087, 1.0),
}


def mouth(t, name):
    for cue in cue_file["dialogue"]:
        if cue["character"] == name and cue["start"] <= t < cue["end"]:
            samples = cue.get("mouth", [])
            at = (t - cue["start"]) * cue_file["fps"]
            low = int(at)
            energy = samples[low] if low < len(samples) else 0
            first, last = cue["viseme_range"]
            keys = cue["visemes"]
            if not keys:
                return energy, VISEME_SHAPES["open"]
            if first <= at <= last and last > first:
                position = (at - first) / (last - first) * (len(keys) - 1)
                index = int(position)
                blend = eased(position - index)
                a = VISEME_SHAPES[keys[index]]
                b = VISEME_SHAPES[keys[min(index + 1, len(keys) - 1)]]
                return energy, tuple(x + (y - x) * blend for x, y in zip(a, b))
    return 0, VISEME_SHAPES["closed"]


def pose(ch, t, name):
    cat = name == "miso"
    down = pulse(t, 13.89, 15.53, 0.46) if not cat else 0
    query = pulse(t, 4.25, 6.99, 0.42) if not cat else 0
    reaction = pulse(t, 15.30, 19.82, 0.62)
    energy, (width, height, jaw) = mouth(t, name)
    speech = energy * jaw
    ch["body"].location.z = 0.011 * math.sin(t * 3.7)
    ch["head"].rotation_euler = (
        -down * 0.18 + speech * 0.014,
        (-0.11 * query if not cat else 0.06 * reaction),
        (-0.27 if cat else 0.23)
        + 0.061 * math.sin(t * 2)
        + (0.127 if cat else 0.102) * reaction,
    )
    ch["tail"].rotation_euler.y = math.sin(t * 4.7) * (0.063 if cat else 0.12) + (
        0.25 * pulse(t, 6.88, 8.4) if cat else 0
    )
    keys = [2.2, 6.55, 14.72, 19.08] if cat else [0.67, 3.57, 7.55, 14.11, 18.99]
    shut = max(
        max(0, 1 - abs(t - key) / (0.42 if cat and key > 19 else 0.15)) for key in keys
    )
    for eye, gaze in ch["eyes"]:
        eye.scale.z = max(
            0.09,
            (0.69 if cat else 1) * (1 - shut * 0.95) + (0.12 * query if not cat else 0),
        )
        gaze.location.x = (-0.022 if cat else 0.027) + 0.011 * math.sin(t * 3 + 1)
        gaze.location.z = down * -0.052
    for index, brow in enumerate(ch["brows"]):
        brow.location.z = (
            0.22 + 0.045 * query + 0.064 * reaction * (1 if index == 0 else 0.3)
        )
        brow.rotation_euler.y = ((-1) ** index) * (0.08 + 0.24 * query)
    ch["jaw"].rotation_euler.x = -0.15 * speech
    ch["jaw"].location.z = -0.201 - 0.045 * speech
    ch["opening"].scale.x = 0.108 + (width - 0.108) * energy
    ch["opening"].scale.z = 0.011 + height * energy
    ch["tongue"].hide_render = speech < 0.30


def update(frame):
    t = frame / cue_file["fps"]
    if gym:
        phase = t * math.tau / 0.88
        for i, (leg, shin) in enumerate(legs):
            a = phase + i * math.pi
            leg.rotation_euler.y = 0.43 * math.sin(a)
            shin.rotation_euler.y = -0.45 * max(0, math.cos(a))
            arms[i].rotation_euler.y = -0.32 * math.sin(a)
        torso.location.z = 1.03 + 0.035 * math.sin(phase * 2)
        cam.location = (-1.9, -6.65, 2.34)
        target = (0.1, 0, 1.28)
        data.lens = 44
    else:
        for index, streak in enumerate(rain_streaks):
            streak.location.z = 0.30 - (t * 0.37 + index * 0.041) % 0.52
        pose(pip, t, "pip")
        pose(miso, t, "miso")
        if args.shot == "reaction":
            p = eased((t - 13.88) / 6.12)
            cam.location = (-0.44, -5.95 + p * 0.41, 1.94)
            target = (-0.13, -0.21, 1.02)
            data.lens = 45
        elif args.shot == "exchange":
            cam.location = (1.35, -6.45, 2.07)
            target = (0.12, 0, 0.93)
            data.lens = 51
        else:
            cam.location = (-0.15, -7.25 + 0.13 * eased(t / 4.6), 2.18)
            target = (0, 0, 0.94)
            data.lens = 44
    aim(cam, target)
    focus.location = target
    data.dof.focus_object = focus


if args.engine == "eevee":
    scene.render.engine = "BLENDER_EEVEE_NEXT"
    scene.eevee.taa_render_samples = 12 if args.width >= 1280 else 8
else:
    scene.render.engine = "CYCLES"
    preferences = bpy.context.preferences.addons["cycles"].preferences
    preferences.compute_device_type = "CUDA"
    preferences.refresh_devices()
    devices = [device for device in preferences.devices if device.type == "CUDA"]
    if not devices:
        raise RuntimeError("Cycles CUDA requires a visible NVIDIA GPU")
    for device in preferences.devices:
        device.use = device in devices
    scene.cycles.device = "GPU"
    scene.cycles.samples = 12 if args.width >= 1280 else 8
    scene.cycles.use_denoising = True
    scene.cycles.max_bounces = 4
    scene.cycles.diffuse_bounces = 2
    scene.cycles.glossy_bounces = 2
    scene.render.use_persistent_data = True
scene.render.resolution_x = args.width
scene.render.resolution_y = args.height
scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = "PNG"
scene.render.image_settings.color_mode = "RGB"
scene.render.image_settings.compression = 14
scene.view_settings.view_transform = "AgX"
scene.view_settings.exposure = cue_file.get("shot", {}).get("exposure", 0.25)
scene.render.threads_mode = "FIXED"
scene.render.threads = 4


def pose_frame(_scene):
    update(_scene.frame_current)


scene.frame_start = args.first
scene.frame_end = args.last
bpy.app.handlers.frame_change_pre.append(pose_frame)
scene.render.filepath = str(args.frames) + "/"
scene.frame_set(args.first)
if args.first == args.last:
    scene.render.filepath = str(args.frames / f"{args.first:04d}.png")
    bpy.ops.render.render(write_still=True)
else:
    bpy.ops.render.render(animation=True)
