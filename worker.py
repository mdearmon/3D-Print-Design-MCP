"""Geometry worker. Invoked by the orchestrator with a fixed interpreter."""
import json
import shutil
import sys
from pathlib import Path

# Supply Trimesh's optional pure-Python dependency outside both CAD environments.
sys.path.append(str(Path(__file__).resolve().parent / "worker-deps"))

import numpy as np
import trimesh as tm

ENGINE, ACTION = sys.argv[1:3]
PAYLOAD = json.load(sys.stdin)


def cad_shape(spec):
    shape = spec["shape"]
    x, y, z = spec["size_mm"]
    hole = spec["hole_diameter_mm"]
    if ENGINE == "build123d":
        import build123d as cad
        align = (cad.Align.CENTER, cad.Align.CENTER, cad.Align.MIN)
        solid = (cad.Box(x, y, z, align=align) if shape == "box"
                 else cad.Cylinder(x / 2, z, align=align))
        if hole:
            solid = solid - cad.Cylinder(hole / 2, z, align=align)
        if not solid.is_valid or len(solid.solids()) != 1 or solid.volume <= 0:
            raise ValueError("CAD kernel rejected the solid")
    else:
        import cadquery as cad
        plane = cad.Workplane("XY")
        solid = (plane.box(x, y, z, centered=(True, True, False))
                 if shape == "box" else plane.circle(x / 2).extrude(z))
        if hole:
            solid = solid.cut(plane.circle(hole / 2).extrude(z))
        solid = solid.val()
        if not solid.isValid() or len(solid.Solids()) != 1 or solid.Volume() <= 0:
            raise ValueError("CAD kernel rejected the solid")
    return cad, solid


def read_3mf(path):
    import lib3mf as mf

    wrapper = mf.get_wrapper()
    model = wrapper.CreateModel()
    reader = model.QueryReader("3mf")
    reader.SetStrictModeActive(True)
    reader.ReadFromFile(str(path))
    scale = {mf.ModelUnit.MicroMeter: 0.001, mf.ModelUnit.MilliMeter: 1,
             mf.ModelUnit.CentiMeter: 10, mf.ModelUnit.Inch: 25.4,
             mf.ModelUnit.Foot: 304.8, mf.ModelUnit.Meter: 1000}[model.GetUnit()]
    meshes = []
    count = 0

    def matrix(transform):
        result = np.eye(4)
        result[:3, :] = np.array([list(row) for row in transform.Fields]).T
        return result

    def visit(obj, transform, depth):
        nonlocal count
        if depth > 32:
            raise ValueError("3MF component nesting exceeds 32 levels")
        if obj.IsComponentsObject():
            components = model.GetComponentsObjectByID(obj.GetUniqueResourceID())
            for index in range(components.GetComponentCount()):
                child = components.GetComponent(index)
                visit(child.GetObjectResource(), transform @ matrix(child.GetTransform()), depth + 1)
        elif obj.IsMeshObject():
            mesh = model.GetMeshObjectByID(obj.GetUniqueResourceID())
            if mesh.BeamLattice().GetBeamCount() or mesh.HasSlices(False):
                raise ValueError("Beam lattices and slices require the Consortium MCP")
            count += mesh.GetTriangleCount()
            if count > 500_000:
                raise ValueError("Expanded 3MF exceeds the triangle limit")
            vertices = [list(v.Coordinates) for v in mesh.GetVertices()]
            faces = [list(t.Indices) for t in mesh.GetTriangleIndices()]
            part = tm.Trimesh(vertices, faces, process=False)
            part.apply_transform(transform)
            part.apply_scale(scale)
            meshes.append(part)
        else:
            raise ValueError("Unsupported 3MF geometry resource")

    items = model.GetBuildItems()
    while items.MoveNext():
        item = items.GetCurrent()
        visit(item.GetObjectResource(), matrix(item.GetObjectTransform()), 0)
    if not meshes:
        raise ValueError("3MF contains no build-item triangle geometry")
    return tm.util.concatenate(meshes)


