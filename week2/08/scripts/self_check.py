#!/usr/bin/env python3
"""Validate this Skill and run a synthetic, explicitly non-benchmark fixture."""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Any

from pptx import Presentation
from pptx.util import Inches


def run(command: list[str], expected: set[int] = {0}) -> subprocess.CompletedProcess[str]:
    completed = subprocess.run(command, text=True, capture_output=True, encoding="utf-8", errors="replace")
    if completed.returncode not in expected:
        raise AssertionError(f"Command returned {completed.returncode}, expected {sorted(expected)}: {' '.join(command)}\nSTDOUT:\n{completed.stdout}\nSTDERR:\n{completed.stderr}")
    return completed


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def parse_frontmatter(text: str) -> dict[str, str]:
    if not text.startswith("---\n"):
        raise AssertionError("SKILL.md must start with YAML frontmatter")
    end = text.find("\n---\n", 4)
    if end < 0:
        raise AssertionError("Unclosed YAML frontmatter")
    lines = text[4:end].splitlines()
    result: dict[str, str] = {}
    for line in lines:
        if not line.strip():
            continue
        match = re.match(r"^(name|description):\s*(.+)$", line)
        if not match:
            raise AssertionError(f"Only name/description scalar frontmatter allowed; offending line: {line}")
        result[match.group(1)] = match.group(2).strip().strip('"').strip("'")
    if set(result) != {"name", "description"}:
        raise AssertionError("Frontmatter requires exactly name and description")
    return result


def structural_checks(skill_dir: Path) -> dict[str, Any]:
    files = [path for path in skill_dir.rglob("*") if path.is_file()]
    if any(path.is_symlink() for path in skill_dir.rglob("*")):
        raise AssertionError("Symlinks are prohibited")
    if len(files) > 50:
        raise AssertionError(f"Too many files: {len(files)}")
    sizes = {str(path.relative_to(skill_dir)): path.stat().st_size for path in files}
    for name, size in sizes.items():
        if size > 500 * 1024:
            raise AssertionError(f"File exceeds 500KB: {name}")
        path = skill_dir / name
        path.read_text(encoding="utf-8")
    total = sum(sizes.values())
    if total > 2 * 1024 * 1024:
        raise AssertionError(f"Total size exceeds 2MB: {total}")
    forbidden_suffixes = {".pptx", ".pdf", ".png", ".jpg", ".jpeg", ".gif", ".zip", ".pyc"}
    for path in files:
        if path.suffix.lower() in forbidden_suffixes:
            raise AssertionError(f"Binary/test output is not allowed in the Skill package: {path}")
    metadata = parse_frontmatter((skill_dir / "SKILL.md").read_text(encoding="utf-8"))
    if metadata["name"] != skill_dir.name or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", metadata["name"]):
        raise AssertionError("Skill name must match lowercase kebab-case directory")
    triggers = ["学术汇报", "幻灯片", "演示文稿", "论文转 PPT", "内容组织", "组会", "答辩", "评审", "生成", "编辑"]
    missing_triggers = [word for word in triggers if word not in metadata["description"]]
    if missing_triggers:
        raise AssertionError(f"Description lacks trigger terms: {missing_triggers}")
    required = [
        "references/goal_template.json", "references/audience_profile_schema.json", "references/outline_template.json",
        "references/deck_plan_schema.json", "references/evidence_map_schema.json", "references/qa_prep_schema.json",
        "references/export_check_schema.json", "references/narrative_guide.md", "references/speaker_notes_guide.md",
        "references/template_handling.md", "references/usage.md", "references/minimal_example.md",
        "scripts/generator_template.py", "scripts/check_deck.py", "scripts/prepare_case.py", "scripts/render_deck.py",
        "scripts/reproducibility.py", "scripts/finalize_case.py", "assets/narrative_patterns.json",
    ]
    for relative in required:
        if not (skill_dir / relative).is_file():
            raise AssertionError(f"Missing resource: {relative}")
    json_files = [path for path in files if path.suffix.lower() == ".json"]
    for path in json_files:
        json.loads(path.read_text(encoding="utf-8"))
    for path in [path for path in files if path.suffix.lower() == ".py"]:
        compile(path.read_text(encoding="utf-8"), str(path), "exec")
    return {"file_count": len(files), "total_bytes": total, "json_resources": len(json_files), "frontmatter": metadata, "sha256": {str(path.relative_to(skill_dir)): sha256_file(path) for path in files}}


