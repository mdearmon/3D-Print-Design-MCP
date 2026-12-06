#!/bin/bash
set -euo pipefail

source_dir="$(cd "$(dirname "$0")" && pwd -P)"
design_root="${DESIGN_MCP_ROOT:-$HOME/3D-Design}"
register=true
full=true
for arg in "$@"; do
    case "$arg" in
        --core-only) full=false ;;
        --no-register) register=false ;;
        -h|--help)
            echo 'Usage: ./install-macos.sh [--core-only] [--no-register]'
            echo 'Set DESIGN_MCP_ROOT to choose the install directory. Existing CAD environments are reused.'
            exit 0 ;;
        *) echo "Unknown option: $arg" >&2; exit 2 ;;
    esac
done

[[ "$(uname -s)" == Darwin ]] || { echo 'This installer requires macOS.' >&2; exit 1; }
if "$full" && [[ ! -x /Applications/BambuStudio.app/Contents/MacOS/BambuStudio ]]; then
    echo 'Install Bambu Studio in /Applications or run with --core-only.' >&2
    exit 1
fi

export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
need_brew() {
    command -v brew >/dev/null || {
        echo 'Install Homebrew from https://brew.sh, then rerun this command.' >&2
        exit 1
    }
}
command -v uv >/dev/null || { need_brew; brew install uv; }
if "$register" && ! command -v codex >/dev/null; then
    need_brew
    brew install --cask codex
fi
if "$register" && "$full" && [[ ! -d /Applications/ChatGPT.app ]]; then
    need_brew
    brew install --cask chatgpt
fi

mkdir -p "$design_root/mcp"
design_root="$(cd "$design_root" && pwd -P)"
export DESIGN_MCP_ROOT="$design_root"
runtime="$design_root/mcp/3d-design"
mkdir -p "$runtime"
if [[ "$runtime" != "$source_dir" ]]; then
    for name in server.py worker.py h2d_slice.py approve.js smoke_h2d_slice.py test_mcp.py test_h2d_slice.py; do
        cp "$source_dir/$name" "$runtime/$name"
    done
    mkdir -p "$runtime/smoke-fixtures"
    cp "$source_dir/smoke-fixtures/"* "$runtime/smoke-fixtures/"
fi

install_env() {
    local target="$1" python="$2" lock="$3" staging
    if [[ -x "$target/bin/python" ]]; then
        echo "Reusing $target"
        return
    fi
    [[ ! -e "$target" ]] || { echo "Incomplete environment at $target" >&2; return 1; }
    staging="$(mktemp -d "$(dirname "$target")/.design-env.XXXXXXXX")"
    if uv venv --python "$python" --relocatable "$staging/venv" &&
        uv pip sync --python "$staging/venv/bin/python" "$lock"; then
        mv "$staging/venv" "$target"
        rmdir "$staging"
    else
        rm -rf "$staging"
        return 1
    fi
}
install_env "$runtime/.venv" 3.13 "$source_dir/requirements.lock"
for engine in build123d cadquery; do
    install_env "$design_root/.venv-$engine" 3.12 "$source_dir/requirements-$engine.lock"
done
uv pip install --target "$runtime/worker-deps" -r "$source_dir/requirements-worker.lock"

