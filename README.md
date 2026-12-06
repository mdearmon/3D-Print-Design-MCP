# Local 3D Design MCP

Installed and verified on December 5, 2026. Both new MCP registrations use local STDIO.

## Install on macOS

The full installer assumes Bambu Studio is already in `/Applications`. Start with an internet connection, Git (available through the macOS Command Line Tools), and [Homebrew](https://brew.sh) if any application or utility needs to be installed.

```bash
git clone https://github.com/mdearmon/3D-Print-Design-MCP.git
cd 3D-Print-Design-MCP
./install-macos.sh
```

The installer downloads pinned Python dependencies into separate orchestration, build123d, CadQuery and Blender MCP environments. It uses Homebrew for missing utilities, Blender and ChatGPT desktop. It installs the Bambu MCP and official 3MF Consortium MCP with npm locks, adds missing local STDIO registrations, installs the personal desktop plugin, and runs the local CAD and 3MF tests. Existing CAD environments and named Codex registrations are reused.

- **First launch.** Sign in to ChatGPT desktop if needed, reopen the app, and select **3D Design** in a new Codex chat. Ask it to check the 3D Design environment.
- **Blender.** Use Blender 5.1 or newer. Open Blender, enable **Allow Online Access** in Blender’s System preferences if prompted, and start the Blender Lab MCP server from the add-on preferences. Keep its bind address on the local machine. Codex uses STDIO to the Blender MCP process, which uses a loopback socket to reach Blender. The installer preserves an existing Blender Lab extension. The extension ZIP is also available under `~/3D-Design/mcp/installer-components/blender-mcp.zip` for **Preferences → Add-ons → Install from Disk**.
- **Bambu Studio.** A fresh Bambu registration exposes only `slice_stl` and does not use printer credentials. Ask for the local H2D smoke test after installation to test the Studio CLI and its installed profiles. No printer is needed.
- **Core only.** Run `./install-macos.sh --core-only` to install and test Python CAD and mesh tooling without the app integrations. Add `--no-register` to skip desktop/Codex registration and Blender extension installation. Set `DESIGN_MCP_ROOT` to choose a different runtime directory.
- **Prerequisites and versions.** The tested configuration is Apple Silicon macOS. Python and npm package versions are in the lockfiles. 3MF Consortium MCP and Blender Lab MCP are pinned to upstream commits. Applications are downloaded from their Homebrew sources and have their own platform and version requirements. Keep this checkout available as the local plugin marketplace source. See the upstream [Blender Lab setup](https://projects.blender.org/lab/blender_mcp/wiki/Setup) and [Bambu MCP documentation](https://github.com/DMontgomery40/bambu-printer-mcp) for their respective integrations.

## Original installation and configuration

The paths below document the original workstation setup. The installer above puts newly installed helper MCPs under `~/3D-Design/mcp/installer-components`.

| Component | Location or identifier |
| --- | --- |
| Custom server | `~/3D-Design/mcp/3d-design/server.py` |
| CAD worker and approval dialog | `~/3D-Design/mcp/3d-design/worker.py` and `approve.js` |
| Isolated orchestration Python | `~/3D-Design/mcp/3d-design/.venv/bin/python` (Python 3.13.18, official MCP SDK 1.30.0, pinned in `requirements.lock`) |
| Existing build123d worker | `~/3D-Design/.venv-build123d/bin/python` (Python 3.12.16, build123d 0.14.0) |
| Existing CadQuery worker | `~/3D-Design/.venv-cadquery/bin/python` (Python 3.12.16, CadQuery 2.8.0) |
| Official 3MF MCP | `~/3D-Design/mcp/3mf-consortium/dist/cli.js` (Node 26.14.0, release 0.1.0-alpha.1, upstream commit `d8327ba8ef4e3e96330f429a5c8bee122d40400c`) |
| Codex configuration | `~/.codex/config.toml` with enabled entries `3d-design` and `3mf-consortium` |
| Personal desktop plugin | `3d-design@personal-local` 1.4.1, source at `~/.codex/plugins/3d-design`, catalog at `~/.agents/plugins/marketplace.json` |
| Revision and export artifacts | `~/3D-Design/mcp/3d-design/artifacts/<revision-id>/` |

The custom registration invokes the orchestration Python with `-B` and a 200-second tool timeout. The official registration uses `MCP_TRANSPORT=stdio` with 14 inspection tools allowlisted. Its viewer and visual-review tools are excluded in Codex because they can start a local HTTP viewer session. The official server uses the upstream source with compatible security updates to its separate Node dependency lock, including the JavaScript MCP SDK at 1.32.2. Its installed directory contains the resulting lock and upstream commit.

The desktop plugin installs a reusable workflow skill. It uses the registered MCPs from Codex in the ChatGPT desktop app, so enabling the plugin does not launch a second copy of the same server. If a chat predates the registration, start a fresh chat or reopen the app to refresh discovery. The personal package is stored on this Mac. [OpenAI local plugin packaging](https://developers.openai.com/plugins/build/plugins).

The two CAD environments and the existing `blender` and `bambu-printer` registrations were preserved. CAD calls run in isolated subprocesses using the exact existing interpreter paths. Trimesh uses the pinned, pure-Python NetworkX 3.6.1 dependency from the custom server’s private `worker-deps/` directory for edge and winding repair. Its pin is recorded in `requirements-worker.lock`.

## Tools

| Custom tool | Inputs and behavior |
| --- | --- |
| `check_environment` | Runs a small solid-generation probe with each CAD kernel, checks lib3mf, and reports package versions, runtime paths and app presence. |
| `inspect_mesh` | Reads STL, PLY, OBJ, OFF or triangle-based 3MF. Reports triangle counts, bounds, area, volume where available, edge incidence, winding and face defects. |
| `analyze_dimensions` | Measures a supported mesh or STEP in millimeters and reports H2D fit in the current orientation and after a 90° rotation around Z. |
| `validate_geometry` | Checks mesh topology or STEP kernel validity, or verifies an existing revision and returns its stored validation. |
| `repair_mesh` | Creates a new revision with duplicate and degenerate faces removed and winding and normals repaired. Optional hole filling handles simple triangles and quads. The original is read-only. |
| `generate_cad` | Creates a box or cylinder in either CAD kernel with an optional centered through-hole along Z. A cylinder takes its outer diameter in both X and Y. The revision records the parameters and stages the resulting solid and mesh. |
| `prepare_step_revision` | Stages a STEP solid or separated solid group in its existing coordinates for render review and approved STL, STEP or geometry-only 3MF export. |
| `show_render` | Returns an isometric, top and front composite PNG for the requested revision. |
| `export_design` | After native approval, writes selected STL, STEP and 3MF files to a new revision export folder and records checksums. STEP is available for generated and staged CAD solids. |
| `inspect_h2d_slice` | Read-only inspection of a Bambu Studio H2D 0.4 mm sliced 3MF. Checks the plate G-code checksum, layer sequence and extrusion, and stock startup and shutdown contexts. Optionally classifies pasted slicer diagnostics. |
| `run_h2d_smoke_test` | Runs a fresh local H2D 0.4 mm PLA slice of the approved coupon and verifies the three expected notices and all 25 layers. Returns a report in chat and cleans up its temporary files. |
| `open_in_bambu_studio` | Passes the exact local 3MF path to `/usr/bin/open -a /Applications/BambuStudio.app`. Reports whether macOS accepted the request. |

Use `units="mm"`, `"cm"`, or `"inch"` for unitless mesh files. STEP and 3MF use file-defined units. The [official 3MF MCP](https://github.com/3MFConsortium/3mf-mcp) adds strict and non-strict compliance, package, metadata, material, object/build-item, slice and beam lattice inspection.

## Review and Bambu Lab H2D workflow

1. Inspect or generate the design and verify dimensions, units and geometry validity. The H2D comparison uses 325 × 320 × 325 mm for single-nozzle printing and 300 × 320 × 325 mm for the volume shared by both nozzles. An axis-aligned fit is a geometry check. Leave room for adhesion features, support, tool clearance and plate limits. [Bambu Lab H2D specifications](https://cdn1.bambulab.com/documentation/h2d/en/H2D_Laser_Full_Combo_20250305.pdf#page=34).
2. Show the PNG for the exact revision. For more detailed review, the existing Blender MCP can inspect the active scene and offers screenshot tools. If importing a revision for further review, use a temporary Blender scene or copy. The built-in preview remains available without Blender.
3. Call `export_design` only after reviewing the rendered revision. The macOS dialog displays the rendered snapshot and requires an explicit **Approve** click. Cancel is the default. A cancellation, timeout, failed validation, or changed revision prevents release. Review a new render after changing the geometry.
4. For STL or model-only 3MF, use Bambu Studio to choose the actual H2D nozzle, build plate, filament and process, then inspect the sliced toolpath. The existing `bambu-printer` registration exposes `slice_stl` and `inspect_print_file` for local preparation. For H2D, supply `bambu_model="h2d"` explicitly, use `slicer_type="bambustudio"`, and choose the nozzle and material profiles for the specific job.

5. Run `inspect_h2d_slice` on the sliced H2D 0.4 mm 3MF. Provide `slicer_log` when available, and use the one-based plate number. The three known messages are classified as stock-profile notices only when the embedded templates match the local Bambu Studio templates and each command matches its startup or shutdown context. Unknown log diagnostics and mismatches require review. This is an offline toolpath check. It leaves the G-code intact.

## Verification

| Check | Result |
| --- | --- |
| Installed MCP startup | Codex app-server found all 12 custom tools and all 14 allowed official tools. The local desktop plugin was reported installed and enabled. |
| CAD and round trips | build123d box and CadQuery cylinder with through-holes. Render image retrieval, dimension checks, STL and 3MF mesh round trips, and STEP reimport with one valid solid passed. |
| Approval and repair | The STDIO suite exercises denial, simulated approval, modified-render rejection, original-file preservation and repair of a synthetic mesh with a duplicate face and a triangular hole. The macOS JXA script compiled and its AppKit view and button calls were probed separately. The suite simulates the human click. |
| Official 3MF | All 18 upstream tests passed after dependency updates. The build and production dependency audit passed. Strict compliance and preflight passed on a generated 3MF. |
| Blender | The existing STDIO registration returned an object summary from the live Blender scene. Scene files were not changed. |
| Bambu Studio | The existing STDIO registration sliced a disposable 20 × 20 × 5 mm fixture in Bambu Studio 2.9.2.62 using the H2D 0.4 mm nozzle, standard 0.20 mm process, textured plate and Bambu PLA Basic. Local inspection identified the resulting file as H2D sliced 3MF with PLA. The Studio console reported three invalid tool-command messages while the slicer reported success and generated the plate. No job was sent to the printer. |

Rerun the functional and 3MF integration suite with the installed runtime.

```sh
design_mcp="$HOME/3D-Design/mcp"
"$design_mcp/3d-design/.venv/bin/python" "$design_mcp/3d-design/test_mcp.py" \
  /opt/homebrew/bin/node "$design_mcp/3mf-consortium/dist/cli.js"
```

These commands report the current registration and plugin status.

```sh
codex mcp get 3d-design --json
codex mcp get 3mf-consortium --json
codex plugin list --marketplace personal-local --json
```

## H2D diagnostic regression check

The installed diagnostic classified all three messages from the live coupon as stock-profile notices. It confirmed all 25 model layers contain positive extrusion moves and flagged negative tests for a command inserted into the model layers, a modified checksum, a custom template and an unknown tool diagnostic. The original slice was byte-identical after the checks.

## Build a lightbox from an image

In ChatGPT desktop, enable 3D Design in a Codex chat, attach the artwork, and ask **“Turn this into a lightbox.”** The workflow defaults to a colored face and removable black rear shell for the H2D. It asks for missing dimensions and other choices as they become relevant, such as mounting or the LED and cable dimensions. A clear PNG or vector image helps preserve edges and small openings.

The workflow turns the artwork into registered color regions, plans the light-transmitting face and its rear perimeter lip, and models a separate hollow black rear with a cord exit. The face lip friction-fits into the shell opening so it can be removed without glue. Confirm that the fit works with a small coupon in the intended material and print orientation. It calls for reviewing the traced artwork and the assembled fit before release. The first run can establish a small fit coupon if the chosen material and print orientation need a measured clearance.

For a freestanding lightbox, the base must keep the entire decorative face visible at normal viewing angles. Verify the assembled view, then size the width and depth using the actual tabletop contact footprint and the assembled center of mass. Check the margins to all tipping edges with plausible infill and hardware weights. Confirm stability physically before finalizing. The Longhorn uses a base below the snout with two hidden locating pins in the rear shell.

The Braves reference has a multipart face, separate backplate and stand. The Cubs file has a multipart front and a separate assembly plate. Ole Miss includes alternate fronts and black backs with Bambu Studio modifiers. These projects were read as construction references. Their geometry and archives remain untouched.

A per-project CAD script creates the named STEP bodies. The new `prepare_step_revision` tool preserves their shared origin and feeds each into the existing preview and approval flow. Load face bodies together as parts of one object in Bambu Studio to assign filaments. Place the rear shell separately. Save finalized lightbox project 3MFs in `~/Documents/3D Print Projects/Lightboxes` and reopen them in Bambu Studio to verify their plates. The workflow guides tracing and CAD authoring with the supplied artwork. Final filament assignments are made in Bambu Studio. In a local test, staging a STEP compound of two separated color regions kept the original STEP bytes and common coordinates, passed mesh validation, and produced a PNG preview.

## Open a 3MF in Bambu Studio

Ask 3D Design to open the named 3MF. The plugin hands off the exact file path through the macOS `open` command. The workflow uses the Studio UI when Studio needs a decision, such as an unsaved-project prompt, or when the loaded plates need visual verification. The open command itself leaves the project unsliced.

## Run the H2D smoke test from ChatGPT desktop

Open a Codex chat in ChatGPT desktop with the **3D Design** personal plugin enabled and ask **“Run the H2D smoke test locally.”** The plugin calls `3d-design.run_h2d_smoke_test` and returns the layer checks, diagnostic classifications and result directly in chat. The desktop run uses disposable files and performs only local slicing and inspection. If a chat was open before the update, start a fresh chat to refresh tool discovery.

## Rerun the fresh H2D slice smoke test from Terminal

The installed smoke test bundles a copy of the approved 24 × 20 × 5 mm coupon with its 6 mm through-hole and the original export approval record. Run it on the Mac with Bambu Studio installed and the `bambu-printer` and `3d-design` local STDIO registrations enabled. The command uses the 3D Design orchestration Python and works from any directory with `codex` on the shell's PATH.

```sh
design_mcp="$HOME/3D-Design/mcp/3d-design"
"$design_mcp/.venv/bin/python" -B "$design_mcp/smoke_h2d_slice.py"
```

The test checks the fixture against its recorded SHA-256, uses a disposable empty slice cache, and runs Bambu Studio locally with the H2D 0.4 mm nozzle, the standard 0.20 mm process, Bambu PLA Basic and a textured plate. Only `slice_stl` and `inspect_h2d_slice` are called. The test preserves the input bytes and the slicer-produced G-code.

A passing run exits with status zero and prints JSON. It requires a fresh successful slice, 25 layers with extrusion, matching embedded G-code and stock templates, and three `stock_profile_notice` classifications in the fresh log. A new slicer or profile version that changes the messages may cause a smoke test failure even when the slice itself succeeds. The test covers local toolpath verification. Printer firmware and physical print behavior are outside its scope.

To retain the byte-for-byte slicer output, fresh log and JSON report, point `--output-dir` at a new directory under an existing writable parent. By default the test removes its temporary files.

```sh
"$design_mcp/.venv/bin/python" -B "$design_mcp/smoke_h2d_slice.py" \
  --output-dir "$PWD/h2d-smoke-run"
```

## Phase 1 limits

- The CAD generator takes structured primitive parameters. General sketches, arbitrary CAD scripting and feature-history authoring are outside this tool set.
- The custom mesh checks cover common topology defects and orientation. They do not establish freedom from all self-intersections, minimum wall thickness, tolerances, mechanical integrity or support requirements.
- Repair creates bare geometry. It does not preserve 3MF appearance, project metadata, filament settings or toolpaths. Use the official inspection tools to review extensions before deciding whether a bare geometry copy is appropriate. Output 3MF is model geometry in millimeters. Mesh-to-STEP conversion is outside Phase 1.
- The custom server limits source files to 100 MiB, expanded 3MF packages to 256 MiB and supported mesh geometry to 500,000 triangles. Workers time out at 120 seconds. The three-view PNG is a geometric preview. The final gate requires a live macOS desktop session.
- The H2D test was a local slice and file inspection. Installed nozzle, actual plate, filament availability and printer readiness are determined at print time.

## Sources

[Official Python MCP SDK](https://github.com/modelcontextprotocol/python-sdk), [3MF Consortium MCP source](https://github.com/3MFConsortium/3mf-mcp/tree/d8327ba8ef4e3e96330f429a5c8bee122d40400c), [3MF Core Specification](https://3mf.io/wp-content/uploads/sites/55/2025/02/3MF_Core_Specification_v1.3.0.pdf).
