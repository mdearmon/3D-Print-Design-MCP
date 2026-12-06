"""Local STDIO MCP interface for the 3D Design geometry workers."""
import asyncio
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from typing import Literal
import uuid
import zipfile

from mcp.server.fastmcp import FastMCP, Image

from h2d_slice import inspect_h2d_slice as inspect_h2d_plate

ROOT = Path(__file__).resolve().parent
CAD_ROOT = Path(os.environ.get("DESIGN_MCP_ROOT", Path.home() / "3D-Design")).expanduser().absolute()
JOBS = Path(os.environ.get("DESIGN_MCP_ARTIFACTS", ROOT / "artifacts")).absolute()
ENGINE = Literal["build123d", "cadquery"]
FORMAT = Literal["stl", "step", "3mf"]
UNITS = Literal["mm", "cm", "inch"]
SCALE = {"mm": 1, "cm": 10, "inch": 25.4}
MCP = FastMCP("3D Design", instructions=(
    "Design in millimeters. Show the rendered revision to the user before requesting "
    "final exports. For H2D, use Bambu Studio to verify profile, orientation, "
    "material, supports and clearances. Never send print commands through this workflow."
))


def interpreter(engine):
    return CAD_ROOT / f".venv-{engine}" / "bin/python"


async def worker(engine, action, **payload):
    env = {key: value for key, value in os.environ.items()
           if key not in {"PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV"}}
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    process = await asyncio.create_subprocess_exec(
        str(interpreter(engine)), "-I", "-B", str(ROOT / "worker.py"), engine, action,
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE, env=env, cwd=str(ROOT),
    )
    try:
        stdout, stderr = await asyncio.wait_for(
            process.communicate(json.dumps(payload, allow_nan=False).encode()), timeout=120,
        )
    except BaseException:
        if process.returncode is None:
            process.kill()
        await process.wait()
        raise
    if process.returncode:
        raise ValueError(stderr.decode(errors="replace").strip().splitlines()[-1]
                         if stderr else f"CAD worker exited with status {process.returncode}")
    # Native CAD writers may also print progress to the worker's stdout.
    return json.loads(stdout.decode().splitlines()[-1])


def source(path, units):
    source_path = Path(path).expanduser().resolve(strict=True)
    suffix = Path(path).suffix.lower()
    if source_path.suffix.lower() != suffix or suffix not in {".stl", ".ply", ".obj", ".off", ".3mf"}:
        raise ValueError("Supported mesh files are STL, PLY, OBJ, OFF and 3MF")
    if not source_path.is_file() or source_path.stat().st_size > 100 * 1024**2:
        raise ValueError("Expected a regular mesh file no larger than 100 MiB")
    if suffix == ".3mf":
        if units is not None:
            raise ValueError("3MF units come from the package")
        with zipfile.ZipFile(source_path) as package:
            if sum(item.file_size for item in package.infolist()) > 256 * 1024**2:
                raise ValueError("3MF exceeds the 256 MiB expanded archive limit")
        return str(source_path), 1
    if units is None:
        raise ValueError("Specify mm, cm or inch for a unitless mesh")
    return str(source_path), SCALE[units]


def digest(folder, filenames):
    return {name: hashlib.sha256((folder / name).read_bytes()).hexdigest()
            for name in filenames}


def revision(job_id):
    if not re.fullmatch(r"[a-f0-9]{32}", job_id):
        raise ValueError("Invalid design revision ID")
    folder = JOBS / job_id
    metadata = json.loads((folder / "revision.json").read_text())
    return folder, metadata


def check_revision(folder, metadata):
    if digest(folder, metadata["sha256"]) != metadata["sha256"]:
        raise ValueError("Revision files changed. Generate and review a new revision.")


async def prepare(engine, **payload):
    JOBS.mkdir(parents=True, exist_ok=True, mode=0o700)
    job_id = uuid.uuid4().hex
    destination = JOBS / job_id
    with tempfile.TemporaryDirectory(prefix=".prepare-", dir=JOBS) as temporary:
        folder = Path(temporary)
        staged = folder / "revision"
        staged.mkdir(mode=0o700)
        report = await worker(engine, "prepare", folder=str(staged), **payload)
        files = ["geometry.ply", "preview.png"]
        if (staged / "geometry.step").is_file():
            files.append("geometry.step")
        metadata = {"job_id": job_id, "engine": engine, "source": payload,
                    "sha256": digest(staged, files), **report}
        (staged / "revision.json").write_text(json.dumps(metadata, indent=2))
        staged.rename(destination)
    return {**metadata, "preview_png": str(destination / "preview.png")}


