---
name: 3d-design-workflow
description: Use the registered local 3D Design MCP to inspect or repair meshes, generate parametric solids, and review and prepare models for the Bambu Lab H2D.
---

Use the Codex MCP named `3d-design` and select the CAD kernel requested by the user. Default to build123d. Keep the original source files intact. Establish intended units for unitless files and use millimeters for generated parameters. Capture fit requirements and the user's selected material, nozzle and target wall or clearance when they matter.

If asked to run the H2D smoke test, call `3d-design.run_h2d_smoke_test` directly in chat. It uses the existing approved coupon fixture, a fresh local slice, the installed diagnostic and disposable files. Report the result, layer count, stock message classifications and any findings. This workflow uses local slicing and inspection only and ends before printer dispatch.

1. Inspect source geometry and review dimensions and validation. Use `3mf-consortium` for 3MF compliance, package information, and metadata when needed. Stick to the local inspection tools.
2. Generate a parameterized revision or repair a copy. Compare before and after dimensions and topology when repairing.
3. Present the PNG returned by `show_render` and its revision ID. If the user wants a more detailed render, use the existing Blender MCP when it is connected. Work with a temporary scene or copy when importing the revision mesh.
4. After the user reviews the rendered revision, call `export_design` with the requested formats. The Mac approval dialog is the release step. Run validation and review again after changes.
5. For FDM, verify the intended H2D nozzle mode, bed fit in the intended orientation, material, wall thickness and clearances. In Bambu Studio use the H2D profile matching the actual nozzle and plate. Review support, adhesion and toolpath preview on the approved file. Treat geometry-only 3MF as an import file. The existing Bambu MCP may be used for local inspection or slicing when its tools and profile have been verified. Request explicit authorization separately for any physical print.

6. After a local H2D 0.4 mm slice, call `3d-design.inspect_h2d_slice` on the sliced 3MF. Supply the captured Bambu Studio log text via `slicer_log` if available and select the one-based plate number. Treat an `Invalid T command` message as a stock-profile notice only when the tool verifies that command in the correct startup or shutdown sequence and classifies the message as `stock_profile_notice`. Report any `needs_review` findings, including unknown diagnostics, separately. Keep the vendor G-code intact. Passing checks cover the offline file and model layers. Firmware and live printer behavior require separate verification.

When asked to open or reopen a local 3MF in Bambu Studio, use `3d-design.open_in_bambu_studio`. It calls `/usr/bin/open -a /Applications/BambuStudio.app` with the exact file path. Use the Studio UI only to handle a decision prompt or verify that the intended plates loaded. Treat a successful command as an open request until the visible layout has been confirmed.

## Bases for decorative models

Whenever an item needs a freestanding base, keep the entire decorative face visible in the intended front view and at normal viewing angles. Check the assembled view. Put support below the face or behind it, with any pins or other locating features hidden from the front.

Size the base in both width and depth for the complete display assembly. Use the actual tabletop contact footprint and check the center-of-mass projection against every tipping edge. Account for intended print densities or infill, hardware, batteries and cable routing. On tall or narrow models, report the smallest margin and check a plausible lighter-base or heavier-top case. If the margin is poor, widen, deepen or lower the base, or add low ballast. Preserve face visibility while changing the base. Use a physical nudge or tilt check with the intended hardware and cable installed before treating stability as verified.

## Publishing changes to this MCP or plugin

For completed, tested updates to the MCP or bundled plugin, follow the public repository's [publishing instructions](https://github.com/mdearmon/3D-Print-Design-MCP/blob/main/AGENTS.md). Audit the exact files and commits locally before creating any GitHub blobs or commits. Remove credentials, IP addresses, internal hostnames, printer identifiers and machine-specific paths. Keep local configuration, personal designs, logs and generated G-code out of the repository. If anything is unresolved, stop before uploading. After publishing, verify the remote commit and report its link.
