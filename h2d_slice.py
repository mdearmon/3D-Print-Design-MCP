"""Read-only checks for Bambu Studio H2D 0.4 mm sliced plates."""
import hashlib
import json
from pathlib import Path
import re
import zipfile

PROFILE = "Bambu Lab H2D 0.4 nozzle"
TEMPLATES = Path("/Applications/BambuStudio.app/Contents/Resources/profiles/BBL/machine")
NUMBER = r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)"
TOOL = re.compile(r"^T(\d+)(?![\d.])")
EXTRUSION = re.compile(rf"\bE({NUMBER})")
LAYER = re.compile(r";\s*layer num/total_layer_count:\s*(\d+)/(\d+)\s*$")
INVALID_T = re.compile(r"\bInvalid T command\s*\(T(\d+)\)", re.I)
LOG_DIAGNOSTIC = re.compile(r"\b(?:error|warning|fatal)\b", re.I)
STOCK = {
    1001: ("startup", "T1001 O0", "M972 S14 P0 T5000"),
    65535: ("shutdown", "T65535", "G150.2"),
    65279: ("shutdown", "T65279", "G150.2"),
}


def read_member(archive, name, limit):
    matches = [entry for entry in archive.infolist() if entry.filename == name]
    if len(matches) != 1 or matches[0].file_size > limit:
        raise ValueError(f"Expected one bounded {name} entry in the sliced 3MF")
    return archive.read(matches[0])


def installed_templates_match(settings):
    for stage in ("start", "end"):
        key = f"machine_{stage}_gcode"
        try:
            template = json.loads((TEMPLATES / f"{PROFILE} template {key}.json").read_text())
        except (OSError, ValueError):
            return False
        if not isinstance(template.get(key), str) or settings.get(key) != template[key]:
            return False
    return True


def inspect_h2d_slice(path: str, plate: int = 1, slicer_log: str | None = None) -> dict:
    """Inspect the selected one-based plate. Input 3MF and G-code are opened read-only."""
    if not 1 <= plate <= 100:
        raise ValueError("Plate number must be between 1 and 100")
    source = Path(path).expanduser().resolve(strict=True)
    if source.suffix.lower() != ".3mf" or not source.is_file() or source.stat().st_size > 256 * 1024**2:
        raise ValueError("Expected a local sliced 3MF no larger than 256 MiB")
    if slicer_log is not None and len(slicer_log) > 256_000:
        raise ValueError("Supply at most 256,000 characters of slicer log")
    member = f"Metadata/plate_{plate}.gcode"
    with zipfile.ZipFile(source) as archive:
        gcode = read_member(archive, member, 64 * 1024**2)
        expected = read_member(archive, f"{member}.md5", 128).decode("ascii").strip().lower()
        settings = json.loads(read_member(archive, "Metadata/project_settings.config", 8 * 1024**2))
    if settings.get("printer_settings_id") != PROFILE:
        raise ValueError(f"This tool requires the {PROFILE} profile")
    checksum_ok = hashlib.md5(gcode, usedforsecurity=False).hexdigest() == expected
    templates_match = installed_templates_match(settings)
    lines = gcode.decode("utf-8").splitlines()
    starts = [i for i, line in enumerate(lines) if line.strip() == "; CHANGE_LAYER"]
    ends = [i for i, line in enumerate(lines) if line.strip() == ";========== H2D end =========="]
    valid_bounds = bool(starts and len(ends) == 1 and ends[0] > starts[-1])
    issues = []
    if not checksum_ok:
        issues.append("Embedded plate G-code checksum differs")
    if not templates_match:
        issues.append("Embedded machine templates differ from the installed stock templates or could not be verified")
    if not valid_bounds:
        issues.append("Could not identify a complete layer region and H2D shutdown marker")

    deposited = []
    if valid_bounds:
        for index, (start, stop) in enumerate(zip(starts, starts[1:] + ends), 1):
            region = lines[start:stop]
            labels = [match.groups() for line in region if (match := LAYER.fullmatch(line.strip()))]
            if labels != [(str(index), str(len(starts)))]:
                issues.append(f"Layer {index} has missing or inconsistent sequence metadata")
            count = 0
            for line in region:
                command = line.split(";", 1)[0].strip()
                if (re.match(r"^G[123]\s", command) and re.search(rf"\b[XY]{NUMBER}", command)
                        and (extrusion := EXTRUSION.search(command)) and float(extrusion[1]) > 0):
                    count += 1
            deposited.append(count)
            if count == 0:
                issues.append(f"Layer {index} has no XY move with positive extrusion")

    commands = [(i, code) for i, line in enumerate(lines)
                if (code := " ".join(line.split(";", 1)[0].split()))]
    candidates = []
    layer_tool_selections = []
    for position, (index, code) in enumerate(commands):
        match = TOOL.match(code)
        if not match:
            continue
        number = int(match[1])
        zone = "unknown"
        if valid_bounds:
            zone = "startup" if index < starts[0] else "shutdown" if index >= ends[0] else "model_layers"
        if zone == "model_layers":
            layer_tool_selections.append({"line": index + 1, "command": code})
        if number not in STOCK:
            if zone == "model_layers" and number >= 1000:
                issues.append(f"Unexpected special tool command T{number} in model layers at line {index + 1}")
            continue
        region, stock_code, following = STOCK[number]
        previous = commands[position - 1][1] if position else ""
        next_code = commands[position + 1][1] if position + 1 < len(commands) else ""
        context_ok = next_code == following
        if region == "startup":
            context_ok = context_ok and previous == "M1002 gcode_claim_action : 72"
        else:
            after = commands[position + 2][1] if position + 2 < len(commands) else ""
            context_ok = context_ok and previous == f"M620 S{number}" and after == f"M621 S{number}"
        stock = checksum_ok and templates_match and zone == region and code == stock_code and context_ok
        candidates.append({"tool": number, "line": index + 1, "command": code,
                           "region": zone, "stock_sequence": stock})
        if not stock:
            issues.append(f"T{number} at line {index + 1} could not be verified as a stock {region} command")

    confirmed = {item["tool"] for item in candidates if item["stock_sequence"]}
    unmatched = {item["tool"] for item in candidates if not item["stock_sequence"]}
    diagnostics = []
    for line in (slicer_log or "").splitlines():
        match = INVALID_T.search(line)
        if not match and not LOG_DIAGNOSTIC.search(line):
            continue
        stock = bool(match and int(match[1]) in confirmed - unmatched)
        diagnostics.append({"message": line, "classification": "stock_profile_notice" if stock else "needs_review"})
        if not stock:
            issues.append(f"Unclassified slicer diagnostic: {line}")
    return {
        "status": "needs_review" if issues else "toolpath_checks_passed",
        "plate": plate, "profile": PROFILE, "embedded_checksum_matches": checksum_ok,
        "stock_templates_match": templates_match, "layers": len(starts),
        "layers_with_xy_extrusion": sum(count > 0 for count in deposited),
        "layer_tool_selections": layer_tool_selections, "profile_commands": candidates,
        "slicer_log_supplied": slicer_log is not None, "diagnostics": diagnostics, "issues": issues,
        "scope": "Offline file and layer checks. Printer firmware behavior was not tested.",
    }
