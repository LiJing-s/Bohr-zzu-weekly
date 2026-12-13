#!/usr/bin/env python3
"""Synthetic integration self-test for scientific_figure.py.

Creates only explicitly labelled synthetic inputs. No formal challenge case or answer is used.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path


def dump(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True, help="New empty directory; spaces are supported")
    args = parser.parse_args()
    root = args.root.resolve()
    try:
        root.mkdir(parents=True, exist_ok=False)
    except FileExistsError:
        print(f"ERROR: self-test root already exists: {root}", file=sys.stderr)
        return 2
    cli = Path(__file__).resolve().with_name("scientific_figure.py")
    records = []

    def run(name: str, arguments: list[str], expected: int = 0, must_exist: list[Path] | None = None, env=None):
        process_env = os.environ.copy() if env is not None else None
        if env is not None:
            process_env.update(env)
        result = subprocess.run([sys.executable, str(cli), *arguments], capture_output=True, text=True, env=process_env)
        record = {"name": name, "returncode": result.returncode, "expected": expected,
                  "stdout": result.stdout[-2000:], "stderr": result.stderr[-2000:]}
        if must_exist:
            record["files"] = {str(path): path.is_file() and path.stat().st_size > 0 for path in must_exist}
        record["ok"] = result.returncode == expected and all(record.get("files", {}).values())
        records.append(record)
        return result

    # Synthetic grouped bar chart with provided (not recomputed) errors and significance.
    case_dir = root / "input materials"
    case_dir.mkdir()
    csv_path = case_dir / "synthetic values.csv"
    csv_path.write_text("group,condition,response,se,n,sig\nControl,A,1.0,0.1,3,\nControl,B,1.5,0.2,3,*\nTreatment,A,2.0,0.15,4,\nTreatment,B,2.8,0.25,4,**\n", encoding="utf-8")
    case = {
        "case_id": "synthetic-chart-001",
        "output_contract": {"type": "object", "properties": {
            "case_id": {"type": "string"}, "status": {"type": "string"},
            "artifacts": {"type": "object"}, "sources": {"type": "array"},
            "uncertainty": {"type": "array"}, "change_records": {"type": "array"}},
            "required": ["case_id", "status", "artifacts", "sources", "uncertainty", "change_records"]}
    }
    case_path = case_dir / "case.json"
    dump(case_path, case)
    inventory = root / "inventory.json"
    run("inspect actual synthetic inputs", ["inspect", "--case", str(case_path), "--input-root", str(case_dir), "--output", str(inventory)], must_exist=[inventory])
    output = root / "chart output"
    result_path = output / "result.json"
    run("initialize honest partial result", ["init-result", "--case", str(case_path), "--output", str(result_path)], must_exist=[result_path])
    chart_spec = {
        "case_id": "synthetic-chart-001", "source": {"path": "input materials/synthetic values.csv"},
        "chart": {"type": "bar", "title": "合成示例：响应值（非正式案例）",
                  "x": {"field": "group", "label": "组别"},
                  "y": {"field": "response", "label": "响应", "unit": "a.u."},
                  "series": {"field": "condition", "order": ["A", "B"]},
                  "error": {"field": "se", "meaning": "standard error supplied in synthetic input"},
                  "sample_size": {"field": "n"},
                  "significance": {"field": "sig", "meaning": "symbols supplied in synthetic input; not recomputed"}},
        "output_stem": "synthetic-chart", "export": {"formats": ["png", "pdf"], "png_width": 960}
    }
    spec_path = root / "chart spec.json"
    dump(spec_path, chart_spec)
    svg, mapping = output / "synthetic-chart.svg", output / "synthetic-chart.mapping.json"
    png, pdf = output / "synthetic-chart.png", output / "synthetic-chart.pdf"
    run("grouped chart with real exports", ["chart", "--spec", str(spec_path), "--output", str(output), "--work", str(root / "work")],
        must_exist=[svg, mapping, png, pdf])
    verification = output / "synthetic-chart.verification.json"
    run("verify chart mapping and exports", ["verify", "--svg", str(svg), "--mapping", str(mapping), "--png", str(png), "--pdf", str(pdf), "--case-id", "synthetic-chart-001", "--output", str(verification)], must_exist=[verification])
    result = json.loads(result_path.read_text(encoding="utf-8"))
    result.update(status="partial", artifacts={"editable_source": svg.name, "preview": png.name,
                  "pdf": pdf.name, "mapping": mapping.name, "export": "synthetic-chart.export.json", "verification": verification.name},
                  sources=[{"file": csv_path.name, "sha256": sha256(csv_path), "note": "synthetic input"}],
                  uncertainty=["Visual and scientific review pending."], change_records=[])
    dump(result_path, result)
    result_check = output / "result-check.json"
    run("validate partial result contract and paths", ["validate-result", "--case", str(case_path), "--result", str(result_path),
        "--output-root", str(output), "--verification", str(verification), "--output", str(result_check)], must_exist=[result_check])
    result["status"] = "complete"
    dump(result_path, result)
    run("reject complete status before visual review", ["validate-result", "--case", str(case_path), "--result", str(result_path),
        "--output-root", str(output), "--verification", str(verification), "--output", str(output / "premature-complete-check.json")], expected=4)
    result["status"] = "partial"
    dump(result_path, result)
    run("repeat run refuses unintended overwrite", ["chart", "--spec", str(spec_path), "--output", str(output), "--work", str(root / "work")], expected=2)
    run("explicit overwrite is repeatable", ["chart", "--spec", str(spec_path), "--output", str(output), "--work", str(root / "work"), "--overwrite"],
        must_exist=[svg, png, pdf])
    # Reverify after the explicit repeat so hashes refer to the same run.
    run("reverify repeated chart", ["verify", "--svg", str(svg), "--mapping", str(mapping), "--png", str(png), "--pdf", str(pdf), "--case-id", "synthetic-chart-001", "--output", str(verification)])

    missing_column = dict(chart_spec)
    missing_column["chart"] = dict(chart_spec["chart"])
    missing_column["chart"]["y"] = {"field": "absent", "label": "Absent"}
    bad_spec = root / "missing-column.json"
    dump(bad_spec, missing_column)
    run("missing source column fails nonzero", ["chart", "--spec", str(bad_spec), "--output", str(root / "bad chart"), "--work", str(root / "work")], expected=2,
        must_exist=[root / "bad chart" / "script-status.json"])

    missing_font = json.loads(json.dumps(chart_spec))
    missing_font["style"] = {"font_family": "Definitely Missing Scientific Font 12345"}
    missing_font["export"] = {"formats": []}
    font_spec = root / "missing-font.json"
    dump(font_spec, missing_font)
    run("strict missing font saves editable partial", ["chart", "--spec", str(font_spec), "--output", str(root / "font failure"),
        "--work", str(root / "work"), "--strict-font"], expected=3,
        must_exist=[root / "font failure" / "synthetic-chart.svg", root / "font failure" / "synthetic-chart.mapping.json",
                    root / "font failure" / "script-status.json"])

    heat_csv = case_dir / "synthetic heatmap.csv"
    heat_csv.write_text("row,column,intensity\nR1,C1,0\nR1,C2,2\nR2,C1,4\nR2,C2,8\n", encoding="utf-8")
    heat_spec = {"case_id": "synthetic-heatmap-001", "source": {"path": "input materials/synthetic heatmap.csv"},
                 "chart": {"type": "heatmap", "title": "合成热图（非正式案例）",
                           "row": {"field": "row", "label": "行"}, "column": {"field": "column", "label": "列"},
                           "value": {"field": "intensity", "label": "强度", "unit": "a.u."}, "show_values": True},
                 "output_stem": "synthetic-heatmap", "export": {"formats": ["png", "pdf"], "png_width": 960}}
    heat_path = root / "heatmap spec.json"
    dump(heat_path, heat_spec)
    heat_output = root / "heatmap output"
    run("heatmap value to color mapping and exports", ["chart", "--spec", str(heat_path), "--output", str(heat_output), "--work", str(root / "work")],
        must_exist=[heat_output / "synthetic-heatmap.svg", heat_output / "synthetic-heatmap.png", heat_output / "synthetic-heatmap.pdf"])
    run("verify heatmap source values and colors", ["verify", "--svg", str(heat_output / "synthetic-heatmap.svg"),
        "--mapping", str(heat_output / "synthetic-heatmap.mapping.json"), "--png", str(heat_output / "synthetic-heatmap.png"),
        "--pdf", str(heat_output / "synthetic-heatmap.pdf"), "--case-id", "synthetic-heatmap-001", "--output", str(heat_output / "verification.json")])

    diagram_spec = {
        "case_id": "synthetic-diagram-001", "output_stem": "synthetic-diagram",
        "source_materials": [{"file": "invented-for-selftest", "note": "合成示例，非正式科学证据"}],
        "diagram": {"title": "合成关系示意图（非正式案例）", "width": 900, "height": 520,
            "nodes": [{"id": "ligand", "label": "配体 A", "x": 150, "y": 180, "evidence": {"synthetic": True}},
                      {"id": "receptor", "label": "受体 B", "x": 450, "y": 180, "evidence": {"synthetic": True}},
                      {"id": "response", "label": "响应 C", "x": 750, "y": 180, "evidence": {"synthetic": True}},
                      {"id": "inhibitor", "label": "抑制因子 D", "x": 450, "y": 390, "evidence": {"synthetic": True}}],
            "edges": [{"id": "activate-receptor", "source": "ligand", "target": "receptor", "type": "activation", "evidence": {"synthetic": True}},
                      {"id": "cause-response", "source": "receptor", "target": "response", "type": "causal", "evidence": {"synthetic": True}},
                      {"id": "inhibit-response", "source": "inhibitor", "target": "response", "type": "inhibition", "evidence": {"synthetic": True}}]},
        "export": {"formats": ["png", "pdf"], "png_width": 900}
    }
    diagram_path = root / "diagram spec.json"
    dump(diagram_path, diagram_spec)
    diagram_output = root / "diagram output"
    dsvg, dmapping = diagram_output / "synthetic-diagram.svg", diagram_output / "synthetic-diagram.mapping.json"
    run("activation inhibition diagram and exports", ["diagram", "--spec", str(diagram_path), "--output", str(diagram_output), "--work", str(root / "work")],
        must_exist=[dsvg, dmapping, diagram_output / "synthetic-diagram.png", diagram_output / "synthetic-diagram.pdf"])
    run("verify relation direction and marker symbols", ["verify", "--svg", str(dsvg), "--mapping", str(dmapping),
        "--png", str(diagram_output / "synthetic-diagram.png"), "--pdf", str(diagram_output / "synthetic-diagram.pdf"),
        "--case-id", "synthetic-diagram-001", "--output", str(diagram_output / "verification.json")])
    invalid_diagram = json.loads(json.dumps(diagram_spec))
    invalid_diagram["diagram"]["edges"][0]["target"] = "not-a-node"
    invalid_path = root / "invalid-diagram.json"
    dump(invalid_path, invalid_diagram)
    run("invalid relationship fails nonzero", ["diagram", "--spec", str(invalid_path), "--output", str(root / "bad diagram"), "--work", str(root / "work")], expected=2)

    original = root / "editable original.svg"
    original.write_text('''<svg xmlns="http://www.w3.org/2000/svg" width="480" height="240" viewBox="0 0 480 240">
<g id="panel-a"><text id="target-label" x="30" y="45" font-size="20">Old label</text><rect id="target-bar" x="30" y="80" width="150" height="60" fill="#4472C4"/></g>
<g id="untouched-panel"><text id="untouched-text" x="280" y="45">Keep me</text><circle id="untouched-circle" cx="330" cy="120" r="35" fill="#70AD47"/></g></svg>''', encoding="utf-8")
    edit_spec = {"case_id": "synthetic-edit-001", "input_svg": str(original), "output_stem": "edited-figure",
                 "changes": [{"id": "target-label", "action": "set_text", "value": "合成新标签", "evidence": {"synthetic": True}},
                             {"id": "target-label", "action": "set_attribute", "name": "font-family", "value": "Noto Sans CJK SC", "evidence": {"synthetic": True}},
                             {"id": "target-bar", "action": "set_attribute", "name": "fill", "value": "#ED7D31", "evidence": {"synthetic": True}}],
                 "export": {"formats": ["png", "pdf"], "png_width": 960}}
    edit_path = root / "edit spec.json"
    dump(edit_path, edit_spec)
    edit_output = root / "edit output"
    run("source preserving local SVG edit", ["edit", "--spec", str(edit_path), "--output", str(edit_output), "--work", str(root / "work")],
        must_exist=[edit_output / "edited-figure.svg", edit_output / "edited-figure.changes.json",
                    edit_output / "edited-figure.png", edit_output / "edited-figure.pdf"])
    changes = json.loads((edit_output / "edited-figure.changes.json").read_text(encoding="utf-8"))
    records.append({"name": "non-target semantic content unchanged", "ok": changes.get("non_target_semantic_unchanged") is True})
    run("verify edited SVG and exports", ["verify", "--svg", str(edit_output / "edited-figure.svg"),
        "--png", str(edit_output / "edited-figure.png"), "--pdf", str(edit_output / "edited-figure.pdf"),
        "--case-id", "synthetic-edit-001", "--output", str(edit_output / "verification.json")])
    broken = root / "broken.svg"
    broken.write_text("<svg><g></svg>", encoding="utf-8")
    run("invalid SVG render fails nonzero", ["render", "--svg", str(broken), "--output", str(root / "broken render"),
        "--format", "png"], expected=3, must_exist=[root / "broken render" / "script-status.json"])

    # Adversarial checks: valid-looking but incorrect artifacts must not pass.
    run("reject exports from a different SVG", ["verify", "--svg", str(svg), "--mapping", str(mapping),
        "--png", str(heat_output / "synthetic-heatmap.png"), "--pdf", str(heat_output / "synthetic-heatmap.pdf"),
        "--export", str(heat_output / "synthetic-heatmap.export.json"), "--case-id", "synthetic-chart-001",
        "--output", str(root / "mismatched-export-check.json")], expected=4)
    empty_mapping = json.loads(mapping.read_text(encoding="utf-8"))
    empty_mapping["marks"] = []
    empty_mapping_path = root / "empty-mapping.json"
    dump(empty_mapping_path, empty_mapping)
    run("reject empty source mapping", ["verify", "--svg", str(svg), "--mapping", str(empty_mapping_path),
        "--case-id", "synthetic-chart-001", "--output", str(root / "empty-mapping-check.json")], expected=4)

    # Moving an error bar away from its series center must be detected independently of Y endpoints.
    tampered_svg = root / "tampered-error.svg"
    tree = ET.parse(svg)
    svg_root = tree.getroot()
    ns = {"s": "http://www.w3.org/2000/svg"}
    error_node = svg_root.find(".//s:line[@id='mark-r00001-error']", ns)
    error_node.set("x1", "20")
    error_node.set("x2", "20")
    tree.write(tampered_svg, encoding="utf-8", xml_declaration=True)
    tampered_mapping = json.loads(mapping.read_text(encoding="utf-8"))
    tampered_mapping["svg"] = {"path": str(tampered_svg), "sha256": sha256(tampered_svg)}
    tampered_mapping_path = root / "tampered-error-mapping.json"
    dump(tampered_mapping_path, tampered_mapping)
    run("reject misaligned error bar X", ["verify", "--svg", str(tampered_svg), "--mapping", str(tampered_mapping_path),
        "--case-id", "synthetic-chart-001", "--output", str(root / "tampered-error-check.json")], expected=4)

    # Moving an arrow tip to the source endpoint must fail even if IDs and attributes remain plausible.
    direction_svg = root / "tampered-direction.svg"
    tree = ET.parse(dsvg)
    svg_root = tree.getroot()
    line = svg_root.find(".//s:line[@id='activate-receptor']", ns)
    arrow = svg_root.find(".//s:polygon[@id='activate-receptor-arrowhead']", ns)
    points = arrow.attrib["points"].split()
    points[0] = f"{line.attrib['x1']},{line.attrib['y1']}"
    arrow.set("points", " ".join(points))
    tree.write(direction_svg, encoding="utf-8", xml_declaration=True)
    direction_mapping = json.loads(dmapping.read_text(encoding="utf-8"))
    direction_mapping["svg"] = {"path": str(direction_svg), "sha256": sha256(direction_svg)}
    direction_mapping_path = root / "tampered-direction-mapping.json"
    dump(direction_mapping_path, direction_mapping)
    run("reject arrow tip at source instead of target", ["verify", "--svg", str(direction_svg), "--mapping", str(direction_mapping_path),
        "--case-id", "synthetic-diagram-001", "--output", str(root / "tampered-direction-check.json")], expected=4)

    group_edit = {"case_id": "synthetic-edit-001", "input_svg": str(original),
                  "changes": [{"id": "panel-a", "action": "set_attribute", "name": "transform",
                               "value": "translate(20 0)", "allow_geometry": True}]}
    group_edit_path = root / "group-edit.json"
    dump(group_edit_path, group_edit)
    run("reject container edit affecting non-target descendants", ["edit", "--spec", str(group_edit_path),
        "--output", str(root / "group edit"), "--work", str(root / "work")], expected=2)
    geometry_edit = {"case_id": "synthetic-edit-001", "input_svg": str(original),
                     "changes": [{"id": "target-bar", "action": "set_attribute", "name": "x", "value": "400"}]}
    geometry_edit_path = root / "geometry-edit.json"
    dump(geometry_edit_path, geometry_edit)
    run("reject undeclared geometry edit", ["edit", "--spec", str(geometry_edit_path),
        "--output", str(root / "geometry edit"), "--work", str(root / "work")], expected=2)

    tspan_svg = root / "tspan.svg"
    tspan_svg.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="300" height="100"><text id="combined" x="10" y="40" font-family="Noto Sans CJK SC">Old <tspan>visible</tspan></text><text id="keep" x="10" y="75">Keep</text></svg>', encoding="utf-8")
    tspan_spec = {"case_id": "synthetic-tspan-001", "input_svg": str(tspan_svg), "output_stem": "tspan-edited",
                  "changes": [{"id": "combined", "action": "set_text", "value": "New visible"}]}
    tspan_spec_path = root / "tspan-edit.json"
    dump(tspan_spec_path, tspan_spec)
    tspan_output = root / "tspan output"
    run("replace visible text including tspans", ["edit", "--spec", str(tspan_spec_path), "--output", str(tspan_output),
        "--work", str(root / "work"), "--strict-font"], must_exist=[tspan_output / "tspan-edited.svg"])
    tspan_text = (tspan_output / "tspan-edited.svg").read_text(encoding="utf-8")
    records.append({"name": "old tspan content removed and non-target kept", "ok": "Old" not in tspan_text and "<tspan" not in tspan_text and "New visible" in tspan_text and "Keep" in tspan_text})

    bad_font_edit = json.loads(json.dumps(edit_spec))
    bad_font_edit["export"] = {"formats": []}
    bad_font_edit["changes"][1]["value"] = "Definitely Missing Scientific Font 12345"
    bad_font_path = root / "bad-font-edit.json"
    dump(bad_font_path, bad_font_edit)
    run("strict font applies to SVG editing", ["edit", "--spec", str(bad_font_path), "--output", str(root / "bad font edit"),
        "--work", str(root / "work"), "--strict-font"], expected=3)

    duplicate_csv = case_dir / "duplicate.csv"
    duplicate_csv.write_text("group,condition,response\nA,X,1\nA,X,2\n", encoding="utf-8")
    duplicate_spec = {"case_id": "synthetic-duplicate-001", "source": {"path": "input materials/duplicate.csv"},
                      "chart": {"type": "bar", "x": {"field": "group"}, "y": {"field": "response"},
                                "series": {"field": "condition"}}}
    duplicate_path = root / "duplicate.json"
    dump(duplicate_path, duplicate_spec)
    run("reject overlapping duplicate category series bars", ["chart", "--spec", str(duplicate_path),
        "--output", str(root / "duplicate chart"), "--work", str(root / "work")], expected=2)
    nonzero_spec = json.loads(json.dumps(chart_spec))
    nonzero_spec["chart"]["y"]["min"] = 0.5
    nonzero_spec["export"] = {"formats": []}
    nonzero_path = root / "nonzero-baseline.json"
    dump(nonzero_path, nonzero_spec)
    run("reject nonzero bar baseline", ["chart", "--spec", str(nonzero_path), "--output", str(root / "nonzero chart"),
        "--work", str(root / "work")], expected=2)
    clipped_csv = case_dir / "clipped.csv"
    clipped_csv.write_text("x,y\n0,1\n1,10\n", encoding="utf-8")
    clipped_spec = {"case_id": "synthetic-clipped-001", "source": {"path": "input materials/clipped.csv"},
                    "chart": {"type": "scatter", "x": {"field": "x"}, "y": {"field": "y", "min": 0, "max": 5}}}
    clipped_path = root / "clipped.json"
    dump(clipped_path, clipped_spec)
    run("reject clipped scatter Y values", ["chart", "--spec", str(clipped_path), "--output", str(root / "clipped chart"),
        "--work", str(root / "work")], expected=2)

    closed_case = {"case_id": "synthetic-closed-001", "output_contract": {"type": "object",
                   "properties": {"case_id": {"type": "string"}, "status": {"type": "string", "enum": ["partial", "complete", "failed"]}},
                   "required": ["case_id", "status"], "additionalProperties": False}}
    closed_path = case_dir / "closed-case.json"
    dump(closed_path, closed_case)
    closed_result = root / "closed-result.json"
    run("closed contract initializes without extra fields", ["init-result", "--case", str(closed_path), "--output", str(closed_result)], must_exist=[closed_result])
    records.append({"name": "closed contract exact fields", "ok": set(json.loads(closed_result.read_text(encoding="utf-8"))) == {"case_id", "status"}})
    partial_no_limit = json.loads(result_path.read_text(encoding="utf-8"))
    partial_no_limit["status"] = "partial"
    partial_no_limit["uncertainty"] = []
    no_limit_path = output / "partial-without-limit.json"
    dump(no_limit_path, partial_no_limit)
    run("reject unexplained partial result", ["validate-result", "--case", str(case_path), "--result", str(no_limit_path),
        "--output-root", str(output), "--output", str(root / "partial-without-limit-check.json")], expected=4)
    outside_result = json.loads(result_path.read_text(encoding="utf-8"))
    outside_result["status"] = "partial"
    outside_result["artifacts"]["editable_source"] = str(original)
    outside_path = output / "outside-artifact.json"
    dump(outside_path, outside_result)
    run("reject artifact outside output root", ["validate-result", "--case", str(case_path), "--result", str(outside_path),
        "--output-root", str(output), "--output", str(root / "outside-artifact-check.json")], expected=4)

    # A renderer that returns success without writing a new file must not validate a stale target.
    fake_bin = root / "fake bin"
    fake_bin.mkdir()
    fake_convert = fake_bin / "convert"
    fake_convert.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    fake_convert.chmod(0o755)
    stale_output = root / "stale render"
    stale_output.mkdir()
    stale_png = stale_output / "stale.png"
    stale_png.write_bytes(png.read_bytes())
    stale_hash = sha256(stale_png)
    run("reject stale export when renderer writes nothing", ["render", "--svg", str(svg), "--output", str(stale_output),
        "--stem", "stale", "--format", "png", "--png-width", "960", "--overwrite"], expected=3,
        env={"PATH": str(fake_bin) + os.pathsep + os.environ.get("PATH", "")})
    records.append({"name": "stale target bytes preserved and not claimed as new", "ok": sha256(stale_png) == stale_hash})

    cap_svg = root / "tampered-cap.svg"
    tree = ET.parse(svg)
    svg_root = tree.getroot()
    for cap_id in ["mark-r00001-error-low-cap", "mark-r00001-error-high-cap"]:
        cap = svg_root.find(f".//s:line[@id='{cap_id}']", ns)
        cap.set("x1", str(float(cap.attrib["x1"]) + 70))
        cap.set("x2", str(float(cap.attrib["x2"]) + 70))
    tree.write(cap_svg, encoding="utf-8", xml_declaration=True)
    cap_mapping = json.loads(mapping.read_text(encoding="utf-8"))
    cap_mapping["svg"] = {"path": str(cap_svg), "sha256": sha256(cap_svg)}
    cap_mapping_path = root / "tampered-cap-mapping.json"
    dump(cap_mapping_path, cap_mapping)
    run("reject displaced error caps", ["verify", "--svg", str(cap_svg), "--mapping", str(cap_mapping_path),
        "--case-id", "synthetic-chart-001", "--output", str(root / "tampered-cap-check.json")], expected=4)

    flipped_svg = root / "flipped-arrow.svg"
    tree = ET.parse(dsvg)
    svg_root = tree.getroot()
    line = svg_root.find(".//s:line[@id='activate-receptor']", ns)
    arrow = svg_root.find(".//s:polygon[@id='activate-receptor-arrowhead']", ns)
    tip = tuple(map(float, arrow.attrib["points"].split()[0].split(",")))
    source = (float(line.attrib["x1"]), float(line.attrib["y1"]))
    target = (float(line.attrib["x2"]), float(line.attrib["y2"]))
    dx, dy = target[0] - source[0], target[1] - source[1]
    length = (dx * dx + dy * dy) ** 0.5
    ux, uy = dx / length, dy / length
    # Tip remains at target, but base is placed ahead of the target along the line.
    arrow.set("points", f"{tip[0]},{tip[1]} {tip[0] + ux * 13 + 5},{tip[1] + uy * 13} {tip[0] + ux * 13 - 5},{tip[1] + uy * 13}")
    tree.write(flipped_svg, encoding="utf-8", xml_declaration=True)
    flipped_mapping = json.loads(dmapping.read_text(encoding="utf-8"))
    flipped_mapping["svg"] = {"path": str(flipped_svg), "sha256": sha256(flipped_svg)}
    flipped_mapping_path = root / "flipped-arrow-mapping.json"
    dump(flipped_mapping_path, flipped_mapping)
    run("reject arrow with base ahead of target", ["verify", "--svg", str(flipped_svg), "--mapping", str(flipped_mapping_path),
        "--case-id", "synthetic-diagram-001", "--output", str(root / "flipped-arrow-check.json")], expected=4)

    css_edit = {"case_id": "synthetic-css-001", "input_svg": str(original),
                "changes": [{"id": "target-bar", "action": "set_attribute", "name": "style",
                             "value": "transform: translate(100px, 0)"}]}
    css_path = root / "css-edit.json"
    dump(css_path, css_edit)
    run("reject CSS geometry bypass", ["edit", "--spec", str(css_path), "--output", str(root / "css edit"),
        "--work", str(root / "work")], expected=2)
    css_edit["changes"][0]["value"] = "fill: red; /*comment*/ transform: translate(100px, 0)"
    css_comment_path = root / "css-comment-edit.json"
    dump(css_comment_path, css_edit)
    run("reject CSS geometry hidden by comments", ["edit", "--spec", str(css_comment_path), "--output", str(root / "css comment edit"),
        "--work", str(root / "work")], expected=2)
    blank_partial = json.loads(result_path.read_text(encoding="utf-8"))
    blank_partial["status"] = "partial"
    blank_partial["uncertainty"] = []
    blank_partial["errors"] = "   "
    blank_path = output / "blank-partial.json"
    dump(blank_path, blank_partial)
    run("reject whitespace-only partial explanation", ["validate-result", "--case", str(case_path), "--result", str(blank_path),
        "--output-root", str(output), "--output", str(root / "blank-partial-check.json")], expected=4)

    inherited_svg = root / "inherited-font.svg"
    inherited_svg.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="300" height="100" font-family="Noto Sans CJK SC"><text id="inherited" x="10" y="40">Old</text></svg>', encoding="utf-8")
    inherited_spec = {"case_id": "synthetic-inherited-font-001", "input_svg": str(inherited_svg),
                      "changes": [{"id": "inherited", "action": "set_text", "value": "New"}]}
    inherited_path = root / "inherited-font.json"
    dump(inherited_path, inherited_spec)
    run("accept verified inherited SVG font in strict edit", ["edit", "--spec", str(inherited_path),
        "--output", str(root / "inherited font output"), "--work", str(root / "work"), "--strict-font"])

    alias_output = root / "alias output"
    alias_output.mkdir()
    alias_target = root / "alias-target.png"
    alias_target.write_bytes(png.read_bytes())
    alias_png = alias_output / "alias.png"
    alias_png.symlink_to(alias_target)
    run("render overwrites alias itself without export path mismatch", ["render", "--svg", str(svg), "--output", str(alias_output),
        "--stem", "alias", "--format", "png", "--png-width", "960", "--overwrite"], must_exist=[alias_png])
    run("verify export after symlink replacement", ["verify", "--svg", str(svg), "--mapping", str(mapping), "--png", str(alias_png),
        "--export", str(alias_output / "alias.export.json"), "--case-id", "synthetic-chart-001",
        "--output", str(root / "alias-check.json")])

    # Second-round regression cases for independently reproduced baseline defects.
    run("reject generated data SVG when mapping is omitted", ["verify", "--svg", str(svg),
        "--case-id", "synthetic-chart-001", "--output", str(root / "mapping-required-check.json")], expected=4)

    mappingless_result = json.loads(result_path.read_text(encoding="utf-8"))
    mappingless_result["status"] = "complete"
    mappingless_result["artifacts"] = dict(mappingless_result["artifacts"])
    mappingless_result["artifacts"].pop("mapping", None)
    mappingless_path = output / "complete-without-mapping.json"
    mappingless_check = root / "complete-without-mapping-check.json"
    dump(mappingless_path, mappingless_result)
    run("reject complete result that omits required mapping", ["validate-result", "--case", str(case_path),
        "--result", str(mappingless_path), "--output-root", str(output), "--verification", str(verification),
        "--output", str(mappingless_check)], expected=4)
    mappingless_issues = json.loads(mappingless_check.read_text(encoding="utf-8"))["issues"]
    records.append({"name": "missing mapping rejection is explicit", "ok": any("mapping" in issue.lower() for issue in mappingless_issues)})

    long_csv = case_dir / "long-label.csv"
    long_csv.write_text("group,response\n" + "A" * 150 + ",1\nB,2\n", encoding="utf-8")
    long_spec = {"case_id": "synthetic-long-label-001", "source": {"path": "input materials/long-label.csv"},
                 "chart": {"type": "bar", "x": {"field": "group"}, "y": {"field": "response"}},
                 "output_stem": "long-label", "export": {"formats": []}}
    long_path = root / "long-label.json"
    dump(long_path, long_spec)
    run("reject labels whose rotated bounds leave the canvas", ["chart", "--spec", str(long_path),
        "--output", str(root / "long label chart"), "--work", str(root / "work")], expected=2)
    invalid_text_svg = root / "out-of-canvas-text.svg"
    invalid_text_svg.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="300" height="100"><text id="clipped" x="150" y="70" text-anchor="end" font-size="15" transform="rotate(-35 150 70)">' + "A" * 150 + '</text></svg>', encoding="utf-8")
    run("verify rejects rotated text outside canvas", ["verify", "--svg", str(invalid_text_svg),
        "--case-id", "synthetic-clipped-text-001", "--output", str(root / "clipped-text-check.json")], expected=4)

    signed_csv = case_dir / "signed-axis.csv"
    signed_csv.write_text("x,y\n0,-1\n1,1\n", encoding="utf-8")
    signed_spec = {"case_id": "synthetic-signed-axis-001", "source": {"path": "input materials/signed-axis.csv"},
                   "chart": {"type": "scatter", "title": "Signed synthetic axis", "x": {"field": "x"}, "y": {"field": "y"}},
                   "output_stem": "signed-axis", "export": {"formats": []}}
    signed_path = root / "signed-axis.json"
    dump(signed_path, signed_spec)
    signed_output = root / "signed axis output"
    run("generate positive and negative ticks without ID collisions", ["chart", "--spec", str(signed_path),
        "--output", str(signed_output), "--work", str(root / "work")],
        must_exist=[signed_output / "signed-axis.svg", signed_output / "signed-axis.mapping.json"])
    run("verify signed axis mapping and unique IDs", ["verify", "--svg", str(signed_output / "signed-axis.svg"),
        "--mapping", str(signed_output / "signed-axis.mapping.json"), "--case-id", "synthetic-signed-axis-001",
        "--output", str(signed_output / "verification.json")])

    string_case = {"case_id": "synthetic-string-uncertainty-001", "output_contract": {"type": "object",
        "properties": {"case_id": {"type": "string"}, "status": {"type": "string"},
                       "uncertainty": {"type": "string"}},
        "required": ["case_id", "status", "uncertainty"], "additionalProperties": False}}
    string_case_path = case_dir / "string-uncertainty-case.json"
    dump(string_case_path, string_case)
    string_result = root / "string-uncertainty-result.json"
    run("initialize string-typed uncertainty without changing its schema", ["init-result", "--case", str(string_case_path),
        "--output", str(string_result)], must_exist=[string_result])
    run("validate initialized string-typed partial result", ["validate-result", "--case", str(string_case_path),
        "--result", str(string_result), "--output-root", str(root), "--output", str(root / "string-uncertainty-check.json")])

    nested_case = {"case_id": "synthetic-nested-output-001", "output_contract": {"type": "object",
        "properties": {"case_id": {"type": "string"}, "status": {"type": "string"},
                       "uncertainty": {"type": "string"},
                       "outputs": {"type": "object", "properties": {"figure": {"type": "object",
                           "properties": {"file": {"type": "string"}}, "required": ["file"]}},
                       "required": ["figure"]}},
        "required": ["case_id", "status", "uncertainty", "outputs"], "additionalProperties": False}}
    nested_case_path = case_dir / "nested-output-case.json"
    dump(nested_case_path, nested_case)
    nested_result = root / "nested-output-result.json"
    dump(nested_result, {"case_id": nested_case["case_id"], "status": "partial",
                         "uncertainty": "The declared figure has not been generated.",
                         "outputs": {"figure": {"file": "does-not-exist.svg"}}})
    nested_check = root / "nested-output-check.json"
    run("reject missing nested outputs.figure.file artifact", ["validate-result", "--case", str(nested_case_path),
        "--result", str(nested_result), "--output-root", str(root), "--output", str(nested_check)], expected=4)
    records.append({"name": "nested missing artifact is specifically reported", "ok": bool(json.loads(nested_check.read_text(encoding="utf-8"))["missing_paths"])})

    legacy_verification = json.loads(verification.read_text(encoding="utf-8"))
    legacy_verification["mapping_checks"].pop("required", None)
    legacy_verification.pop("mapping", None)
    legacy_verification.pop("mapping_sha256", None)
    legacy_verification_path = output / "legacy-verification.json"
    dump(legacy_verification_path, legacy_verification)
    legacy_check = root / "legacy-complete-without-mapping-check.json"
    run("legacy verification cannot bypass mapping declaration", ["validate-result", "--case", str(case_path),
        "--result", str(mappingless_path), "--output-root", str(output), "--verification", str(legacy_verification_path),
        "--output", str(legacy_check)], expected=4)
    records.append({"name": "legacy mapping bypass rejection is explicit",
                    "ok": any("mapping" in issue.lower() for issue in json.loads(legacy_check.read_text(encoding="utf-8"))["issues"])})

    relative_font_svg = root / "relative-font.svg"
    relative_font_svg.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="300" height="100"><text id="relative" x="20" y="40" font-size="1em">Old</text><rect id="keep" x="20" y="55" width="30" height="20"/></svg>', encoding="utf-8")
    relative_edit = {"case_id": "synthetic-relative-font-001", "input_svg": str(relative_font_svg),
                     "output_stem": "relative-edited", "changes": [{"id": "relative", "action": "set_text", "value": "New"}], "export": {"formats": []}}
    relative_path = root / "relative-font.json"
    dump(relative_path, relative_edit)
    relative_output = root / "relative font output"
    run("accept relative font units during source-preserving edit", ["edit", "--spec", str(relative_path),
        "--output", str(relative_output), "--work", str(root / "work")], must_exist=[relative_output / "relative-edited.svg"])
    run("verify ordinary SVG with relative font units", ["verify", "--svg", str(relative_output / "relative-edited.svg"),
        "--case-id", "synthetic-relative-font-001", "--output", str(relative_output / "verification.json")])

    fields_case = {"case_id": "synthetic-fields-string-001", "output_contract": {"fields": {
        "case_id": {"type": "string"}, "status": {"type": "string"}, "uncertainty": {"type": "string"}}}}
    fields_case_path = case_dir / "fields-string-case.json"
    dump(fields_case_path, fields_case)
    fields_result = root / "fields-string-result.json"
    run("fields-object contract preserves string uncertainty", ["init-result", "--case", str(fields_case_path),
        "--output", str(fields_result)], must_exist=[fields_result])
    records.append({"name": "fields-object uncertainty is actually a string",
                    "ok": isinstance(json.loads(fields_result.read_text(encoding="utf-8"))["uncertainty"], str)})

    detached_dir = root / "detached edit"
    detached_dir.mkdir()
    detached_svg = detached_dir / "edited-figure.svg"
    detached_svg.write_bytes((edit_output / "edited-figure.svg").read_bytes())
    run("reject edited SVG detached from its change record", ["verify", "--svg", str(detached_svg),
        "--case-id", "synthetic-edit-001", "--output", str(detached_dir / "verification.json")], expected=4)

    edit_case = json.loads(json.dumps(case))
    edit_case["case_id"] = "synthetic-edit-001"
    edit_case_path = case_dir / "edit-case.json"
    dump(edit_case_path, edit_case)
    incomplete_edit_result = {"case_id": "synthetic-edit-001", "status": "complete",
        "artifacts": {"editable_source": "edited-figure.svg", "preview": "edited-figure.png",
                      "pdf": "edited-figure.pdf", "export": "edited-figure.export.json",
                      "verification": "verification.json"},
        "sources": [{"file": str(original), "sha256": sha256(original)}],
        "uncertainty": ["Visual review pending in this negative test."], "change_records": []}
    incomplete_edit_path = edit_output / "complete-without-change-record.json"
    incomplete_edit_check = root / "complete-without-change-record-check.json"
    dump(incomplete_edit_path, incomplete_edit_result)
    run("reject complete edit without declared change record", ["validate-result", "--case", str(edit_case_path),
        "--result", str(incomplete_edit_path), "--output-root", str(edit_output),
        "--verification", str(edit_output / "verification.json"), "--output", str(incomplete_edit_check)], expected=4)
    records.append({"name": "missing change record rejection is explicit",
                    "ok": any("change record" in issue.lower() for issue in json.loads(incomplete_edit_check.read_text(encoding="utf-8"))["issues"])})

    summary = {"synthetic_only": True, "formal_cases_used": False, "root": str(root),
               "passed": sum(bool(record["ok"]) for record in records), "total": len(records), "tests": records}
    dump(root / "selftest-summary.json", summary)
    print(json.dumps({"passed": summary["passed"], "total": summary["total"], "root": str(root),
                      "all_ok": summary["passed"] == summary["total"]}, ensure_ascii=False, indent=2))
    return 0 if summary["passed"] == summary["total"] else 1


if __name__ == "__main__":
    sys.exit(main())