@MCP.tool()
async def check_environment() -> dict:
    """Check both isolated CAD interpreters and report installed integration binaries."""
    engines = {}
    for engine in ("build123d", "cadquery"):
        try:
            engines[engine] = await worker(engine, "check")
        except (OSError, ValueError, TimeoutError) as error:
            engines[engine] = {"error": str(error)}
    from importlib.metadata import version
    return {"transport": "stdio", "orchestrator": sys.executable, "mcp_sdk": version("mcp"),
            "cad": engines, "artifact_root": str(JOBS),
            "blender_app": Path("/Applications/Blender.app").is_dir(),
            "bambu_studio_app": Path("/Applications/BambuStudio.app").is_dir()}


@MCP.tool()
async def inspect_mesh(path: str, units: UNITS | None = None) -> dict:
    """Inspect STL, PLY, OBJ, OFF or 3MF. Include explicit units for unitless formats."""
    path, scale = source(path, units)
    return await worker("build123d", "inspect", path=path, scale=scale)


def step_source(path):
    candidate = Path(path).expanduser().resolve(strict=True)
    if candidate.suffix.lower() not in {".step", ".stp"} or (
        not candidate.is_file() or candidate.stat().st_size > 100 * 1024**2
    ):
        raise ValueError("Expected a regular STEP file no larger than 100 MiB")
    return str(candidate)


async def inspect_geometry(path, units):
    if Path(path).suffix.lower() in {".step", ".stp"}:
        if units is not None:
            raise ValueError("STEP units come from the file")
        return await worker("build123d", "inspect_step", path=step_source(path))
    return await inspect_mesh(path, units)


@MCP.tool()
async def prepare_step_revision(path: str) -> dict:
    """Stage a solid STEP file for render approval and STL, STEP or geometry-only 3MF export.
    Use one input per material or shell component and preserve their common coordinates.
    """
    return await prepare("build123d", step_path=step_source(path))


@MCP.tool()
async def analyze_dimensions(path: str, units: UNITS | None = None) -> dict:
    """Measure a mesh or STEP file against H2D limits, including a 90-degree XY rotation."""
    report = await inspect_geometry(path, units)
    return {key: value for key, value in report.items()
            if key in {"bounds_mm", "extents_mm"} or key.startswith("h2d_")}


@MCP.tool()
async def validate_geometry(path: str | None = None, units: UNITS | None = None,
                            job_id: str | None = None) -> dict:
    """Check mesh topology or STEP solid validity, or verify a prepared revision."""
    if (path is None) == (job_id is None):
        raise ValueError("Supply exactly one of path or job_id")
    if job_id is not None:
        folder, metadata = revision(job_id)
        check_revision(folder, metadata)
        return metadata["validation"]
    return await inspect_geometry(path, units)


@MCP.tool()
async def repair_mesh(path: str, units: UNITS | None = None,
                      fill_small_holes: bool = False) -> dict:
    """Create a repair candidate. Remove duplicate/degenerate faces and fix winding/normals.
    Optional hole filling is limited to simple triangle and quad holes.
    """
    path, scale = source(path, units)
    return await prepare("build123d", path=path, scale=scale, fill_small_holes=fill_small_holes)


@MCP.tool()
async def generate_cad(shape: Literal["box", "cylinder"], size_mm: tuple[float, float, float],
                       hole_diameter_mm: float = 0, engine: ENGINE = "build123d") -> dict:
    """Create a parametric box or cylinder revision with an optional centered Z through-hole.
    Size is XYZ in mm. For cylinders X and Y must both equal the outer diameter.
    """
    if not all(math.isfinite(n) and 0.01 <= n <= 10_000 for n in size_mm):
        raise ValueError("Each size must be between 0.01 and 10,000 mm")
    x, y, _ = size_mm
    if shape == "cylinder" and x != y:
        raise ValueError("Cylinder X and Y sizes must equal the same diameter")
    if not math.isfinite(hole_diameter_mm) or not 0 <= hole_diameter_mm < min(x, y):
        raise ValueError("Hole diameter must be nonnegative and smaller than both XY dimensions")
    return await prepare(engine, spec={"shape": shape, "size_mm": size_mm,
                                      "hole_diameter_mm": hole_diameter_mm})


@MCP.tool()
def show_render(job_id: str) -> Image:
    """Return the revision's isometric, top and front PNG for review before final exports."""
    folder, metadata = revision(job_id)
    check_revision(folder, metadata)
    return Image(path=str(folder / "preview.png"))


