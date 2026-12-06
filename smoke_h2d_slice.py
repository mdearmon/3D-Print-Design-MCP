"""Fresh local H2D smoke test for the approved 24 × 20 × 5 mm coupon."""
import argparse
import asyncio
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from test_mcp import call, connect

ROOT = Path(__file__).resolve().parent
PROFILE = "/Applications/BambuStudio.app/Contents/Resources/profiles/BBL/filament/Bambu PLA Basic @BBL H2D.json"


def config(name):
    codex = shutil.which("codex")
    if codex is None:
        codex = "/opt/homebrew/bin/codex"
    config = json.loads(subprocess.check_output([codex, "mcp", "get", name, "--json"], timeout=15))
    if not config["enabled"] or config["transport"]["type"] != "stdio":
        raise RuntimeError(f"{name} must be enabled with local STDIO")
    return config["transport"]


def require(condition, detail):
    if not condition:
        raise RuntimeError(detail)


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


async def run_smoke_test(output_dir: Path | None = None) -> dict:
    source = ROOT / "smoke-fixtures" / "H2D-test-coupon.stl"
    approval = json.loads((source.parent / "approval.json").read_text())
    source_hash = sha256(source)
    require(source_hash == approval["export_sha256"]["model.stl"],
            "Fixture STL does not match its export approval record")
    cfg = config("bambu-printer")
    with tempfile.TemporaryDirectory(prefix="h2d-smoke-") as temp:
        log = Path(temp) / "slicer.log"
        params = StdioServerParameters(
            command=cfg["command"], args=cfg["args"], cwd=cfg["cwd"],
            env={**(cfg["env"] or {}), "SLICE_CACHE_DIR": str(Path(temp) / "empty-cache")},
        )
        with log.open("w") as errors:
            async with stdio_client(params, errlog=errors) as (read, write):
                async with ClientSession(read, write) as client:
                    await asyncio.wait_for(client.initialize(), 25)
                    result = await call(client, "slice_stl", {
                        "stl_path": str(source), "bambu_model": "h2d", "slicer_type": "bambustudio",
                        "nozzle_diameter": "0.4", "use_printer_filaments": False,
                        "load_filaments": PROFILE,
                        "bed_type": "textured_plate", "ensure_on_bed": True,
                    })
                    require(result["slicer_result"]["return_code"] == 0
                            and result["slicer_report"] == {"failed": False, "plate_count": 1},
                            result)
                    produced = Path(result["path"])
                    staged = Path(temp) / "H2D-test-coupon-fresh-slice.3mf"
                    shutil.copyfile(produced, staged)
                    sliced_hash = sha256(produced)
        captured = log.read_text()
        require("Executing:" in captured and "Reusing slice" not in captured, captured)
        design = config("3d-design")
        async with connect(design["command"], design["args"], design["env"], design["cwd"]) as client:
            report = await call(client, "inspect_h2d_slice", {
                "path": str(staged), "plate": 1, "slicer_log": captured,
            })
        require(report["status"] == "toolpath_checks_passed", report)
        require(report["layers_with_xy_extrusion"] == report["layers"] == 25, report)
        require(report["embedded_checksum_matches"] and report["stock_templates_match"], report)
        require(not report["layer_tool_selections"], report)
        require(len(report["diagnostics"]) == 3 and all(
            row["classification"] == "stock_profile_notice" for row in report["diagnostics"]
        ), report)
        require({(item["tool"], item["region"], item["stock_sequence"])
                 for item in report["profile_commands"]} == {
                     (1001, "startup", True), (65535, "shutdown", True), (65279, "shutdown", True),
                 }, report)
        require(sha256(staged) == sliced_hash, "Sliced 3MF changed during inspection")
        require(sha256(source) == source_hash, "Fixture STL changed during slicing")
        summary = {
            "status": "passed", "approved_stl_sha256": source_hash, "sliced_3mf_sha256": sliced_hash,
            "diagnostics": report, "slice": result["slicer_report"],
        }
        if output_dir is not None:
            output_dir.mkdir(exist_ok=False)
            target = output_dir / staged.name
            shutil.copyfile(staged, target)
            require(sha256(target) == sliced_hash, "Saved 3MF differs from slicer output")
            (output_dir / "slicer.log").write_text(captured)
            (output_dir / "report.json").write_text(json.dumps(summary, indent=2) + "\n")
        return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, help="New directory for the unchanged 3MF, log and JSON report")
    args = parser.parse_args()
    if args.output_dir and args.output_dir.exists():
        parser.error("--output-dir must name a new directory")
    print(json.dumps(asyncio.run(run_smoke_test(args.output_dir)), indent=2))
