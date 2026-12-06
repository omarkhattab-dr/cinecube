import argparse
import json
import math
import os
import sys
import time

import bpy

ap = argparse.ArgumentParser()
ap.add_argument("key", help="One key, or several separated by commas, rendered in sequence in this process")
ap.add_argument("vdb_dir")
ap.add_argument("out_dir")
ap.add_argument("--samples", type=int, default=256)
ap.add_argument("--theta", type=float, default=0.0, help="Orbit angle about the vertical sky axis, in degrees")
ap.add_argument("--stretch", type=float, default=1.0, help="Scale of the velocity axis")
ap.add_argument(
    "--absorb", type=float, default=0.0, help="Absorption density per unit of the grid value; 0 = emission only"
)
ap.add_argument("--device", default="CPU")
ap.add_argument("--backends", default="CUDA,OPTIX,HIP,ONEAPI,METAL", help="GPU backends to try, in this order")
ap.add_argument("--tag", default="plain")
ap.add_argument("--vdb-file", default=None, help="VDB file name inside vdb_dir; default: <key>.vdb")
ap.add_argument(
    "--gain",
    type=float,
    default=1.0,
    help="Factor applied to the grid value before emission (the comparison fits one global scale)",
)
ap.add_argument("--clamp", type=int, default=0, help="1 = keep the default Cycles sample clamps")
ap.add_argument(
    "--unbiased",
    type=int,
    default=0,
    help="1 = default null-scattering integrator (noisier for emission), 0 = ray marching",
)
ap.add_argument("--step-rate", type=float, default=0.25)
a = ap.parse_args(sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else sys.argv[1:])


def pick_gpu():
    prefs = bpy.context.preferences.addons["cycles"].preferences
    for t in a.backends.split(","):
        try:
            prefs.compute_device_type = t
            prefs.get_devices()
            names = [d.name for d in prefs.devices if d.type == t]
            if names:
                for d in prefs.devices:
                    d.use = d.type == t
                return t, names
        except Exception:
            continue
    return None, []


def render_one(key):
    meta = json.load(open(os.path.join(a.vdb_dir, key + ".json")))
    nz, ny, nx = meta["shape_zyx"]
    vdb = os.path.abspath(os.path.join(a.vdb_dir, a.vdb_file or (key + ".vdb")))

    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    cy = sc.cycles
    backend, names = "cpu", []
    if a.device == "GPU":
        backend, names = pick_gpu()
        if not backend:
            print("no gpu backend found (%s), rendering on the cpu" % a.backends)
            backend = "cpu, no gpu backend found"
    cy.device = "GPU" if names else "CPU"
    cy.samples = a.samples
    cy.use_adaptive_sampling = False
    cy.use_denoising = False
    cy.pixel_filter_type = "GAUSSIAN"
    cy.filter_width = 0.01
    if not a.clamp:
        cy.sample_clamp_direct = 0.0
        cy.sample_clamp_indirect = 0.0
    cy.max_bounces = 0
    cy.volume_bounces = 0
    cy.volume_biased = not a.unbiased
    cy.volume_step_rate = a.step_rate
    cy.volume_max_steps = 4096
    sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = nx, ny, 100
    sc.render.film_transparent = False
    sc.view_settings.view_transform = (
        "Raw"
        if "Raw" in [i.identifier for i in type(sc.view_settings).bl_rna.properties["view_transform"].enum_items]
        else "Standard"
    )
    sc.render.image_settings.file_format = "OPEN_EXR"
    sc.render.image_settings.color_depth = "32"
    sc.render.image_settings.color_mode = "RGB"

    world = bpy.data.worlds.new("w")
    sc.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = (0, 0, 0, 1)
        bg.inputs[1].default_value = 0.0

    vol = bpy.data.volumes.new(key)
    vol.filepath = vdb
    obj = bpy.data.objects.new(key, vol)
    sc.collection.objects.link(obj)
    for k, v in (("space", "OBJECT"), ("clipping", 0.0), ("precision", "FULL")):
        try:
            setattr(vol.render, k, v)
        except Exception as e:
            print("vol.render.%s not set: %s" % (k, e))
    obj.scale = (1.0, 1.0, a.stretch)

    mat = bpy.data.materials.new("emit")
    mat.use_nodes = True
    nt = mat.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    attr = nt.nodes.new("ShaderNodeAttribute")
    attr.attribute_name = "density"
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = (1, 1, 1, 1)
    gm = nt.nodes.new("ShaderNodeMath")
    gm.operation = "MULTIPLY"
    gm.inputs[1].default_value = a.gain
    nt.links.new(attr.outputs["Fac"], gm.inputs[0])
    nt.links.new(gm.outputs[0], em.inputs["Strength"])
    if a.absorb > 0:
        ab = nt.nodes.new("ShaderNodeVolumeAbsorption")
        ab.inputs["Color"].default_value = (0, 0, 0, 1)
        mul = nt.nodes.new("ShaderNodeMath")
        mul.operation = "MULTIPLY"
        mul.inputs[1].default_value = a.absorb
        nt.links.new(attr.outputs["Fac"], mul.inputs[0])
        nt.links.new(mul.outputs[0], ab.inputs["Density"])
        add = nt.nodes.new("ShaderNodeAddShader")
        nt.links.new(em.outputs[0], add.inputs[0])
        nt.links.new(ab.outputs[0], add.inputs[1])
        nt.links.new(add.outputs[0], out.inputs["Volume"])
    else:
        nt.links.new(em.outputs[0], out.inputs["Volume"])
    vol.materials.append(mat)

    cam = bpy.data.cameras.new("cam")
    cam.type = "ORTHO"
    cam.ortho_scale = float(max(nx, ny))
    cam.clip_start = 0.1
    cam.clip_end = 100000
    co = bpy.data.objects.new("cam", cam)
    sc.collection.objects.link(co)
    sc.camera = co
    cx, cyy, cz = (nx - 1) / 2.0, (ny - 1) / 2.0, (nz - 1) / 2.0 * a.stretch
    R = 4.0 * max(nx, ny, nz * a.stretch)
    th = math.radians(a.theta)
    co.location = (cx + R * math.sin(th), cyy, cz + R * math.cos(th))
    co.rotation_euler = (0.0, th, 0.0)

    os.makedirs(a.out_dir, exist_ok=True)
    path = os.path.abspath(os.path.join(a.out_dir, "%s_%s.exr" % (key, a.tag)))
    sc.render.filepath = path
    t0 = time.time()
    bpy.ops.render.render(write_still=True)
    dt = time.time() - t0
    json.dump(
        dict(
            key=key,
            exr=path,
            samples=a.samples,
            integrator="null scattering" if a.unbiased else "ray marching, step rate %g" % a.step_rate,
            theta=a.theta,
            stretch=a.stretch,
            absorb=a.absorb,
            device=cy.device,
            backend=backend,
            gpu=names,
            blender=bpy.app.version_string,
            seconds=dt,
            resolution=[nx, ny],
        ),
        open(path.replace(".exr", ".json"), "w"),
        indent=1,
    )
    print("wrote %s in %.1fs on %s %s" % (path, dt, backend, names), flush=True)


failed = 0
for key in [k for k in a.key.split(",") if k]:
    try:
        render_one(key)
    except Exception as e:
        failed += 1
        print("%s failed: %s" % (key, e), flush=True)
sys.exit(1 if failed else 0)
