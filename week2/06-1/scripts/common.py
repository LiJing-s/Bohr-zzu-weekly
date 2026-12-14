#!/usr/bin/env python3
"""Shared, dependency-free helpers for the paper-to-academic-ppt scripts."""
from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
import unicodedata
from pathlib import Path
from typing import Any, Iterable


def load_json(path: str | Path) -> Any:
    with Path(path).open("r", encoding="utf-8-sig") as handle:
        return json.load(handle)


def write_json(path: str | Path, value: Any) -> None:
    """Write deterministic UTF-8 JSON atomically."""
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    fd, temporary = tempfile.mkstemp(prefix=destination.name + ".", dir=str(destination.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(payload)
        os.replace(temporary, destination)
    except Exception:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise


def sha256_file(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def canonical_hash(value: Any) -> str:
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def safe_case_id(value: Any) -> str:
    text = str(value or "case").strip()
    text = re.sub(r"[^A-Za-z0-9._-]+", "_", text).strip("._")
    if not text:
        raise ValueError("case_id does not contain a safe filename character")
    return text


def walk_values(value: Any, path: str = "") -> Iterable[tuple[str, Any]]:
    yield path, value
    if isinstance(value, dict):
        for key, child in value.items():
            child_path = f"{path}.{key}" if path else str(key)
            yield from walk_values(child, child_path)
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from walk_values(child, f"{path}[{index}]")


def first_value(case: Any, names: Iterable[str], default: Any = None) -> Any:
    wanted = {name.lower() for name in names}
    for _, value in walk_values(case):
        if isinstance(value, dict):
            for key, child in value.items():
                if str(key).lower() in wanted and child not in (None, "", [], {}):
                    return child
    return default


def normalize_text(text: Any) -> str:
    value = unicodedata.normalize("NFKC", str(text or ""))
    value = value.replace("−", "-").replace("–", "-").replace("—", "-")
    return re.sub(r"\s+", " ", value).strip().casefold()


def contains_quote(corpus: Any, quote: Any) -> bool:
    haystack = normalize_text(corpus)
    needle = normalize_text(quote)
    return bool(needle) and needle in haystack


def numeric_tokens(text: Any) -> list[str]:
    """Return numeric tokens with adjacent common scientific units for checking.

    This checker intentionally emits warnings rather than certifying scientific
    correctness. The Agent must inspect all flagged values in the actual source.
    """
    normalized = unicodedata.normalize("NFKC", str(text or "")).replace("−", "-")
    pattern = r"(?<![A-Za-z_])[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?(?:\s?(?:%|ppm|ppb|K|kK|eV|meV|keV|GeV|eV(?:/|·)[A-Za-z0-9]+|V|mV|A|mA|µA|μA|W|mW|kW|Wh|kWh|Hz|kHz|MHz|GHz|Pa|kPa|MPa|GPa|bar|atm|K|°C|℃|K|nm|µm|μm|mm|cm|km|mg|g|kg|mol|mmol|µmol|μmol|mM|M|s|ms|µs|μs|ns|min|h|days?|years?|K|m\/s|km\/h|cm\^[23]|m\^[23]))?"
    return re.findall(pattern, normalized)


def deep_diff(before: Any, after: Any, path: str = "") -> list[str]:
    differences: list[str] = []
    if type(before) is not type(after):
        return [f"{path or '$'}: type {type(before).__name__} -> {type(after).__name__}"]
    if isinstance(before, dict):
        for key in sorted(set(before) | set(after)):
            child = f"{path}.{key}" if path else str(key)
            if key not in before:
                differences.append(f"{child}: added")
            elif key not in after:
                differences.append(f"{child}: removed")
            else:
                differences.extend(deep_diff(before[key], after[key], child))
    elif isinstance(before, list):
        if len(before) != len(after):
            differences.append(f"{path or '$'}: length {len(before)} -> {len(after)}")
        for index, (left, right) in enumerate(zip(before, after)):
            differences.extend(deep_diff(left, right, f"{path}[{index}]"))
    elif before != after:
        differences.append(f"{path or '$'}: {before!r} -> {after!r}")
    return differences


def reproducibility_view(plan: dict[str, Any]) -> dict[str, Any]:
    """Key output fields whose repeatability is meaningful across agent runs."""
    slides = []
    for slide in plan.get("slides", []):
        slides.append({
            "page_index": slide.get("page_index"),
            "page_kind": slide.get("page_kind"),
            "role": slide.get("role"),
            "claim": slide.get("claim"),
            "title": slide.get("title"),
            "subtitle": slide.get("subtitle"),
            "layout": slide.get("layout"),
            "bullets": slide.get("bullets"),
            "table": slide.get("table"),
            "speaker_notes": slide.get("speaker_notes"),
            "source_footer": slide.get("source_footer"),
            "title_font_size_pt": slide.get("title_font_size_pt"),
            "body_font_size_pt": slide.get("body_font_size_pt"),
            "title_placeholder_idx": slide.get("title_placeholder_idx"),
            "body_placeholder_idx": slide.get("body_placeholder_idx"),
            "origin": slide.get("origin"),
            "sources": [
                {
                    "source_type": source.get("source_type"),
                    "source_id": source.get("source_id"),
                    "source_ref": source.get("source_ref"),
                    "pdf_page": source.get("pdf_page"),
                    "quote": source.get("quote"),
                    "attribution": source.get("attribution"),
                    "supports": source.get("supports"),
                    "context": source.get("context"),
                }
                for source in slide.get("sources", [])
            ],
            "visuals": [
                {
                    "path": visual.get("path"),
                    "source_ref": visual.get("source_ref"),
                    "source_id": visual.get("source_id"),
                    "pdf_page": visual.get("pdf_page"),
                    "source_image_sha256": visual.get("source_image_sha256"),
                    "kind": visual.get("kind"),
                    "evidence_nature": visual.get("evidence_nature"),
                    "panel": visual.get("panel"),
                    "caption": visual.get("caption"),
                    "crop": visual.get("crop"),
                }
                for visual in slide.get("visuals", [])
            ],
        })
    return {
        "case_id": plan.get("case_id"),
        "mode": plan.get("mode"),
        "max_slides": plan.get("max_slides"),
        "slide_count_rule": plan.get("slide_count_rule"),
        "coverage_notes": plan.get("coverage_notes"),
        "deleted_original_pages": plan.get("deleted_original_pages", []),
        "slides": slides,
    }


def budget_timeout(cap: int | float, reserve: int = 45) -> float:
    """Bound a subprocess by the shared PAP_DEADLINE_EPOCH when supplied."""
    import time
    deadline = os.environ.get("PAP_DEADLINE_EPOCH")
    if not deadline:
        return float(cap)
    try:
        remaining = float(deadline) - time.time() - reserve
    except ValueError:
        return float(cap)
    return max(0.001, min(float(cap), remaining))


def command_version(command: list[str]) -> str:
    import subprocess
    try:
        completed = subprocess.run(command, capture_output=True, text=True, timeout=20, check=False)
        text = (completed.stdout or completed.stderr).strip().splitlines()
        return text[0].strip() if text else "unknown"
    except (OSError, subprocess.SubprocessError):
        return "unknown"