def make_slide(page: int, role: str, claim: str, bullet: str, evidence_id: str, source_ref: str, strength: str = "medium") -> dict[str, Any]:
    return {
        "page_index": page,
        "action": "new",
        "role": role,
        "claim": claim,
        "bullets": [{"text": bullet, "evidence_ids": [evidence_id]}] if bullet else [],
        "evidence_ids": [evidence_id],
        "visual": {"asset_path": None, "source_ref": None, "caption": "", "alt_text": "", "status": "not_needed"},
        "notes": {
            "transition": f"Synthetic transition for page {page}: connect the preceding decision to this claim.",
            "emphasis": f"Synthetic oral emphasis for page {page}: explain scope and comparison rather than reading the slide.",
            "backup_evidence": f"Synthetic backup: consult {source_ref}; no additional scientific claim is made.",
        },
        "duration_seconds": 45,
        "layout_name": "Title and Content",
        "evidence_strength": strength,
        "on_slide_source": source_ref,
    }


def write_synthetic_xlsx(path: Path) -> None:
    files = {
        "[Content_Types].xml": "<?xml version=\"1.0\" encoding=\"UTF-8\"?><Types xmlns=\"http://schemas.openxmlformats.org/package/2006/content-types\"><Default Extension=\"rels\" ContentType=\"application/vnd.openxmlformats-package.relationships+xml\"/><Default Extension=\"xml\" ContentType=\"application/xml\"/><Override PartName=\"/xl/workbook.xml\" ContentType=\"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml\"/><Override PartName=\"/xl/worksheets/sheet1.xml\" ContentType=\"application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml\"/><Override PartName=\"/xl/sharedStrings.xml\" ContentType=\"application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml\"/></Types>",
        "_rels/.rels": "<?xml version=\"1.0\" encoding=\"UTF-8\"?><Relationships xmlns=\"http://schemas.openxmlformats.org/package/2006/relationships\"><Relationship Id=\"rId1\" Type=\"http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument\" Target=\"xl/workbook.xml\"/></Relationships>",
        "xl/workbook.xml": "<?xml version=\"1.0\" encoding=\"UTF-8\"?><workbook xmlns=\"http://schemas.openxmlformats.org/spreadsheetml/2006/main\" xmlns:r=\"http://schemas.openxmlformats.org/officeDocument/2006/relationships\"><sheets><sheet name=\"Synthetic\" sheetId=\"1\" r:id=\"rId1\"/></sheets></workbook>",
        "xl/_rels/workbook.xml.rels": "<?xml version=\"1.0\" encoding=\"UTF-8\"?><Relationships xmlns=\"http://schemas.openxmlformats.org/package/2006/relationships\"><Relationship Id=\"rId1\" Type=\"http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet\" Target=\"worksheets/sheet1.xml\"/><Relationship Id=\"rId2\" Type=\"http://schemas.openxmlformats.org/officeDocument/2006/relationships/sharedStrings\" Target=\"sharedStrings.xml\"/></Relationships>",
        "xl/sharedStrings.xml": "<?xml version=\"1.0\" encoding=\"UTF-8\"?><sst xmlns=\"http://schemas.openxmlformats.org/spreadsheetml/2006/main\" count=\"2\" uniqueCount=\"2\"><si><t>Metric</t></si><si><t>Count</t></si></sst>",
        "xl/worksheets/sheet1.xml": "<?xml version=\"1.0\" encoding=\"UTF-8\"?><worksheet xmlns=\"http://schemas.openxmlformats.org/spreadsheetml/2006/main\"><sheetData><row r=\"1\"><c r=\"A1\" t=\"s\"><v>0</v></c><c r=\"B1\" t=\"s\"><v>1</v></c></row><row r=\"2\"><c r=\"A2\"><v>4</v></c><c r=\"B2\"><v>5</v></c></row></sheetData></worksheet>",
    }
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(name, content)


