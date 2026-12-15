#!/usr/bin/env /usr/bin/python3
"""Build an editable PPTX from a validated slide plan through LibreOffice UNO.

This is a conservative fallback, not a universal OOXML/template editor. Run with
a Python interpreter that imports `uno` (commonly /usr/bin/python3 on Linux).
Complex starting decks, strict placeholder IDs and advanced objects need the
case-designated editor. All slide meaning must already come from the actual source.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import traceback
import uuid

try:
    import uno
except ImportError as exc:
    raise SystemExit("Python UNO is unavailable; use an interpreter with uno or a designated PPTX editor.") from exc


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--template", type=Path)
    parser.add_argument("--work-dir", required=True, type=Path)
    parser.add_argument("--report", type=Path)
    parser.add_argument("--keep-existing", action="store_true",
                        help="Append instead of replacing template sample slides; review required content first.")
    parser.add_argument("--timeout", type=int, default=45)
    return parser.parse_args()


def prop(name, value):
    item = uno.createUnoStruct("com.sun.star.beans.PropertyValue")
    item.Name = name
    item.Value = value
    return item


def point(x, y):
    item = uno.createUnoStruct("com.sun.star.awt.Point")
    item.X, item.Y = int(x), int(y)
    return item


def size(width, height):
    item = uno.createUnoStruct("com.sun.star.awt.Size")
    item.Width, item.Height = max(1, int(width)), max(1, int(height))
    return item


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def resolve_asset(raw_path, plan_path):
    path = Path(raw_path)
    return path if path.is_absolute() else (plan_path.parent / path).resolve()


def svg_aspect(path):
    if path.suffix.lower() != ".svg":
        return None
    try:
        import xml.etree.ElementTree as ET
        root = ET.parse(path).getroot()
        if root.get("width") and root.get("height"):
            width = float(root.get("width").replace("px", ""))
            height = float(root.get("height").replace("px", ""))
            return width / height
        view_box = root.get("viewBox", "").replace(",", " ").split()
        if len(view_box) == 4:
            return float(view_box[2]) / float(view_box[3])
    except (OSError, ValueError, ET.ParseError, ZeroDivisionError):
        return None
    return None


class OfficeSession:
    def __init__(self, work_dir, timeout):
        self.work_dir = work_dir.resolve()
        self.work_dir.mkdir(parents=True, exist_ok=True)
        self.timeout = timeout
        self.process = None
        self.desktop = None
        self.context = None
        self.service_manager = None
        self.log_handle = None

    def __enter__(self):
        executable = shutil.which("soffice") or shutil.which("libreoffice")
        if not executable:
            raise RuntimeError("LibreOffice/soffice is unavailable.")
        pipe_name = "paper_ppt_" + uuid.uuid4().hex
        profile = self.work_dir / "profile"
        profile.mkdir(parents=True, exist_ok=True)
        self.log_handle = (self.work_dir / "soffice.log").open("w", encoding="utf-8")
        command = [
            executable, "--headless", "--invisible", "--nologo", "--nodefault",
            "--nofirststartwizard", "--norestore", "--nolockcheck",
            f"-env:UserInstallation={profile.as_uri()}",
            f"--accept=pipe,name={pipe_name};urp;StarOffice.ServiceManager",
        ]
        self.process = subprocess.Popen(command, stdout=self.log_handle, stderr=subprocess.STDOUT)
        local_context = uno.getComponentContext()
        resolver = local_context.ServiceManager.createInstanceWithContext(
            "com.sun.star.bridge.UnoUrlResolver", local_context)
        connection = f"uno:pipe,name={pipe_name};urp;StarOffice.ComponentContext"
        deadline = time.monotonic() + self.timeout
        last_error = None
        while time.monotonic() < deadline:
            if self.process.poll() is not None:
                raise RuntimeError(f"LibreOffice exited early with code {self.process.returncode}; see {self.work_dir / 'soffice.log'}")
            try:
                context = resolver.resolve(connection)
                self.context = context
                self.service_manager = context.ServiceManager
                self.desktop = self.service_manager.createInstanceWithContext(
                    "com.sun.star.frame.Desktop", context)
                return self
            except Exception as exc:  # UNO bridge raises implementation-specific connection errors.
                last_error = exc
                time.sleep(0.25)
        raise RuntimeError(f"Timed out connecting to LibreOffice: {last_error}")

    def __exit__(self, exc_type, exc, traceback):
        if self.desktop is not None:
            try:
                self.desktop.terminate()
            except Exception:
                pass
        if self.process is not None:
            try:
                self.process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.process.terminate()
                try:
                    self.process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    self.process.kill()
                    self.process.wait(timeout=5)
        if self.log_handle is not None:
            self.log_handle.close()


def set_if_supported(obj, name, value):
    try:
        setattr(obj, name, value)
    except Exception:
        pass


def add_text(document, page, text, x, y, width, height, font_size, font_family,
             bold=False, color=0x202124, align=0):
    shape = document.createInstance("com.sun.star.drawing.TextShape")
    page.add(shape)
    shape.Position = point(x, y)
    shape.Size = size(width, height)
    set_if_supported(shape, "TextWordWrap", True)
    set_if_supported(shape, "TextAutoGrowHeight", False)
    set_if_supported(shape, "TextAutoGrowWidth", False)
    set_if_supported(shape, "TextLeftDistance", 0)
    set_if_supported(shape, "TextRightDistance", 0)
    set_if_supported(shape, "TextUpperDistance", 0)
    set_if_supported(shape, "TextLowerDistance", 0)
    shape.String = str(text)
    for name, value in {
        "CharFontName": font_family,
        "CharFontNameAsian": font_family,
        "CharFontNameComplex": font_family,
        "CharHeight": float(font_size),
        "CharHeightAsian": float(font_size),
        "CharHeightComplex": float(font_size),
        "CharWeight": 150.0 if bold else 100.0,
        "CharWeightAsian": 150.0 if bold else 100.0,
        "CharColor": int(color),
        "ParaAdjust": int(align),
    }.items():
        set_if_supported(shape, name, value)
    try:
        text_cursor = shape.createTextCursor()
        text_cursor.gotoEnd(True)
        for name, value in {
            "CharFontName": font_family,
            "CharFontNameAsian": font_family,
            "CharHeight": float(font_size),
            "CharHeightAsian": float(font_size),
            "CharWeight": 150.0 if bold else 100.0,
            "CharWeightAsian": 150.0 if bold else 100.0,
            "CharColor": int(color),
            "ParaAdjust": int(align),
        }.items():
            set_if_supported(text_cursor, name, value)
    except Exception:
        pass
    # Reapply the requested box after assigning text: some UNO versions grow
    # on assignment even when AutoGrow was set earlier.
    shape.Position = point(x, y)
    shape.Size = size(width, height)
    return shape


def add_notes(document, page, notes):
    notes_text = (
        "TRANSITION\n" + notes["transition"] +
        "\n\nEMPHASIS\n" + notes["emphasis"] +
        "\n\nBACKUP / Q&A\n" + notes["backup"]
    )
    notes_page = page.getNotesPage()
    notes_shape = None
    for index in range(notes_page.getCount()):
        candidate = notes_page.getByIndex(index)
        try:
            if candidate.supportsService("com.sun.star.presentation.NotesShape"):
                notes_shape = candidate
                break
        except Exception:
            continue
    if notes_shape is None:
        # A real notes text object is preferable; this fallback remains editable.
        notes_shape = document.createInstance("com.sun.star.drawing.TextShape")
        notes_page.add(notes_shape)
        notes_shape.Position = point(1500, 11000)
        notes_shape.Size = size(18000, 8000)
    notes_shape.String = notes_text
    set_if_supported(notes_shape, "CharHeight", 12.0)
    set_if_supported(notes_shape, "CharHeightAsian", 12.0)


def citation_text(evidence):
    citations = []
    for item in evidence:
        citations.append(f"{item['source_id']} | {item['source_label']} | {item['locator']}")
    return "Evidence: " + " ; ".join(citations) if citations else "Evidence: see evidence_map.json"


def select_master(document, requested_name):
    masters = document.getMasterPages()
    if masters.getCount() == 0:
        return None, None, "No master page was exposed by UNO."
    names = []
    selected = masters.getByIndex(0)
    for index in range(masters.getCount()):
        master = masters.getByIndex(index)
        name = getattr(master, "Name", f"master_{index}")
        names.append(name)
        if requested_name and name == requested_name:
            selected = master
    uncertainty = None
    if requested_name and requested_name not in names:
        uncertainty = f"Requested master {requested_name!r} not found; used {getattr(selected, 'Name', 'master_0')!r}."
    return selected, names, uncertainty


def build(plan, plan_path, template, output, work_dir, keep_existing, timeout):
    if not plan.get("slides"):
        raise ValueError("No slides in plan.")
    if len(plan["slides"]) > int(plan["slide_limit"]):
        raise ValueError("Slide limit exceeded.")
    output = output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    report = {
        "schema_version": "1.0",
        "case_id": plan["case_id"],
        "builder": "LibreOffice UNO fallback",
        "template": str(template.resolve()) if template else None,
        "template_sha256": sha256(template) if template else None,
        "output": str(output),
        "keep_existing": keep_existing,
        "uncertainties": [],
        "slides": [],
    }
    with OfficeSession(work_dir, timeout) as session:
        source_url = template.resolve().as_uri() if template else "private:factory/simpress"
        document = session.desktop.loadComponentFromURL(
            source_url, "_blank", 0, (prop("Hidden", True), prop("ReadOnly", False)))
        if document is None:
            raise RuntimeError("LibreOffice could not open/create the presentation.")
        try:
            pages = document.getDrawPages()
            report["template_slide_count"] = pages.getCount()
            original_slide_count = pages.getCount()
            master, master_names, uncertainty = select_master(document, plan["rendering"].get("master_name"))
            report["available_masters"] = master_names
            if uncertainty:
                report["uncertainties"].append(uncertainty)
            font_family = plan["rendering"]["font_family"]
            body_min = float(plan["rendering"]["minimum_body_font_pt"])
            source_min = float(plan["rendering"]["minimum_source_font_pt"])
            body_size = max(16.0, body_min)
            source_size = max(8.0, source_min)
            if keep_existing:
                report["uncertainties"].append("Existing slides were retained and new slides appended; original-content compliance requires separate review.")

            for slide_index, slide in enumerate(plan["slides"]):
                page = pages.insertNewByIndex(pages.getCount())
                if master is not None:
                    page.MasterPage = master
                set_if_supported(page, "Layout", 0)
                width, height = int(page.Width), int(page.Height)
                margin = max(1000, int(width * 0.035))
                if slide_index == 0 and slide["purpose"] == "title":
                    add_text(document, page, slide["title"], margin, int(height * 0.25), width - 2 * margin,
                             int(height * 0.20), 30, font_family, bold=True, align=3)
                    add_text(document, page, slide["claim"], margin * 2, int(height * 0.49), width - 4 * margin,
                             int(height * 0.14), body_size, font_family, color=0x404040, align=3)
                    if slide.get("key_points"):
                        add_text(document, page, "\n".join(slide["key_points"]), margin * 2, int(height * 0.66),
                                 width - 4 * margin, int(height * 0.12), max(12, source_size + 2),
                                 font_family, color=0x505050, align=3)
                else:
                    add_text(document, page, slide["title"], margin, int(height * 0.05), width - 2 * margin,
                             int(height * 0.14), 26, font_family, bold=True)
                    add_text(document, page, slide["claim"], margin, int(height * 0.20), width - 2 * margin,
                             int(height * 0.12), body_size, font_family, bold=True, color=0x333333)
                    visual_path = slide.get("visual", {}).get("path")
                    points = slide.get("key_points", [])
                    if visual_path:
                        left_width = int(width * 0.40)
                        add_text(document, page, "\n".join("• " + point_text for point_text in points), margin,
                                 int(height * 0.35), left_width - margin, int(height * 0.43),
                                 body_size, font_family)
                        image_path = resolve_asset(visual_path, plan_path)
                        provider = session.service_manager.createInstanceWithContext(
                            "com.sun.star.graphic.GraphicProvider", session.context)
                        graphic = provider.queryGraphic((prop("URL", image_path.as_uri()),))
                        if graphic is None:
                            raise RuntimeError(f"UNO could not load visual asset: {image_path}")
                        picture = document.createInstance("com.sun.star.drawing.GraphicObjectShape")
                        page.add(picture)
                        picture.Graphic = graphic
                        box_x = margin + left_width
                        box_y = int(height * 0.35)
                        box_w = width - box_x - margin
                        box_h = int(height * 0.45)
                        ratio = svg_aspect(image_path)
                        if ratio is None:
                            try:
                                pixel = graphic.SizePixel
                                ratio = pixel.Width / pixel.Height
                            except Exception:
                                ratio = box_w / box_h
                        draw_w, draw_h = box_w, int(box_w / ratio)
                        if draw_h > box_h:
                            draw_h = box_h
                            draw_w = int(box_h * ratio)
                        picture.Position = point(box_x + (box_w - draw_w) // 2, box_y + (box_h - draw_h) // 2)
                        picture.Size = size(draw_w, draw_h)
                        caption = slide["visual"].get("caption") or slide["visual"].get("source_label")
                        add_text(document, page, caption, box_x, int(height * 0.79), box_w, int(height * 0.05),
                                 source_size, font_family, color=0x505050, align=3)
                    else:
                        add_text(document, page, "\n".join("• " + point_text for point_text in points), margin,
                                 int(height * 0.37), width - 2 * margin, int(height * 0.42),
                                 body_size, font_family)
                source_y = int(height * 0.855)
                add_text(document, page, citation_text(slide.get("evidence", [])), margin, source_y,
                         width - 2 * margin, int(height * 0.080), source_size, font_family, color=0x555555)
                footer = plan["rendering"].get("footer", "")
                if footer:
                    add_text(document, page, footer, margin, int(height * 0.950), width - 2 * margin,
                             int(height * 0.030), source_size, font_family, color=0x606060, align=3)
                add_notes(document, page, slide["notes"])
                report["slides"].append({"slide_id": slide["slide_id"], "index": slide_index + 1,
                                         "shape_count": page.getCount(), "notes_added": True})

            # Impress requires at least one page, so remove template sample slides
            # only after all replacement slides have been created successfully.
            if not keep_existing:
                for _ in range(original_slide_count):
                    pages.remove(pages.getByIndex(0))

            filter_data = (prop("FilterName", "Impress MS PowerPoint 2007 XML"), prop("Overwrite", True))
            document.storeAsURL(output.as_uri(), filter_data)
            report["libreoffice_version"] = subprocess.run(
                [shutil.which("soffice") or "libreoffice", "--version"],
                capture_output=True, text=True, check=False).stdout.strip()
            report["page_count"] = pages.getCount()
            report["slide_size_100th_mm"] = [int(pages.getByIndex(0).Width), int(pages.getByIndex(0).Height)]
        finally:
            try:
                document.close(True)
            except Exception as close_exc:
                report["uncertainties"].append(f"Document close reported an error: {close_exc}")
    report["output_exists"] = output.is_file()
    report["output_size_bytes"] = output.stat().st_size if output.is_file() else 0
    report["output_sha256"] = sha256(output) if output.is_file() else None
    report["status"] = "completed" if report["output_exists"] and report["page_count"] == len(plan["slides"]) + (report["template_slide_count"] if keep_existing else 0) else "failed"
    report["scope"] = "Build evidence only; template fidelity and visual quality require independent audit."
    return report


def main():
    args = parse_args()
    plan = json.loads(args.plan.read_text(encoding="utf-8"))
    template = args.template
    if template and not template.is_file():
        raise SystemExit(f"Template not found: {template}")
    report_path = args.report or args.output.with_suffix(".build.json")
    try:
        report = build(plan, args.plan.resolve(), template, args.output, args.work_dir,
                       args.keep_existing, args.timeout)
    except Exception as exc:
        report = {"schema_version": "1.0", "status": "failed", "error": str(exc),
                  "exception_type": type(exc).__name__, "traceback": traceback.format_exc(),
                  "scope": "No success claim; inspect the direct UNO/LibreOffice error."}
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(report, ensure_ascii=False))
        return 1
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": report["status"], "output": report.get("output"),
                      "slides": report.get("page_count"), "report": str(report_path)}, ensure_ascii=False))
    return 0 if report["status"] == "completed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