def load_mesh(path, scale=1):
    if path.suffix.lower() == ".3mf":
        mesh = read_3mf(path)
    else:
        mesh = tm.load_scene(path, process=False).to_mesh()
        mesh.apply_scale(scale)
    if not 0 < len(mesh.faces) <= 500_000 or not np.isfinite(mesh.vertices).all():
        raise ValueError("Expected finite geometry with 1 to 500,000 triangles")
    mesh.merge_vertices(digits_vertex=8, merge_tex=True, merge_norm=True)
    return mesh


def h2d_fit(extents):
    single = np.array([325, 320, 325])
    dual = np.array([300, 320, 325])
    size = np.array(extents)
    rotated = size[[1, 0, 2]]
    return {
        "h2d_current_orientation": {
            "single_nozzle": bool(np.all(size <= single + 1e-6)),
            "dual_nozzle": bool(np.all(size <= dual + 1e-6)),
        },
        "h2d_rotated_90_degrees_about_z": {
            "single_nozzle": bool(np.all(rotated <= single + 1e-6)),
            "dual_nozzle": bool(np.all(rotated <= dual + 1e-6)),
        },
        "h2d_nominal_clearance_mm": {
            "single_nozzle": (single - size).tolist(),
            "dual_nozzle": (dual - size).tolist(),
        },
    }


def inspect_step(path):
    from build123d import import_step

    part = import_step(path)
    bounds = part.bounding_box()
    solids = part.solids()
    extents = list(bounds.size)
    return {
        "format": "STEP",
        "bounds_mm": [list(bounds.min), list(bounds.max)],
        "extents_mm": extents,
        "kernel_valid": bool(part.is_valid),
        "solid_count": len(solids),
        "volume_mm3": float(sum(solid.volume for solid in solids)),
        **h2d_fit(extents),
    }


def inspect_mesh(mesh):
    occurrences = np.bincount(mesh.edges_unique_inverse)
    bad_faces = int(np.count_nonzero(~mesh.nondegenerate_faces()))
    duplicate_faces = int(np.count_nonzero(~mesh.unique_faces()))
    extents = mesh.extents.tolist()
    return {
        "vertices": len(mesh.vertices), "triangles": len(mesh.faces),
        "bounds_mm": mesh.bounds.tolist(), "extents_mm": extents,
        "surface_area_mm2": float(mesh.area),
        "signed_volume_mm3": float(mesh.volume) if mesh.is_watertight else None,
        "watertight": bool(mesh.is_watertight),
        "winding_consistent": bool(mesh.is_winding_consistent),
        "boundary_edges": int(np.count_nonzero(occurrences == 1)),
        "nonmanifold_edges": int(np.count_nonzero(occurrences > 2)),
        "degenerate_faces": bad_faces, "duplicate_faces": duplicate_faces,
        "passes_basic_mesh_checks": bool(mesh.is_volume and not bad_faces and not duplicate_faces),
        **h2d_fit(extents),
    }


def render(mesh, path):
    from PIL import Image, ImageDraw

    image = Image.new("RGB", (1200, 466), "#f3f6fa")
    draw = ImageDraw.Draw(image)
    vertices = mesh.vertices - mesh.bounds.mean(axis=0)
    scale = 305 / np.linalg.norm(mesh.extents)
    views = [
        ("Isometric", [-1, 1, 0], [1, 1, -2]),
        ("Top", [1, 0, 0], [0, -1, 0]),
        ("Front", [1, 0, 0], [0, 0, -1]),
    ]
    for index, (name, horizontal, vertical) in enumerate(views):
        right = np.array(horizontal) / np.linalg.norm(horizontal)
        down = np.array(vertical) / np.linalg.norm(vertical)
        toward = np.cross(down, right)
        center = np.array([200 + index * 400, 238])
        points = vertices @ np.stack([right, down]).T * scale + center
        depths = (vertices @ toward)[mesh.faces].mean(axis=1)
        light = np.array([0.3, -0.4, 0.85])
        shades = 0.60 + 0.40 * np.maximum(mesh.face_normals @ light, 0)
        draw.rounded_rectangle((index * 400 + 12, 12, index * 400 + 388, 411),
                               radius=12, fill="#ffffff", outline="#c8d2df")
        draw.text((index * 400 + 28, 24), name, fill="#253d59")
        for face_index in np.argsort(depths):
            polygon = [tuple(point) for point in points[mesh.faces[face_index]]]
            color = tuple(int(c * shades[face_index]) for c in (93, 159, 219))
            draw.polygon(polygon, fill=color)
    dimensions = " x ".join(f"{value:.3f}" for value in mesh.extents)
    draw.text((27, 434), f"XYZ spans: {dimensions} mm", fill="#253d59")
    image.save(path)