async def confirm(message, preview):
    if sys.platform != "darwin":
        raise ValueError("Native render approval requires macOS")
    # Approval is collected by macOS rather than delegated to the MCP client.
    dialog = await asyncio.create_subprocess_exec(
        "/usr/bin/osascript", "-l", "JavaScript", str(ROOT / "approve.js"),
        str(preview), message,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
    )
    try:
        answer, errors = await asyncio.wait_for(dialog.communicate(), 65)
    except TimeoutError:
        return False
    finally:
        if dialog.returncode is None:
            dialog.kill()
            await dialog.wait()
    if dialog.returncode:
        raise ValueError(f"macOS could not display the render approval dialog: {errors.decode().strip()}")
    return answer.strip() == b"approved"


@MCP.tool()
async def export_design(job_id: str, formats: list[FORMAT]) -> dict:
    """Finalize STL, STEP or 3MF for a reviewed revision after interactive approval.
    STEP is available for CAD solid revisions. Results go into a new export directory.
    """
    folder, metadata = revision(job_id)
    formats = list(dict.fromkeys(formats))
    if not formats:
        raise ValueError("Choose at least one export format")
    if "step" in formats and "geometry.step" not in metadata["sha256"]:
        raise ValueError("STEP requires a CAD solid revision")
    if not metadata["validation"]["passes_basic_mesh_checks"]:
        raise ValueError("The revision failed basic mesh validation")
    with tempfile.TemporaryDirectory(prefix=".export-", dir=folder) as temporary:
        snapshot = Path(temporary)
        for name in metadata["sha256"]:
            shutil.copyfile(folder / name, snapshot / name)
        check_revision(snapshot, metadata)
        message = (f"Review the render of revision {job_id} before approving "
                   f"{', '.join(formats).upper()} exports.\n"
                   f"PNG: {folder / 'preview.png'}\n"
                   f"SHA-256: {metadata['sha256']['preview.png']}")
        if not await confirm(message, snapshot / "preview.png"):
            return {"status": "declined", "files": []}
        check_revision(folder, metadata)
        output = snapshot / "files"
        output.mkdir()
        await worker(metadata["engine"], "export", folder=str(snapshot),
                     output=str(output), formats=formats)
        (output / "approval.json").write_text(json.dumps({
            "job_id": job_id, "formats": formats, "reviewed_sha256": metadata["sha256"],
            "export_sha256": digest(output, [f"model.{kind}" for kind in formats]),
        }, indent=2))
        final = folder / f"export-{uuid.uuid4().hex}"
        output.rename(final)
    return {"status": "exported", "files": [str(final / f"model.{kind}") for kind in formats],
            "approval_record": str(final / "approval.json")}


@MCP.tool()
def inspect_h2d_slice(path: str, plate: int = 1, slicer_log: str | None = None) -> dict:
    """Read a sliced H2D 0.4 mm 3MF locally. Check layer motion, checksum and stock
    startup/shutdown commands. Optionally classify pasted Bambu Studio log lines.
    """
    return inspect_h2d_plate(path, plate, slicer_log)


@MCP.tool()
async def run_h2d_smoke_test() -> dict:
    """Fresh local Bambu Studio slice of the approved H2D 0.4 mm PLA test coupon.
    Verify the three stock messages and 25 model layers. Uses temporary files,
    preserves slicer output bytes and calls no printer or dispatch tools.
    """
    from smoke_h2d_slice import run_smoke_test

    return await run_smoke_test()


@MCP.tool()
def open_in_bambu_studio(path: str) -> dict:
    """Ask macOS to open a local 3MF in Bambu Studio. Does not slice or print."""
    if sys.platform != "darwin":
        raise ValueError("Direct Bambu Studio opening requires macOS")
    file = Path(path).expanduser().resolve(strict=True)
    if not file.is_file() or file.suffix.lower() != ".3mf":
        raise ValueError("Expected a local .3mf file")
    app = Path("/Applications/BambuStudio.app")
    if not app.is_dir():
        raise ValueError(f"Bambu Studio was not found at {app}")
    result = subprocess.run(
        ["/usr/bin/open", "-a", str(app), str(file)],
        capture_output=True, text=True, timeout=20,
    )
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or "macOS could not open the 3MF")
    return {"status": "open_requested", "path": str(file),
            "detail": "Bambu Studio may prompt for a decision. Plate loading requires separate verification."}


if __name__ == "__main__":
    MCP.run(transport="stdio")
