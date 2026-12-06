"""End-to-end STDIO tests using disposable outputs and a simulated native dialog."""
import asyncio
import contextlib
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parent


@contextlib.asynccontextmanager
async def connect(command, args, env=None, cwd=None):
    params = StdioServerParameters(command=command, args=args, env=env, cwd=cwd)
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as client:
            await asyncio.wait_for(client.initialize(), 25)
            yield client


async def call(client, name, args=None, error=False):
    result = await asyncio.wait_for(client.call_tool(name, args or {}), 125)
    assert result.isError == error, (name, result)
    if result.structuredContent:
        return result.structuredContent
    if not error and len(result.content) == 1 and result.content[0].type == 'text':
        return json.loads(result.content[0].text)
    return result.content


async def tests(folder):
    # Test seam substitutes only the human interaction. It is absent from production.
    launcher = folder / "harness.py"
    launcher.write_text(
        f"import sys\nsys.path.insert(0, {str(ROOT)!r})\nimport server\n"
        "async def approve(message, preview):\n"
        "    assert preview.read_bytes().startswith(b'\\x89PNG')\n"
        "    return (server.JOBS / 'approve-test').is_file()\n"
        "server.confirm = approve\nserver.MCP.run(transport='stdio')\n"
    )
    env = {"DESIGN_MCP_ARTIFACTS": str(folder)}
    if "DESIGN_MCP_ROOT" in os.environ:
        env["DESIGN_MCP_ROOT"] = os.environ["DESIGN_MCP_ROOT"]
    async with connect(sys.executable, [str(ROOT / "server.py")], env) as client:
        names = {tool.name for tool in (await client.list_tools()).tools}
        assert names == {"check_environment", "inspect_mesh", "analyze_dimensions",
                         "validate_geometry", "repair_mesh", "generate_cad",
                         "show_render", "export_design", "inspect_h2d_slice", "run_h2d_smoke_test", "prepare_step_revision",
                         "open_in_bambu_studio"}
        report = await call(client, "check_environment")
        assert all("packages" in report["cad"][engine] for engine in ("build123d", "cadquery"))
        await call(client, "generate_cad", {"shape": "box", "size_mm": [-1, 2, 3]}, error=True)
        await call(client, "export_design", {"job_id": "../invalid", "formats": ["3mf"]}, error=True)
        print("PASS production STDIO startup, all twelve schemas, CAD probes and invalid inputs", flush=True)
    async with connect(sys.executable, [str(launcher)], env) as client:
        for engine, shape in (("build123d", "box"), ("cadquery", "cylinder")):
            result = await call(client, "generate_cad", {
                "engine": engine, "shape": shape, "size_mm": [20, 20, 5],
                "hole_diameter_mm": 6,
            })
            job = {"job_id": result["job_id"]}
            assert result["validation"]["passes_basic_mesh_checks"], result
            assert result["validation"]["h2d_current_orientation"]["dual_nozzle"]
            image = await call(client, "show_render", job)
            assert image[0].type == "image" and image[0].mimeType == "image/png"
            export = {**job, "formats": ["stl", "step", "3mf"]}
            declined = await call(client, "export_design", export)
            assert declined == {"status": "declined", "files": []}
            assert not list((folder / result["job_id"]).glob("export-*"))
            (folder / "approve-test").touch()
            output = await call(client, "export_design", export)
            (folder / "approve-test").unlink()
            stl, step, three_mf = map(Path, output["files"])
            assert step.read_text().startswith("ISO-10303-21;")
            solid = await call(client, "validate_geometry", {"path": str(step)})
            assert solid["kernel_valid"] and solid["solid_count"] == 1, solid
            step_bytes = step.read_bytes()
            staged = await call(client, "prepare_step_revision", {"path": str(step)})
            assert staged["validation"]["passes_basic_mesh_checks"], staged
            assert step.read_bytes() == step_bytes
            assert staged["sha256"]["geometry.step"] == hashlib.sha256(step_bytes).hexdigest()
            for asset, units in ((stl, "mm"), (three_mf, None)):
                dimensions = await call(client, "analyze_dimensions", {"path": str(asset), "units": units})
                assert all(abs(a - b) < 0.02 for a, b in zip(dimensions["extents_mm"], [20, 20, 5]))
            render = Path(result["preview_png"])
            render.write_bytes(render.read_bytes() + b"tampered")
            await call(client, "export_design", export, error=True)
            print(f"PASS {engine} {shape}, preview, decline/approval, STL/STEP/3MF, tamper rejection", flush=True)

        original = stl.read_bytes()
        await call(client, "inspect_mesh", {"path": str(stl)}, error=True)
        repaired = await call(client, "repair_mesh", {"path": str(stl), "units": "mm"})
        assert stl.read_bytes() == original and repaired["validation"]["passes_basic_mesh_checks"]
        await call(client, "export_design", {"job_id": repaired["job_id"], "formats": ["step"]}, error=True)
        assert await call(client, "validate_geometry", {"job_id": repaired["job_id"]})
        # Closed tetrahedron with one missing face and one duplicate face.
        damaged = folder / "damaged.obj"
        damaged.write_text("v 0 0 0\nv 10 0 0\nv 0 10 0\nv 0 0 10\n"
                           "f 1 3 2\nf 1 2 4\nf 2 3 4\nf 2 3 4\n")
        damaged_bytes = damaged.read_bytes()
        fixed = await call(client, "repair_mesh", {
            "path": str(damaged), "units": "mm", "fill_small_holes": True,
        })
        assert fixed["before_repair"]["duplicate_faces"] == 1, fixed
        assert fixed["validation"]["passes_basic_mesh_checks"], fixed
        assert damaged.read_bytes() == damaged_bytes
        print("PASS damaged mesh repair, original preservation and mesh-to-STEP rejection", flush=True)

    if len(sys.argv) == 3:
        async with connect(sys.argv[1], [sys.argv[2]], {"MCP_TRANSPORT": "stdio"}) as client:
            assert "check_compliance" in {tool.name for tool in (await client.list_tools()).tools}
            result = await call(client, "check_compliance", {"path": str(three_mf)})
            serialized = json.dumps(result)
            assert not result.get("error"), serialized
            assert result["parseable"] and result["validation"]["compliant"], serialized
            print("PASS official 3MF MCP compliance call on generated 3MF", serialized[:1200], flush=True)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="design-mcp-test-") as directory:
        asyncio.run(tests(Path(directory)))
