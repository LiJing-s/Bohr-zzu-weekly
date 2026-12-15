#!/usr/bin/env python3
"""Ephemeral functional smoke test; never writes test fixtures into the skill.

The test deliberately stops before visual approval. Inspect pages/*.png, write
visual_review.json from real observations, then run pptx_adapter.py finalize.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from PIL import Image, ImageDraw
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pptx.util import Inches

ROOT = Path(__file__).resolve().parents[1]
ADAPTER = ROOT / "scripts" / "pptx_adapter.py"


def write_json(path: Path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def run(case: Path, work: Path, output: Path, stage: str, expected=0):
    command = [sys.executable, str(ADAPTER), "--work", str(work), "--output", str(output), stage]
    if stage == "prepare":
        command += ["--case", str(case / "case.json"), "--task", str(case / "task.md")]
    proc = subprocess.run(command, text=True, capture_output=True, check=False)
    print(f"[{stage}] rc={proc.returncode}\n{proc.stdout.strip()}\n{proc.stderr.strip()}")
    if proc.returncode != expected:
        raise RuntimeError(f"Unexpected return code for {stage}: {proc.returncode}, expected {expected}")
    return proc


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, help="New temporary directory; default is a unique mkdtemp directory")
    args = parser.parse_args()
    root = args.root.resolve() if args.root else Path(tempfile.mkdtemp(prefix="academic-skill-smoke-"))
    if root.exists() and any(root.iterdir()):
        raise SystemExit(f"Refusing nonempty test directory: {root}")
    case, work, output = root / "case", root / "work", root / "output"
    case.mkdir(parents=True, exist_ok=True)
    template = case / "template.pptx"
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333333), Inches(7.5)
    sample = prs.slides.add_slide(prs.slide_layouts[0])
    sample.shapes.title.text = "SOURCE TEMPLATE SAMPLE — MUST BE REMOVED"
    prs.save(template)
    source_text = "SYNTHETIC SMOKE-TEST SOURCE — NOT RESEARCH DATA\n\nThe reversible reaction reaches 42% conversion under the reference condition.\nFigure 1 shows the schematic three-step process.\n"
    (case / "source.md").write_text(source_text, encoding="utf-8")
    image = Image.new("RGB", (1200, 600), "#F4F6F8")
    draw = ImageDraw.Draw(image)
    for index, color in enumerate(("#246B8E", "#4E9A79", "#D78B32")):
        x0 = 80 + index * 360
        draw.rounded_rectangle((x0, 170, x0 + 250, 400), radius=24, fill=color)
        draw.text((x0 + 95, 265), str(index + 1), fill="white")
    draw.text((70, 40), "SYNTHETIC FIGURE — NOT RESEARCH DATA", fill="#222222")
    image.save(case / "figure.png")
    (case / "task.md").write_text("Synthetic adapter self-test. No official case or benchmark data.\n", encoding="utf-8")
    write_json(case / "case.json", {"case_id": "synthetic-smoke", "inputs": {"template_path": "template.pptx", "source_materials": ["source.md"], "figure": "figure.png"}, "output_contract": {"properties": {"case_id": {"type": "string"}, "pptx_path": {"type": "string"}, "pdf_path": {"type": "string"}, "page_count": {"type": "integer"}, "evidence_status": {"type": "string"}}}})
    plan = {
        "case_id": "synthetic-smoke",
        "task_type": "template_application",
        "title": "Synthetic template adaptation",
        "footer": "Synthetic smoke test · not research data",
        "max_slides": 6,
        "slides": [
            {"id": "S01", "kind": "cover", "title": "Template adaptation smoke test", "subtitle": "Synthetic content only", "evidence_refs": ["E1"], "blocks": []},
            {"id": "S02", "kind": "content", "title": "Evidence-bound finding", "evidence_refs": ["E1"], "blocks": [{"type": "bullets", "label": "Observed in the synthetic source", "items": ["The reference condition is stated explicitly.", "Conversion is reported as 42%."]}]},
            {"id": "S03", "kind": "mixed", "title": "Figure adaptation without distortion", "evidence_refs": ["E1", "E2"], "blocks": [{"type": "text", "label": "Interpretation", "text": "The figure is schematic and the source is synthetic."}, {"type": "figure", "path": "figure.png", "caption": "Figure 1. Synthetic three-step process.", "fit": "contain", "evidence_refs": ["E2"]}]},
            {"id": "S04", "kind": "closing", "title": "Limits and next check", "subtitle": "Inspect every rendered page before finalization", "evidence_refs": ["E1"], "blocks": []},
        ],
        "evidence": [{"id": "E1", "source": "source.md", "locator": "paragraph 2", "quote": "42% conversion under the reference condition"}, {"id": "E2", "source": "source.md", "locator": "Figure 1", "quote": "Figure 1 shows the schematic three-step process", "figure": "figure.png"}],
        "uncertainty": ["Synthetic fixture tests mechanics only and makes no scientific claim."],
        "result_fields": {"evidence_status": "source-bound synthetic example"},
    }
    write_json(work / "deck_plan.json", plan)
    run(case, work, output, "prepare")
    run(case, work, output, "build")
    run(case, work, output, "export")
    export_check = json.loads((output / "export_check.json").read_text(encoding="utf-8"))
    if not export_check["all_auto_checks_pass"]:
        failures = [{"page": p["page"], "diff": p["pptx_pdf_diff"], "image_missing": p["image_missing"]} for p in export_check["pages"] if not p["auto_check"]]
        raise RuntimeError("Automatic export gates failed: " + json.dumps(failures, ensure_ascii=False))
    # The visual gate must reject automatic self-approval.
    run(case, work, output, "finalize", expected=2)
    if (output / "result.json").exists():
        raise RuntimeError("Visual gate failed: result.json was written without visual_review.json")
    generated = Presentation(str(output / "synthetic-smoke.pptx"))
    assert len(generated.slides) == 4
    assert any(shape.has_text_frame and "42%" in shape.text for slide in generated.slides for shape in slide.shapes)
    assert not any(shape.has_text_frame and "MUST BE REMOVED" in shape.text for slide in generated.slides for shape in slide.shapes)
    layout_map = json.loads((output / "content_layout_map.json").read_text(encoding="utf-8"))
    assert layout_map["template_slides_removed"] == 1
    assert all(page["placeholder_inherited"] for page in layout_map["slides"])
    pictures = [shape for shape in generated.slides[2].shapes if shape.shape_type == MSO_SHAPE_TYPE.PICTURE]
    assert len(pictures) == 1
    assert abs((pictures[0].width / pictures[0].height) - 2.0) < 0.001
    assert len(list((output / "pages").glob("*.png"))) == 4
    # Repeat planning and generation in a new work directory; compare canonical artifacts.
    work2, output2 = root / "work-rerun", root / "output-rerun"
    write_json(work2 / "deck_plan.json", plan)
    run(case, work2, output2, "prepare")
    run(case, work2, output2, "build")
    for name in ("template_spec.json", "deck_plan.json"):
        a = json.loads((output / name).read_text(encoding="utf-8"))
        b = json.loads((output2 / name).read_text(encoding="utf-8"))
        assert a == b, f"Non-deterministic {name}"
    print(json.dumps({"ok": True, "root": str(root), "rendered_pages": str(output / "pages"), "visual_review_required": str(work / "visual_review.json"), "reproducible": ["template_spec.json", "deck_plan.json"], "note": "Automated smoke checks passed; no visual approval or benchmark effect is claimed."}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
