"""Exercise the installed STDIO tool with the coupon and disposable altered copies."""
import asyncio
import hashlib
from pathlib import Path
import subprocess
import sys
import tempfile
import json
import zipfile

from test_mcp import call, connect


async def main(coupon, slicer_log):
    original = coupon.read_bytes()
    cfg = json.loads(subprocess.check_output(["codex", "mcp", "get", "3d-design", "--json"]))["transport"]
    async with connect(cfg["command"], cfg["args"], cfg["env"], cfg["cwd"]) as client:
        original_args = {"path": str(coupon), "slicer_log": slicer_log}
        report = await call(client, "inspect_h2d_slice", original_args)
        assert report["status"] == "toolpath_checks_passed", report
        assert report["layers"] == report["layers_with_xy_extrusion"] == 25
        assert report["layer_tool_selections"] == []
        assert len(report["diagnostics"]) == 3
        assert all(item["classification"] == "stock_profile_notice" for item in report["diagnostics"])
        unknown = await call(client, "inspect_h2d_slice", {
            **original_args, "slicer_log": slicer_log + "\n[error] Invalid T command (T999).",
        })
        assert unknown["status"] == "needs_review" and unknown["diagnostics"][-1]["classification"] == "needs_review"
        with tempfile.TemporaryDirectory() as temp:
            with zipfile.ZipFile(coupon) as package:
                member = "Metadata/plate_1.gcode"
                gcode = package.read(member)
                checksum = package.read(member + ".md5")
                settings = package.read("Metadata/project_settings.config")
            for name, contents, crc, profile in [
                ("moved", gcode.replace(b"; CHANGE_LAYER", b"; CHANGE_LAYER\nT1001 O0", 1), None, settings),
                ("altered", gcode.replace(b"T1001 O0", b"T1001 O1", 1), checksum, settings),
                ("custom", gcode, checksum, settings.replace(b"T1001 O0", b"T1001 O1", 1)),
            ]:
                altered = Path(temp) / f"{name}.3mf"
                with zipfile.ZipFile(altered, "w") as package:
                    package.writestr(member, contents)
                    package.writestr(member + ".md5", crc or hashlib.md5(contents, usedforsecurity=False).hexdigest())
                    package.writestr("Metadata/project_settings.config", profile)
                result = await call(client, "inspect_h2d_slice", {**original_args, "path": str(altered)})
                assert result["status"] == "needs_review", result
                assert result["diagnostics"][0]["classification"] == "needs_review", result
                if name == "moved":
                    assert result["layer_tool_selections"][0]["command"] == "T1001 O0"
                if name == "altered":
                    assert not result["embedded_checksum_matches"]
                if name == "custom":
                    assert not result["stock_templates_match"]
        assert coupon.read_bytes() == original
        print("PASS: 25 layers, three stock notices, unknown notice, in-layer command, checksum mismatch, custom template, and original bytes preserved.")


if __name__ == "__main__":
    log = "\n".join(line for line in Path(sys.argv[2]).read_text().splitlines()
                    if "Invalid T command" in line)
    asyncio.run(main(Path(sys.argv[1]).resolve(), log))
