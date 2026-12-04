"""Validate the entire staged set before copying only allowed profile files."""

import argparse
import copy
import json
from pathlib import Path
import re
import xml.etree.ElementTree as ET

from generate import ROOT, THEMES, esc, svg_start, text, validate_config

NS = "{http://www.w3.org/2000/svg}"
ET.register_namespace("", NS[1:-1])


def allowed_paths(config):
    names = ["README.md"]
    for theme in THEMES:
        names += [f"assets/terminal-{theme}.svg", f"assets/terminal-mobile-{theme}.svg", f"assets/activity-{theme}.svg", f"assets/activity-mobile-{theme}.svg"]
        names += [f"assets/project-{i+1}-{theme}.svg" for i in range(len(config["projects"]))]
        names += [f"assets/project-{i+1}-mobile-{theme}.svg" for i in range(len(config["projects"]))]
        names += [f"assets/case-{i+1}-{variant}{theme}.svg" for i in range(len(config.get("case_studies", []))) for variant in ("", "mobile-")]
    return names


def safe_svg(data):
    root = ET.fromstring(data)
    if root.tag != NS + "svg":
        raise ValueError("Not an SVG")
    for element in root.iter():
        tag = element.tag.split("}")[-1]
        if tag in {"script", "foreignObject", "image", "a", "iframe"}:
            raise ValueError("Active or external SVG content")
        if tag == "style" and element.text:
            if "@import" in element.text.lower() or any(not re.fullmatch(r"#[A-Za-z0-9_-]+", url) for url in re.findall(r"url\(([^)]+)\)", element.text)):
                raise ValueError("External SVG CSS")
        for key, value in element.attrib.items():
            local = key.split("}")[-1].lower()
            if local.startswith("on") or local in {"href", "src"}:
                raise ValueError("SVG attribute not allowed")
            if "url(" in value and not re.fullmatch(r"url\(#[A-Za-z0-9_-]+\)", value):
                raise ValueError("External SVG reference")
    return root


def normalize(data, theme):
    root = safe_svg(data)
    colors = ["#BEF264", "#22C55E", "#86B84B", "#5A9840", "#C8DD9F", "#78956B"] if theme == "dark" else ["#326112", "#4B7F27", "#659C3D", "#88B75A", "#A8CE81", "#C4DCAB"]
    mapping = {}
    for node in root.iter():
        if node.tag == NS + "rect" and node.get("fill") and "stroke-bg" in node.get("class", "").split():
            old = node.get("fill")
            mapping.setdefault(old, colors[len(mapping) % len(colors)])
    for node in root.iter():
        if node.get("fill") in mapping:
            node.set("fill", mapping[node.get("fill")])
        style = node.get("style", "")
        for old, new in mapping.items():
            style = style.replace(f"fill: {old};", f"fill: {new};")
        if node.get("style") is not None:
            node.set("style", style)
    root.set("role", "img")
    root.set("aria-label", "Public GitHub activity: calendar, radar, and languages by commits")
    return ET.tostring(root, encoding="unicode")


def mobile_activity(normal, radar, languages, theme):
    c = THEMES[theme]
    # Keep the full calendar composition, then enlarge its data panels for phones.
    root = ET.fromstring(svg_start(420, 890, c, "Public activity", "3D calendar and enlarged activity and language panels for mobile.") + "</g></svg>")
    for data, x, y, w, h in [(normal, 0, 45, 420, 279), (radar, 0, 350, 420, 315), (languages, 0, 680, 420, 210)]:
        nested = copy.deepcopy(ET.fromstring(data))
        nested.set("x", str(x)); nested.set("y", str(y))
        nested.set("width", str(w)); nested.set("height", str(h))
        root.append(nested)
    label = ET.SubElement(root, NS + "text", {"x": "20", "y": "29", "fill": c["accent"], "font-family": "monospace", "font-size": "16"})
    label.text = "Public activity"
    return ET.tostring(root, encoding="unicode")


def prepare_calendar(stage):
    for theme in THEMES:
        source = stage / "profile-3d-contrib"
        items = {kind: normalize((source / f"{kind}-{theme}.svg").read_text(encoding="utf-8"), theme) for kind in ("activity", "radar", "languages")}
        (stage / "assets" / f"activity-{theme}.svg").write_text(items["activity"], encoding="utf-8")
        (stage / "assets" / f"activity-mobile-{theme}.svg").write_text(mobile_activity(items["activity"], items["radar"], items["languages"], theme), encoding="utf-8")


def publish(stage, destination, config, require_calendar=False):
    validate_config(config)
    files = {}
    for name in allowed_paths(config):
        path = stage / name
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"Missing or disallowed file: {name}")
        data = path.read_bytes()
        if name.endswith(".svg"):
            safe_svg(data)
            if require_calendar and "activity" in name and (b"Primera sincronizacion pendiente" in data or b"First sync pending" in data):
                raise ValueError("Real calendar has not been generated")
        files[name] = data
    # Validate README references before any published file changes.
    for name in re.findall(r'(?:src|srcset)="(assets/[^\"]+)"', files["README.md"].decode()):
        if name not in files:
            raise ValueError("README references a missing asset")
    stale_paths = [destination / "assets" / f"project-{i}-{variant}{theme}.svg" for i in range(len(config["projects"]) + 1, 5) for theme in THEMES for variant in ("", "mobile-")]
    stale_paths += [destination / "assets" / f"case-{i}-{variant}{theme}.svg" for i in range(len(config.get("case_studies", [])) + 1, 5) for theme in THEMES for variant in ("", "mobile-")]
    for stale in stale_paths:
        if stale.is_symlink():
            raise ValueError("Cannot delete symlinks")
    for name in files:
        target = destination / name
        temporary = target.with_suffix(target.suffix + ".tmp")
        if target.is_symlink() or temporary.is_symlink() or any(p.is_symlink() for p in target.parents):
            raise ValueError("Cannot write through symlinks")
    changed = 0
    for name, data in files.items():
        target = destination / name
        if target.exists() and target.read_bytes() == data:
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_suffix(target.suffix + ".tmp")
        temporary.write_bytes(data)
        temporary.replace(target)
        changed += 1
    for stale in stale_paths:
        if stale.exists():
            stale.unlink()
            changed += 1
    return changed


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", type=Path, default=ROOT / ".profile-build")
    parser.add_argument("--calendar", action="store_true")
    args = parser.parse_args()
    config = json.loads((ROOT / "profile.json").read_text(encoding="utf-8"))
    if args.calendar:
        prepare_calendar(args.stage)
    print(f"Files published locally: {publish(args.stage, ROOT, config, args.calendar)}")