def make_fixture(root: Path) -> tuple[Path, Path, Path]:
    input_root = root / "input"
    work = root / "work"
    output = root / "output"
    input_root.mkdir(parents=True, exist_ok=True)
    case = {
        "case_id": "synthetic-demo",
        "presentation_type": "group_meeting",
        "audience": "Synthetic project group with general methods knowledge",
        "goal": "Demonstrate traceable organization only",
        "duration_minutes": 5,
        "slide_limit": 5,
        "template_path": str(input_root / "template.pptx"),
        "output_contract": {
            "editable_deck": "PPTX", "rendered_pdf": "PDF", "rendered_pngs": "PNG",
            "goal": "JSON", "audience": "JSON", "outline": "JSON", "deck_plan": "JSON",
            "evidence_map": "JSON", "qa_prep": "JSON", "export_check": "JSON", "reproducibility_record": "JSON",
            "sources": "JSON", "artifacts": "JSON", "reproducibility": "JSON"
        },
    }
    write_json(input_root / "case.json", case)
    (input_root / "task.md").write_text("# Synthetic self-test\nThis is not a formal benchmark case.\n", encoding="utf-8")
    source_text = (
        "Synthetic Study Record\n"
        "Section 1. We need to classify two synthetic input types because the baseline route cannot distinguish them.\n"
        "Section 2. The demonstration method applies a fixed rule to each input.\n"
        "Section 3. In this synthetic example, 4 of 5 inputs were classified correctly under the demonstration condition.\n"
        "Section 4. The example uses only 5 inputs and does not establish real-world performance.\n"
    )
    (input_root / "paper.txt").write_text(source_text, encoding="utf-8")
    import fitz  # type: ignore
    pdf = fitz.open()
    first_page = pdf.new_page()
    first_page.insert_textbox(fitz.Rect(54, 54, 540, 740), "Synthetic PDF Source\nSection A. This two-page PDF tests actual extraction and rendering only.", fontsize=11)
    second_page = pdf.new_page()
    second_page.insert_textbox(fitz.Rect(54, 54, 540, 740), "Section B. No benchmark or real scientific data are present.\nFigure 1 is a synthetic label, not experimental evidence.", fontsize=11)
    pdf.save(input_root / "source.pdf")
    pdf.close()
    write_synthetic_xlsx(input_root / "table.xlsx")
    template = Presentation()
    template.save(input_root / "template.pptx")
    return input_root, work, output


def slide_text(slide: Any) -> str:
    return "\n".join(shape.text for shape in slide.shapes if getattr(shape, "has_text_frame", False))