if "$full"; then
    if ! command -v node >/dev/null || ! command -v npm >/dev/null ||
        ! node -e 'process.exit(Number(process.versions.node.split(".")[0]) >= 22 ? 0 : 1)'; then
        need_brew
        brew install node
    fi
    if [[ ! -x /Applications/Blender.app/Contents/MacOS/Blender ]]; then
        need_brew
        brew install --cask blender
    fi
    blender=/Applications/Blender.app/Contents/MacOS/Blender
    "$blender" --version | awk '/^Blender / {split($2, v, "."); if (v[1] > 5 || (v[1] == 5 && v[2] >= 1)) ok=1} END {exit !ok}' ||
        { echo 'Blender Lab MCP requires Blender 5.1 or newer.' >&2; exit 1; }

    integrations="$design_root/mcp/installer-components"
    mkdir -p "$integrations/bambu"
    cp "$source_dir/installer/bambu/"*.json "$source_dir/installer/local-bambu.py" "$integrations/bambu/"
    (cd "$integrations/bambu" && npm ci --ignore-scripts --no-audit --no-fund)

    install_source() {
        local target="$1" url="$2" revision="$3" staging
        if [[ -d "$target/.git" ]]; then
            [[ "$(git -C "$target" rev-parse HEAD)" == "$revision" ]] ||
                { echo "Unexpected revision in $target" >&2; return 1; }
            return
        fi
        [[ ! -e "$target" ]] || { echo "Unexpected directory $target" >&2; return 1; }
        staging="$(mktemp -d "$integrations/.source.XXXXXXXX")"
        if git -C "$staging" init -q &&
            git -C "$staging" fetch -q --depth 1 "$url" "$revision" &&
            git -C "$staging" checkout -q --detach FETCH_HEAD; then
            mv "$staging" "$target"
        else
            rm -rf "$staging"
            return 1
        fi
    }
    consortium="$integrations/3mf-consortium"
    install_source "$consortium" https://github.com/3MFConsortium/3mf-mcp.git d8327ba8ef4e3e96330f429a5c8bee122d40400c
    cp "$source_dir/installer/3mf/package-lock.json" "$consortium/"
    # The reviewed lock carries an SDK update relative to the upstream manifest.
    npm pkg set --prefix "$consortium" dependencies.@modelcontextprotocol/sdk=1.32.2
    (cd "$consortium" && npm ci --ignore-scripts --no-audit --no-fund && npm run build)

    blender_source="$integrations/blender-source"
    install_source "$blender_source" https://projects.blender.org/lab/blender_mcp.git dbbf836ad4b1025f14a2b3b504c43903f39e0b04
    install_env "$integrations/blender-venv" 3.12 "$source_dir/requirements-blender.lock"
    addon="$blender_source/addon/blender_mcp_addon"
    [[ -f "$addon/blender_manifest.toml" ]] || { echo 'Blender extension manifest is missing.' >&2; exit 1; }
    (cd "$integrations" && "$blender" --background --factory-startup -c extension build --source-dir "$addon" --output-filepath blender-mcp.zip)
    if "$register"; then
        addon_status="$("$blender" --background --python-exit-code 1 --python-expr             'import addon_utils; print("DESIGN_MCP_ADDON_PRESENT" if any(m.__name__.startswith("bl_ext.") and m.__name__.endswith(".mcp") for m in addon_utils.modules()) else "DESIGN_MCP_ADDON_MISSING")')"
        if [[ "$addon_status" == *DESIGN_MCP_ADDON_MISSING* ]]; then
            "$blender" --background -c extension install-file --repo user_default --enable "$integrations/blender-mcp.zip"
        else
            echo 'Preserving the existing Blender Lab MCP extension.'
        fi
    fi
fi

if "$register"; then
    register_args=("$runtime")
    if "$full"; then
        register_args+=("$integrations" "$(command -v node)")
    fi
    "$runtime/.venv/bin/python" -B "$source_dir/installer/register-codex.py" "${register_args[@]}"
    if ! codex plugin list --json | "$runtime/.venv/bin/python" -c 'import json, sys; sys.exit(not any(p.get("name") == "3d-design" for p in json.load(sys.stdin)["installed"]))'; then
        codex plugin marketplace add "$source_dir"
        codex plugin add 3d-design@3d-design-local
    fi
fi
if "$full"; then
    "$runtime/.venv/bin/python" -B "$runtime/test_mcp.py" "$(command -v node)" "$consortium/dist/cli.js"
    echo "Blender extension package: $integrations/blender-mcp.zip"
else
    "$runtime/.venv/bin/python" -B "$runtime/test_mcp.py"
fi
echo 'Installation and core STDIO verification complete.'