def write_3mf(mesh, path):
    import lib3mf as mf

    wrapper = mf.get_wrapper()
    model = wrapper.CreateModel()
    model.SetUnit(mf.ModelUnit.MilliMeter)
    part = model.AddMeshObject()
    vertices = []
    for xyz in mesh.vertices:
        vertex = mf.Position()
        vertex.Coordinates[:] = xyz
        vertices.append(vertex)
    triangles = []
    for indices in mesh.faces:
        triangle = mf.Triangle()
        triangle.Indices[:] = indices
        triangles.append(triangle)
    part.SetGeometry(vertices, triangles)
    model.AddBuildItem(part, wrapper.GetIdentityTransform())
    model.QueryWriter("3mf").WriteToFile(str(path))


def main():
    if ACTION == "check":
        from importlib.metadata import version

        modules = [ENGINE, "trimesh", "lib3mf", "pillow", "scipy", "networkx"]
        cad_shape({"shape": "box", "size_mm": [1, 2, 3], "hole_diameter_mm": 0})
        import lib3mf
        lib3mf.get_wrapper().CreateModel()
        return {"python": sys.executable, "packages": {name: version(name) for name in modules}}
    if ACTION == "inspect_step":
        return inspect_step(Path(PAYLOAD["path"]))
    if ACTION == "inspect":
        return inspect_mesh(load_mesh(Path(PAYLOAD["path"]), PAYLOAD["scale"]))
    folder = Path(PAYLOAD["folder"])
    if ACTION == "prepare":
        mesh_path = folder / "geometry.ply"
        if "spec" in PAYLOAD or "step_path" in PAYLOAD:
            step_path = folder / "geometry.step"
            if "step_path" in PAYLOAD:
                import build123d as cad

                shutil.copyfile(PAYLOAD["step_path"], step_path)
                solid = cad.import_step(step_path)
                solids = solid.solids()
                if not solid.is_valid or not solids or any(part.volume <= 0 for part in solids):
                    raise ValueError("STEP must contain valid, positive-volume CAD solids")
            else:
                cad, solid = cad_shape(PAYLOAD["spec"])
            if ENGINE == "build123d":
                if "spec" in PAYLOAD and not cad.export_step(solid, step_path):
                    raise ValueError("STEP export failed")
                vertices, faces = solid.tessellate(0.02, 0.1)
                vertices = [tuple(vertex) for vertex in vertices]
            else:
                cad.exporters.export(solid, str(folder / "geometry.step"))
                vertices, faces = solid.tessellate(0.02, 0.1)
                vertices = [vertex.toTuple() for vertex in vertices]
            mesh = tm.Trimesh(vertices, faces, process=False)
            mesh.merge_vertices(digits_vertex=8)
            before = None
        else:
            mesh = load_mesh(Path(PAYLOAD["path"]), PAYLOAD["scale"])
            before = inspect_mesh(mesh)
            mesh.update_faces(mesh.unique_faces() & mesh.nondegenerate_faces())
            mesh.remove_unreferenced_vertices()
            if not len(mesh.faces):
                raise ValueError("Repair removed all triangles")
            if PAYLOAD["fill_small_holes"]:
                tm.repair.fill_holes(mesh)
            tm.repair.fix_normals(mesh, multibody=True)
        mesh.remove_unreferenced_vertices()
        mesh.export(mesh_path, encoding="binary")
        mesh = load_mesh(mesh_path)
        report = inspect_mesh(mesh)
        render(mesh, folder / "preview.png")
        return {"validation": report, "before_repair": before}
    mesh = load_mesh(folder / "geometry.ply")
    output = Path(PAYLOAD["output"])
    for kind in PAYLOAD["formats"]:
        target = output / f"model.{kind}"
        if kind == "3mf":
            write_3mf(mesh, target)
        elif kind == "stl":
            mesh.export(target)
        else:
            shutil.copyfile(folder / "geometry.step", target)
    return {"validation": inspect_mesh(mesh)}


if __name__ == "__main__":
    result = main()
    print(json.dumps(result, allow_nan=False))