def functional_checks(skill_dir: Path, root: Path) -> dict[str, Any]:
    input_root, work, output = make_fixture(root)
    scripts = skill_dir / "scripts"
    case_path = input_root / "case.json"
    run([sys.executable, str(scripts / "prepare_case.py"), "--case", str(case_path), "--input-root", str(input_root), "--work", str(work), "--output", str(output), "--render-pdfs"])
    manifest = json.loads((work / "source_manifest.json").read_text(encoding="utf-8"))
    pdf_source = next(item for item in manifest if item["relative_path"] == "source.pdf")
    if pdf_source["status"] != "ok" or len(pdf_source["pages"]) != 2 or not all(page["rendered_png"] for page in pdf_source["pages"]):
        raise AssertionError("Real synthetic PDF extraction/page rendering failed")
    xlsx_source = next(item for item in manifest if item["relative_path"] == "table.xlsx")
    xlsx_records = [json.loads(line) for line in (work / "source_index.jsonl").read_text(encoding="utf-8").splitlines() if json.loads(line)["locator"]["source_id"] == xlsx_source["source_id"]]
    if xlsx_source["status"] != "ok" or len(xlsx_records) != 1 or "Metric\tCount\n4\t5" not in xlsx_records[0]["text"]:
        raise AssertionError("Standard-library XLSX raw-cell extraction failed")
    source_id = next(item["source_id"] for item in manifest if item["relative_path"] == "paper.txt")
    goal = {"schema_version": "1.0", "case_id": "synthetic-demo", "presentation_type": "group_meeting", "objective": "Test deterministic organization", "target_outcome": "A reviewer can trace every synthetic claim", "completion_signals": ["All five pages mapped"], "duration_minutes": 5, "qa_minutes": 1, "speaking_seconds_budget": 225, "slide_limit": 5, "success_criteria": ["Editable and traceable"], "constraint_sources": ["synthetic case.json"], "assumptions": [], "uncertainties": []}
    audience = {"case_id": "synthetic-demo", "audience_label": "Synthetic project group", "prior_knowledge": [{"statement": "General methods knowledge", "basis": "input"}], "concerns": ["Traceability"], "likely_challenges": ["Is the example generalizable?"], "terminology_policy": {"keep_original": ["input"], "explain": ["synthetic"], "avoid_unsupported_simplification": True}, "background_share": 0.2, "evidence_depth": "balanced", "adaptation_decisions": [{"decision": "Keep source limits visible", "reason": "Synthetic data cannot support generalization", "affected_pages": [5]}], "assumptions": []}
    outline = {"schema_version": "1.0", "case_id": "synthetic-demo", "research_question": {"statement": "Classify two synthetic input types", "source_refs": ["Section 1"]}, "gap_or_need": {"statement": "Synthetic baseline cannot distinguish them", "source_refs": ["Section 1"]}, "methods": [{"statement": "Apply a fixed rule", "source_refs": ["Section 2"]}], "key_results": [{"statement": "4 of 5 correct", "source_refs": ["Section 3"]}], "limitations": [{"statement": "Only 5 synthetic inputs", "source_refs": ["Section 4"]}], "conclusions": [], "negative_or_null_results": [], "narrative_thesis": "Traceability test only", "source_coverage": ["paper.txt"], "uncertainties": ["No real-world scientific claim"]}
    write_json(work / "goal.json", goal)
    write_json(work / "audience_profile.json", audience)
    write_json(work / "outline.json", outline)

    refs = {1: "Title, PDF p. 1", 2: "Section 1, PDF p. 1", 3: "Section 2, PDF p. 1", 4: "Section 3, PDF p. 1", 5: "Section 4, PDF p. 1"}
    slides = [
        make_slide(1, "title", "Synthetic evidence-linked presentation workflow", "Synthetic fixture only; no real research claim", "E001", refs[1]),
        make_slide(2, "question", "The synthetic baseline cannot distinguish two input types", "Two synthetic input types require distinct handling", "E002", refs[2]),
        make_slide(3, "method", "A fixed rule is applied to each synthetic input", "The demonstration uses one fixed rule", "E003", refs[3]),
        make_slide(4, "result", "The synthetic demonstration classified 4 of 5 inputs correctly", "Demonstration condition only; preserve the denominator", "E004", refs[4]),
        make_slide(5, "limitation", "Five synthetic inputs do not establish real-world performance", "Do not generalize beyond this synthetic fixture", "E005", refs[5]),
    ]
    plan = {
        "schema_version": "1.0", "case_id": "synthetic-demo", "mode": "create", "title": "Synthetic traceability test",
        "goal_ref": "goal.json", "audience_ref": "audience_profile.json", "goal_summary": goal["target_outcome"], "audience_summary": audience["audience_label"],
        "slide_limit": 5, "total_duration_seconds": 225, "slides": slides,
        "selection_log": [{"content": "Synthetic raw implementation detail", "destination": "omitted", "reason": "Not present in the source and therefore cannot be added", "source_refs": [refs[3]]}],
        "template": {"path": str(input_root / "template.pptx"), "layout_assignments": {"all": "Title and Content"}, "font_name": None, "font_substitutions": [], "preserved_master": True},
        "deterministic_policy": {"randomization": False, "ordering": "source-and-priority", "numeric_rounding": "preserve-source"},
    }
    write_json(work / "deck_plan.run1.json", plan)
    write_json(work / "deck_plan.run2.json", copy.deepcopy(plan))
    write_json(work / "deck_plan.json", plan)
    quotes = {
        "E001": "Synthetic Study Record",
        "E002": "We need to classify two synthetic input types because the baseline route cannot distinguish them.",
        "E003": "The demonstration method applies a fixed rule to each input.",
        "E004": "In this synthetic example, 4 of 5 inputs were classified correctly under the demonstration condition.",
        "E005": "The example uses only 5 inputs and does not establish real-world performance.",
    }
    evidence = []
    for index, slide in enumerate(slides, start=1):
        evidence_id = f"E{index:03d}"
        role = slide["role"] if slide["role"] in {"question", "method", "result", "limitation"} else "question"
        evidence.append({"evidence_id": evidence_id, "page_index": index, "claim": slide["claim"], "role": role, "evidence_strength": slide["evidence_strength"], "source_type": "section", "source_ref": refs[index], "source_locator": {"source_id": source_id, "pdf_page": 1, "line_start": index, "line_end": index, "extraction": "text"}, "quote": quotes[evidence_id], "confidence": 1.0, "check": "pass", "qualifiers": ["synthetic fixture only"]})
    write_json(work / "evidence_map.json", evidence)
    qa = [
        {"topic": "mechanism", "anticipated_question": "Why can the fixed rule separate the inputs?", "answer_points": ["The source only states that a fixed rule is applied; no mechanism is reported."], "cite_page": 3, "backup_page": None, "source_refs": [refs[3]], "evidence_ids": ["E003"], "boundary": "Do not infer a mechanism."},
        {"topic": "data", "anticipated_question": "What is the denominator?", "answer_points": ["The synthetic example reports 4 of 5 inputs correct."], "cite_page": 4, "backup_page": None, "source_refs": [refs[4]], "evidence_ids": ["E004"], "boundary": "Demonstration condition only."},
        {"topic": "controls", "anticipated_question": "Is there an independent control?", "answer_points": ["The synthetic source reports no independent control."], "cite_page": 4, "backup_page": None, "source_refs": [refs[4]], "evidence_ids": ["E004"], "boundary": "No comparative effectiveness claim."},
        {"topic": "limitations", "anticipated_question": "Does this generalize to real-world performance?", "answer_points": ["No; the source explicitly limits the example to 5 synthetic inputs."], "cite_page": 5, "backup_page": 5, "source_refs": [refs[5]], "evidence_ids": ["E005"], "boundary": "No real-world conclusion."},
    ]
    write_json(work / "qa_prep.json", qa)
    run([sys.executable, str(scripts / "reproducibility.py"), "--first", str(work / "deck_plan.run1.json"), "--second", str(work / "deck_plan.run2.json"), "--method", "deterministic-materialization", "--output", str(work / "reproducibility.json")])
    same_file = run([sys.executable, str(scripts / "reproducibility.py"), "--first", str(work / "deck_plan.run1.json"), "--second", str(work / "deck_plan.run1.json"), "--method", "deterministic-materialization", "--output", str(work / "invalid-repro.json")], expected={2})
    if "Refusing" not in same_file.stderr:
        raise AssertionError("Same-file reproducibility failure was not explicit")

    deck = output / "synthetic-demo.pptx"
    run([sys.executable, str(scripts / "generator_template.py"), "--case", str(case_path), "--plan", str(work / "deck_plan.json"), "--evidence", str(work / "evidence_map.json"), "--output", str(deck), "--template", str(input_root / "template.pptx"), "--asset-root", str(work)])
    generated = Presentation(str(deck))
    if len(generated.slides) != 5:
        raise AssertionError("Synthetic generator slide count mismatch")
    if "4 of 5" not in slide_text(generated.slides[3]):
        raise AssertionError("Editable numeric result missing")
    if "Backup evidence" not in generated.slides[0].notes_slide.notes_text_frame.text:
        raise AssertionError("Real speaker notes were not written")

    render_manifest = output / "render_manifest.json"
    sys.path.insert(0, str(scripts))
    import render_deck  # type: ignore
    renderer_available = bool(render_deck.find_soffice() or (os.name == "nt" and render_deck.find_powerpoint()))
    render_status = "skipped_no_renderer"
    if renderer_available:
        run([sys.executable, str(scripts / "render_deck.py"), "--deck", str(deck), "--output-dir", str(output), "--manifest", str(render_manifest)])
        render_status = "pass"
    check_command = [sys.executable, str(scripts / "check_deck.py"), "--case", str(case_path), "--plan", str(work / "deck_plan.json"), "--evidence", str(work / "evidence_map.json"), "--qa", str(work / "qa_prep.json"), "--source-index", str(work / "source_index.jsonl"), "--deck", str(deck), "--pdf", str(output / "synthetic-demo.pdf"), "--png-dir", str(output / "synthetic-demo_pages"), "--render-manifest", str(render_manifest), "--reproducibility", str(work / "reproducibility.json"), "--output", str(output / "export_check.json")]
    run(check_command, expected={0, 1})
    export_check = json.loads((output / "export_check.json").read_text(encoding="utf-8"))
    core_assertions = {
        "deck_openable": export_check["deck_openable"],
        "editable_text": export_check["editable_text"]["pass"],
        "within_slide_limit": export_check["within_slide_limit"],
        "notes": export_check["notes"]["pass"],
        "evidence_quotes": export_check["evidence"]["quote_exact_pass"] == 5,
        "numeric_consistency": export_check["evidence"]["numeric_warnings"] == 0,
        "qa_topics": not export_check["qa"]["required_topics_missing"],
        "materialization_reproducibility": export_check["reproducibility"]["match"],
        "real_pdf_source_extraction": pdf_source["status"] == "ok" and len(pdf_source["pages"]) == 2,
        "raw_xlsx_extraction": xlsx_source["status"] == "ok" and len(xlsx_records) == 1,
        "no_technical_errors": export_check["summary"]["errors"] == 0,
    }
    if renderer_available:
        core_assertions["real_rendering"] = export_check["rendering"]["page_count_match"]
    failed_core = [name for name, passed in core_assertions.items() if not passed]
    if failed_core:
        raise AssertionError(f"Core functional checks failed: {failed_core}; issues={export_check['issues']}")

    bad_evidence = copy.deepcopy(evidence)
    bad_evidence[1]["quote"] = "This quote is deliberately absent from the synthetic source."
    write_json(work / "bad_evidence.json", bad_evidence)
    bad_command = [str(item).replace(str(work / "evidence_map.json"), str(work / "bad_evidence.json")).replace(str(output / "export_check.json"), str(output / "bad_export_check.json")) for item in check_command]
    run(bad_command, expected={1, 2})
    bad_check = json.loads((output / "bad_export_check.json").read_text(encoding="utf-8"))
    if not any(issue["code"] == "quote_not_found" for issue in bad_check["issues"]):
        raise AssertionError("Invalid quote was not rejected")

    external_start = output / "external-start.pptx"
    external = Presentation(str(deck))
    for keep_index in (0, 2, 4):
        keep_slide = external.slides[keep_index]
        for shape in list(keep_slide.shapes):
            if shape.name == "APO_Source":
                shape._element.getparent().remove(shape._element)
        keep_slide.notes_slide.notes_text_frame.clear()
    stale = external.slides[1].shapes.add_textbox(Inches(1), Inches(3), Inches(5), Inches(0.5))
    stale.text = "STALE contradictory target-page content"
    external.save(external_start)

    edit_plan = copy.deepcopy(plan)
    edit_plan["mode"] = "edit"
    edit_slides = []
    for original_index, original_slide in enumerate(plan["slides"], start=1):
        if original_index == 4:
            continue
        kept = copy.deepcopy(original_slide)
        kept["action"] = "keep"
        kept["source_slide_index"] = original_index
        if original_index in {1, 3, 5}:
            kept["on_slide_source"] = "Inherited original page; see evidence map"
            kept["notes"] = {"transition": "No new transition; original keep page retained.", "emphasis": "No new emphasis; original keep page retained.", "backup_evidence": "Use the linked original-source evidence without modifying this page."}
        edit_slides.append(kept)
    update = next(item for item in edit_slides if item["page_index"] == 2)
    update["action"] = "update"
    update["claim"] = "Two synthetic input types require distinct handling"
    inserted = copy.deepcopy(plan["slides"][3])
    inserted["action"] = "new"
    inserted["source_slide_index"] = None
    inserted["claim"] = "Synthetic demonstration result remains source-bound"
    inserted["bullets"] = [{"text": "The source reports 4 of 5 correct under the demonstration condition", "evidence_ids": ["E004"]}]
    edit_slides.append(inserted)
    deleted = copy.deepcopy(plan["slides"][3])
    deleted["action"] = "delete"
    deleted["source_slide_index"] = 4
    edit_plan["slides"] = sorted(edit_slides, key=lambda item: item["page_index"]) + [deleted]
    edit_plan["selection_log"] = plan["selection_log"] + [{"content": "Original synthetic result page", "destination": "main", "reason": "Replace original page 4 with a source-bound summary while deleting the old page by stable original ID", "source_refs": [refs[4]]}]
    write_json(work / "edit_deck_plan.run1.json", edit_plan)
    write_json(work / "edit_deck_plan.run2.json", copy.deepcopy(edit_plan))
    write_json(work / "edit_plan.json", edit_plan)
    edit_evidence = copy.deepcopy(evidence)
    edit_evidence[1]["claim"] = update["claim"]
    edit_evidence[3]["claim"] = inserted["claim"]
    write_json(work / "edit_evidence.json", edit_evidence)
    edited_repro = work / "edit_reproducibility.json"
    run([sys.executable, str(scripts / "reproducibility.py"), "--first", str(work / "edit_deck_plan.run1.json"), "--second", str(work / "edit_deck_plan.run2.json"), "--method", "deterministic-materialization", "--output", str(edited_repro)])
    edited = output / "synthetic-demo-edited.pptx"
    run([sys.executable, str(scripts / "generator_template.py"), "--case", str(case_path), "--plan", str(work / "edit_plan.json"), "--evidence", str(work / "edit_evidence.json"), "--output", str(edited), "--start-deck", str(external_start), "--asset-root", str(work)])
    edited_prs = Presentation(str(edited))
    for index in (0, 2, 4):
        if slide_text(edited_prs.slides[index]) != slide_text(external.slides[index]):
            raise AssertionError(f"Edit mode changed unmodified original page {index + 1}")
    if "Two synthetic input types require distinct handling" not in slide_text(edited_prs.slides[1]):
        raise AssertionError("Edit mode did not update target slide")
    if "STALE contradictory" in slide_text(edited_prs.slides[1]):
        raise AssertionError("Update left stale target-page content behind")
    if "Synthetic demonstration result remains source-bound" not in slide_text(edited_prs.slides[3]):
        raise AssertionError("Insert/delete/reorder did not produce the planned final page 4")
    with zipfile.ZipFile(external_start) as before_zip, zipfile.ZipFile(edited) as after_zip:
        for index in (1, 3, 5):
            for part in (f"ppt/slides/slide{index}.xml", f"ppt/notesSlides/notesSlide{index}.xml"):
                if before_zip.read(part) != after_zip.read(part):
                    raise AssertionError(f"Unmodified page {index} part changed: {part}")
    for index in (0, 2, 4):
        if edited_prs.slides[index].notes_slide.notes_text_frame.text.strip() or "Inherited original page" in slide_text(edited_prs.slides[index]):
            raise AssertionError(f"Keep page {index + 1} was modified merely to satisfy checks")
    edited_render_status = "skipped_no_renderer"
    if renderer_available:
        edited_manifest = output / "edited_render_manifest.json"
        run([sys.executable, str(scripts / "render_deck.py"), "--deck", str(edited), "--output-dir", str(output), "--manifest", str(edited_manifest)])
        edited_check_command = [sys.executable, str(scripts / "check_deck.py"), "--case", str(case_path), "--plan", str(work / "edit_plan.json"), "--evidence", str(work / "edit_evidence.json"), "--qa", str(work / "qa_prep.json"), "--source-index", str(work / "source_index.jsonl"), "--deck", str(edited), "--pdf", str(output / "synthetic-demo-edited.pdf"), "--png-dir", str(output / "synthetic-demo-edited_pages"), "--render-manifest", str(edited_manifest), "--reproducibility", str(edited_repro), "--output", str(output / "edited_export_check.json")]
        run(edited_check_command, expected={0, 1})
        edited_check = json.loads((output / "edited_export_check.json").read_text(encoding="utf-8"))
        if not edited_check["rendering"]["page_count_match"] or not edited_check["editable_text"]["pass"] or edited_check["summary"]["errors"]:
            raise AssertionError(f"Edited deck did not pass technical rendering/checks: {edited_check['issues']}")
        edited_render_status = "pass"

    finalize = run([sys.executable, str(scripts / "finalize_case.py"), "--case", str(case_path), "--work", str(work), "--output", str(output), "--reproducibility", str(work / "reproducibility.json")], expected={1})
    result = json.loads((output / "result.json").read_text(encoding="utf-8"))
    if result["status"] != "partial":
        raise AssertionError("Unreviewed synthetic fixture must remain partial")
    contract_fields = list(json.loads(case_path.read_text(encoding="utf-8"))["output_contract"])
    for field in contract_fields:
        if field not in result:
            raise AssertionError(f"result.json lost original contract field {field}")
    if not isinstance(result["sources"], list) or not isinstance(result["artifacts"], list) or not isinstance(result["reproducibility"], dict):
        raise AssertionError("Structured contract fields were overwritten by contract path resolution")
    return {"core_assertions": core_assertions, "render_status": render_status, "failure_paths": {"same_plan_rejected": True, "bad_quote_rejected": True, "unreviewed_result_partial": True, "structured_contract_fields_preserved": True}, "edit_mode": {"unchanged_pages_preserved": True, "unchanged_slide_and_notes_xml_preserved": True, "target_page_updated": True, "stale_target_content_removed": True, "multi_operation_original_id_mapping": True, "legacy_keep_pages_without_notes_or_source_strip_preserved": True, "edited_render_status": edited_render_status}, "fixture_root": str(root), "finalizer_exit": finalize.returncode}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skill-dir", required=True, type=Path)
    parser.add_argument("--fixture-root", type=Path, help="Optional external directory in which to retain a unique synthetic fixture")
    parser.add_argument("--report", type=Path, help="Optional report path outside the Skill directory")
    args = parser.parse_args()
    skill_dir = args.skill_dir.resolve()
    report: dict[str, Any] = {"status": "failed", "skill_dir": str(skill_dir), "formal_benchmark_cases_used": False, "scientific_quality_certified": False}
    try:
        report["structure"] = structural_checks(skill_dir)
        if args.fixture_root:
            args.fixture_root.mkdir(parents=True, exist_ok=True)
            fixture = Path(tempfile.mkdtemp(prefix="apo-selftest-", dir=args.fixture_root))
            report["functional"] = functional_checks(skill_dir, fixture)
        else:
            with tempfile.TemporaryDirectory(prefix="apo-selftest-") as temporary:
                report["functional"] = functional_checks(skill_dir, Path(temporary))
        report["status"] = "pass" if report["functional"]["render_status"] == "pass" else "pass_with_render_skipped"
    except Exception as exc:
        report["error"] = f"{type(exc).__name__}: {exc}"
    if args.report:
        if skill_dir in args.report.resolve().parents:
            raise ValueError("Self-test reports must stay outside the Skill package")
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    summary = {"status": report["status"], "error": report.get("error"), "render_status": report.get("functional", {}).get("render_status"), "fixture_root": report.get("functional", {}).get("fixture_root"), "report": str(args.report) if args.report else None}
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if report["status"] in {"pass", "pass_with_render_skipped"} else 1


if __name__ == "__main__":
    sys.exit(main())
