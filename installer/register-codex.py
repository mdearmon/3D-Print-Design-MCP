"""Add missing local STDIO registrations while preserving existing settings."""
import json
import os
from pathlib import Path
import sys
import tempfile
import tomllib

CONSORTIUM_TOOLS = [
    "load_model", "list_models", "unload_model", "inspect_model", "check_compliance",
    "list_objects", "inspect_object", "list_build_items", "validate_model",
    "inspect_metadata", "inspect_materials", "inspect_package", "inspect_slices",
    "inspect_beam_lattices",
]


def main(runtime, integrations=None, node=None, *, config_path=None):
    home = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex"))
    config = config_path or home / "config.toml"
    config.parent.mkdir(parents=True, exist_ok=True)
    before = config.read_bytes() if config.exists() else b""
    installed = tomllib.loads(before.decode()).get("mcp_servers", {})
    servers = {
        "3d-design": {
            "command": str(runtime / ".venv/bin/python"),
            "args": ["-B", str(runtime / "server.py")],
            "tool_timeout_sec": 200,
            "env": {"DESIGN_MCP_ROOT": str(runtime.parent.parent)},
        },
    }
    if integrations:
        bambu = integrations / "bambu"
        servers.update({
            "3mf-consortium": {
                "command": node, "args": [str(integrations / "3mf-consortium/dist/cli.js")],
                "enabled_tools": CONSORTIUM_TOOLS, "env": {"MCP_TRANSPORT": "stdio"},
            },
            "bambu-printer": {
                "command": str(runtime / ".venv/bin/python"),
                "args": ["-B", str(bambu / "local-bambu.py"), node],
                "cwd": str(bambu), "enabled_tools": ["slice_stl"], "tool_timeout_sec": 200,
            },
            "blender": {"command": str(integrations / "blender-venv/bin/blender-mcp")},
        })

    additions = []
    for name, entry in servers.items():
        if name in installed:
            print(f"Preserving existing Codex registration: {name}")
            continue
        additions.append(f"[mcp_servers.{name}]")
        env = entry.pop("env", {})
        additions.extend(f"{key} = {json.dumps(value, ensure_ascii=False)}" for key, value in entry.items())
        if env:
            additions.append(f"[mcp_servers.{name}.env]")
            additions.extend(f"{key} = {json.dumps(value, ensure_ascii=False)}" for key, value in env.items())
        additions.append("")
    if not additions:
        return
    after = before + ("\n\n" + "\n".join(additions)).encode()
    tomllib.loads(after.decode())
    with tempfile.NamedTemporaryFile(dir=config.parent, delete=False) as temporary:
        temp_path = Path(temporary.name)
        temporary.write(after)
    try:
        if (config.read_bytes() if config.exists() else b"") != before:
            raise RuntimeError("Codex settings changed during install. Rerun the installer.")
        temp_path.replace(config)
    finally:
        temp_path.unlink(missing_ok=True)


if __name__ == "__main__":
    args = sys.argv[1:]
    if len(args) not in (1, 3):
        raise SystemExit("Usage: register-codex.py RUNTIME [INTEGRATIONS NODE]")
    main(Path(args[0]), Path(args[1]) if len(args) == 3 else None, args[2] if len(args) == 3 else None)
