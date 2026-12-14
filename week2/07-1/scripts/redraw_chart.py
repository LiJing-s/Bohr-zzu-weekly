#!/usr/bin/env python3
"""Create a one-slide native-chart preview from an explicit data binding.

This is a reusable development tool. The main deck builder uses the same
chartlib implementation, so a preview and an integrated slide share one data
contract. No values are read from images.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from pptx import Presentation
from pptx.util import Inches

from chartlib import add_native_chart, binding_report, verify_native_chart
from decklib import DeckInputError, read_json, write_json


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binding", required=True, help="JSON data_binding object")
    parser.add_argument("--template", required=True, help="actual PPTX template")
    parser.add_argument("--output", required=True, help="output PPTX")
    parser.add_argument("--report", required=True)
    parser.add_argument("--layout", help="actual template layout name; default is the first layout")
    parser.add_argument("--remove-template-slides", action="store_true")
    args = parser.parse_args()
    try:
        binding = read_json(args.binding)
        prs = Presentation(args.template)
        if args.remove_template_slides:
            for slide_id in list(prs.slides._sldIdLst):
                prs.part.drop_rel(slide_id.rId)
                prs.slides._sldIdLst.remove(slide_id)
        layouts = [layout for master in prs.slide_masters for layout in master.slide_layouts]
        if args.layout:
            matches = [layout for layout in layouts if layout.name == args.layout]
            if not matches:
                raise DeckInputError(f"layout not found in actual template: {args.layout}")
            layout = matches[0]
        elif layouts:
            layout = layouts[0]
        else:
            raise DeckInputError("template has no slide layouts")
        slide = prs.slides.add_slide(layout)
        width = int(prs.slide_width) * 0.86
        height = int(prs.slide_height) * 0.68
        box = (int(prs.slide_width) * 0.07, int(prs.slide_height) * 0.18, width, height)
        frame, normalized = add_native_chart(slide, binding, box)
        frame.name = f"EVIDENCE_VISUAL_{binding.get('ref') or binding['source_ref']}"
        output = Path(args.output)
        output.parent.mkdir(parents=True, exist_ok=True)
        prs.save(output)
        reopened = Presentation(output)
        shape = next(item for item in reopened.slides[-1].shapes if item.shape_id == frame.shape_id)
        verification = verify_native_chart(shape, binding)
        report = {
            "status": verification["status"],
            "output": str(output.resolve()),
            "binding": binding_report(binding),
            "verification": verification,
        }
        write_json(args.report, report)
        if verification["status"] != "pass":
            print(f"ERROR: native chart verification failed: {verification['problems']}", file=sys.stderr)
            return 3
        print(f"native editable chart written and verified -> {output}")
        return 0
    except (DeckInputError, FileNotFoundError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
