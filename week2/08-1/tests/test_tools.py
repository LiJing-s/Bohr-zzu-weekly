#!/usr/bin/env python3
"""Unit tests with synthetic toy artifacts, not official cases or render proof."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import struct
import tempfile
import unittest
import zipfile


MODULE_PATH = Path(__file__).parents[1] / "scripts" / "audit_output.py"
SPEC = importlib.util.spec_from_file_location("audit_output", MODULE_PATH)
audit_output = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(audit_output)


PRESENTATION = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<p:presentation xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"
 xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
 <p:sldIdLst><p:sldId id="256" r:id="rId1"/><p:sldId id="257" r:id="rId2"/></p:sldIdLst>
</p:presentation>"""
RELS = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
 <Relationship Id="rId1" Type="slide" Target="slides/slide1.xml"/>
 <Relationship Id="rId2" Type="slide" Target="slides/slide2.xml"/>
</Relationships>"""
SLIDE = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"
 xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">
 <p:cSld><p:spTree><p:sp><p:txBody><a:p><a:r><a:t>Toy editable text</a:t></a:r></a:p></p:txBody></p:sp></p:spTree></p:cSld>
</p:sld>"""


def write_json(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")


class AuditTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.out = self.root / "output"
        self.out.mkdir()
        self.case = self.root / "case.json"
        contract = {
            "type": "object",
            "properties": {
                key: {} for key in (
                    "case_id", "status", "presentation_path", "evidence_map_path",
                    "sources", "uncertainty", "change_records",
                )
            },
        }
        write_json(self.case, {"case_id": "toy-case", "output_contract": contract})
        write_json(self.out / "result.json", {
            "case_id": "toy-case", "status": "completed",
            "presentation_path": "presentation.pptx",
            "evidence_map_path": "evidence_map.json",
            "sources": [{"source_id": "toy", "path": "toy.md"}],
            "uncertainty": [], "change_records": ["toy test artifact created"],
        })
        with zipfile.ZipFile(self.out / "presentation.pptx", "w") as deck:
            deck.writestr("ppt/presentation.xml", PRESENTATION)
            deck.writestr("ppt/_rels/presentation.xml.rels", RELS)
            deck.writestr("ppt/slides/slide1.xml", SLIDE)
            deck.writestr("ppt/slides/slide2.xml", SLIDE)
            deck.writestr("ppt/notesSlides/notesSlide1.xml", "toy")
            deck.writestr("ppt/notesSlides/notesSlide2.xml", "toy")
        (self.out / "presentation.pdf").write_bytes(b"%PDF-1.4\n% toy unit-test bytes only\n")
        previews = self.out / "previews"
        previews.mkdir()
        for index in (1, 2):
            header = b"\x89PNG\r\n\x1a\n" + b"\x00" * 8 + struct.pack(">II", 100, 60)
            (previews / f"slide-{index:03d}.png").write_bytes(header)
        (self.out / "speaker_notes.md").write_text(
            "## Slide 1 — Orientation\nTiming and toy notes.\n"
            "## Slide 2 — Result\nTiming and toy notes.\n", encoding="utf-8"
        )
        (self.out / "qa.md").write_text("Q: Is this evidence real?\nA: No; toy unit test only.", encoding="utf-8")
        (self.out / "change_log.md").write_text("Created synthetic unit-test artifacts; no rendering claimed.", encoding="utf-8")
        write_json(self.out / "render_report.json", {"status": "completed", "page_count": 2})
        write_json(self.out / "evidence_map.json", {
            "case_id": "toy-case",
            "sources": [{"source_id": "toy", "path": "toy.md"}],
            "slides": [
                {
                    "slide": 1, "title": "Orientation", "purpose": "toy",
                    "claim_type": "structural", "status": "not_applicable",
                    "time_seconds": 20, "evidence": [],
                },
                {
                    "slide": 2, "title": "Toy claim", "purpose": "toy",
                    "claim_type": "scientific", "status": "supported",
                    "time_seconds": 40,
                    "evidence": [{"source_id": "toy", "section": "Toy 1", "support": "direct"}],
                },
            ],
        })

    def tearDown(self) -> None:
        self.temp.cleanup()

    def audit(self):
        return audit_output.perform_audit(self.case, self.out, 2, 60)

    def test_valid_toy_contract_passes_technical_audit(self) -> None:
        report = self.audit()
        self.assertTrue(report["ok"], report["errors"])
        self.assertEqual(report["checks"]["pptx_slide_count"], 2)

    def test_scientific_slide_without_specific_locator_fails(self) -> None:
        path = self.out / "evidence_map.json"
        value = json.loads(path.read_text(encoding="utf-8"))
        del value["slides"][1]["evidence"][0]["section"]
        write_json(path, value)
        report = self.audit()
        self.assertFalse(report["ok"])
        self.assertTrue(any("specific locator" in error for error in report["errors"]))

    def test_missing_original_contract_field_fails(self) -> None:
        path = self.out / "result.json"
        value = json.loads(path.read_text(encoding="utf-8"))
        del value["presentation_path"]
        write_json(path, value)
        report = self.audit()
        self.assertFalse(report["ok"])
        self.assertTrue(any("presentation_path" in error for error in report["errors"]))

    def test_mapping_contract_fields_are_preserved(self) -> None:
        fields, _ = audit_output.contract_fields({"deck": "path", "evidence": "path"})
        self.assertEqual(fields, {"deck", "evidence"})

    def test_original_contract_type_mismatch_fails(self) -> None:
        case_value = json.loads(self.case.read_text(encoding="utf-8"))
        case_value["output_contract"]["properties"]["presentation_path"]["type"] = "string"
        write_json(self.case, case_value)
        result_path = self.out / "result.json"
        result_value = json.loads(result_path.read_text(encoding="utf-8"))
        result_value["presentation_path"] = 7
        write_json(result_path, result_value)
        report = self.audit()
        self.assertFalse(report["ok"])
        self.assertTrue(any("declared type" in error for error in report["errors"]))


if __name__ == "__main__":
    unittest.main()
