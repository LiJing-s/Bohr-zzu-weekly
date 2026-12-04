#!/usr/bin/env python3
"""Verify bilingual alignment and assemble the Harbor deliverables.

Required work files: case_manifest.json and translations.json. segments.json is
strongly recommended for coverage checks. Optional files include glossary.json,
contract_values.json, assumptions.json, uncertainty.json and change_records.json.
Outputs result.json, structure_inventory.md, terminology_table.md,
bilingual_alignment.md, verification_report.md and evidence_map.json.
Pure standard library; no network access.
"""
import argparse
from collections import Counter
import hashlib
import json
import os
import re
import sys

QUALIFIERS = {
    "uncertain": ["尚不清楚", "不确定", "未知"], "unclear": ["尚不清楚", "不清楚"],
    "may": ["可能", "可"], "might": ["可能"], "could": ["可能", "可以"],
    "possibly": ["可能"], "perhaps": ["也许", "可能"], "potentially": ["潜在", "可能"],
    "suggest": ["提示", "表明", "暗示"], "imply": ["暗示", "意味着", "提示"],
    "indicate": ["提示", "表明", "显示"], "show": ["表明", "显示"],
    "demonstrate": ["表明", "显示", "证明"], "confirm": ["证实", "确认"],
    "prove": ["证明"], "establish": ["确立", "证实"],
    "associated": ["相关", "关联"], "correlated": ["相关"],
    "although": ["尽管", "虽然"], "whereas": ["而", "然而"],
    "however": ["然而", "但是"], "despite": ["尽管", "虽然"],
    "preliminary": ["初步"], "in vitro": ["体外", "离体"], "in vivo": ["体内", "在体"],
}
NEGATION = {
    "not": ["不", "未", "没有", "无", "非"], "no": ["无", "没有", "不", "非"],
    "without": ["不", "无", "未", "没有"], "never": ["从不", "从未", "绝不"],
    "none": ["没有", "无", "均不", "无一"], "cannot": ["不能", "无法", "不可能"],
    "only": ["仅", "只", "只有"], "except": ["除", "除了"], "unless": ["除非"],
}
NUMBER_RE = re.compile(r"(?<![A-Za-z0-9_])[-+]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[eE][-+]?\d+)?")
UNIT_RE = re.compile(NUMBER_RE.pattern + r"\s*(?P<unit>%|‰|°C|℃|K|eV|keV|MeV|nm|μm|um|mm|cm|km|ms|min|h|s|m|Hz|kHz|MHz|GHz|Pa|kPa|MPa|bar|mV|V|mA|A|mW|W|kW|mL|μL|uL|L|mg|kg|g|mol|mmol|μmol|umol|mM|μM|uM|M)(?:\s*/\s*(?:mL|L|g|kg|mol|s|min|h))?(?![A-Za-z])", re.I)
QUALIFIERS_ZH = {
    "可能": ["may", "might", "could", "possibly", "perhaps"], "也许": ["perhaps", "possibly", "may"],
    "提示": ["suggest", "indicate", "imply"], "暗示": ["imply", "suggest"],
    "表明": ["show", "demonstrate", "indicate"], "显示": ["show", "demonstrate", "indicate"],
    "证实": ["confirm", "prove", "establish", "verify"], "证明": ["prove", "demonstrate", "confirm"],
    "相关": ["associated", "correlated", "linked", "related"], "然而": ["however", "whereas", "nevertheless"],
    "尽管": ["although", "despite", "though"], "虽然": ["although", "though"], "初步": ["preliminary"],
}
NEGATION_ZH = {
    "不能": ["cannot", "can't", "unable"], "无法": ["cannot", "unable"], "没有": ["no", "not", "without"],
    "从未": ["never"], "从不": ["never"], "除非": ["unless"], "仅": ["only"], "只有": ["only"],
    "不": ["not", "no", "do not", "does not", "did not"], "未": ["not", "no", "never"], "无": ["no", "without"],
}


def load_json(path, default=None):
    if not os.path.isfile(path):
        return default
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def compact(value):
    return re.sub(r"\s+", "", value or "")


def md_cell(value):
    return str(value if value is not None else "").replace("|", "\\|").replace("\n", " ").strip()


def normalize_number(value):
    return value.replace(",", "")


def check_numbers(src, tgt):
    source_numbers = Counter(normalize_number(item) for item in NUMBER_RE.findall(src))
    target_numbers = Counter(normalize_number(item) for item in NUMBER_RE.findall(tgt))
    missing = []
    for number, count in source_numbers.items():
        deficit = count - target_numbers.get(number, 0)
        if deficit > 0:
            missing.extend([number] * deficit)
    return missing


def counter_discrepancies(source_items, target_items):
    source_counts = Counter(source_items)
    target_counts = Counter(target_items)
    missing, extra = [], []
    for item, count in source_counts.items():
        if count > target_counts.get(item, 0):
            missing.extend([item] * (count - target_counts.get(item, 0)))
    for item, count in target_counts.items():
        if count > source_counts.get(item, 0):
            extra.extend([item] * (count - source_counts.get(item, 0)))
    return missing, extra


def check_extra_numbers(src, tgt):
    source_numbers = [normalize_number(item) for item in NUMBER_RE.findall(src)]
    target_numbers = [normalize_number(item) for item in NUMBER_RE.findall(tgt)]
    return counter_discrepancies(source_numbers, target_numbers)[1]


def check_units(src, tgt):
    target_compact = compact(tgt).lower()
    missing = []
    for match in UNIT_RE.finditer(src):
        unit = compact(match.group("unit")).lower()
        if unit not in target_compact:
            missing.append(match.group(0))
    return missing


def citation_markers(text):
    markers = []
    patterns = [
        r"\[\s*\d+(?:\s*[-,–]\s*\d+)*\s*\]",
        r"\b[A-Z][A-Za-z'-]+(?:\s+et\s+al\.)?,\s*(?:19|20)\d{2}[a-z]?\b",
    ]
    for pattern in patterns:
        markers.extend(compact(match.group(0)) for match in re.finditer(pattern, text))
    return markers


def check_extra_citations(src, tgt):
    return counter_discrepancies(citation_markers(src), citation_markers(tgt))[1]


def check_citations(src, tgt):
    missing = []
    target_compact = compact(tgt)
    patterns = [
        r"\[\s*\d+(?:\s*[-,–]\s*\d+)*\s*\]",
        r"\b[A-Z][A-Za-z'-]+(?:\s+et\s+al\.)?,\s*(?:19|20)\d{2}[a-z]?\b",
    ]
    for pattern in patterns:
        for match in re.finditer(pattern, src):
            if compact(match.group(0)) not in target_compact:
                missing.append(match.group(0))
    return missing


def check_figrefs(src, tgt):
    missing = []
    target_compact = compact(tgt)
    pattern = r"(?:Fig(?:ure)?\.?|Table|Eq(?:uation)?\.?)\s*\(?\s*(\d+[a-z]?(?:\s*[-,–]\s*\d+[a-z]?)?)\s*\)?"
    for match in re.finditer(pattern, src, re.I):
        numbers = re.findall(r"\d+[a-z]?", match.group(1))
        if numbers and not all(number in target_compact for number in numbers):
            missing.append(match.group(0))
    return missing


def check_formulas(src, tgt):
    """Check explicit TeX delimiters; layout-mangled equations still need review."""
    target_compact = compact(tgt)
    missing = []
    for pattern in (r"\$[^$]+\$", r"\\\(.+?\\\)", r"\\\[.+?\\\]"):
        for match in re.finditer(pattern, src, re.S):
            if compact(match.group(0)) not in target_compact:
                missing.append(match.group(0))
    return missing


def check_negation(src, tgt):
    issues = []
    for token in re.findall(r"[A-Za-z]+", src):
        low = token.lower()
        if low in NEGATION and not any(hint in tgt for hint in NEGATION[low]):
            issues.append(token)
    return issues


def check_qualifiers(src, tgt):
    issues = []
    low_src = src.lower()
    for key, hints in QUALIFIERS.items():
        if re.search(r"\b" + re.escape(key) + r"\b", low_src):
            if not any(hint in tgt for hint in hints):
                issues.append(key)
    return issues


def check_semantic_negation(src, tgt, direction):
    if not str(direction).lower().startswith("zh"):
        return check_negation(src, tgt)
    issues = []
    for key, hints in NEGATION_ZH.items():
        if key in src and not any(re.search(r"\b" + re.escape(hint) + r"\b", tgt, re.I) for hint in hints):
            issues.append(key)
    return issues


def check_semantic_qualifiers(src, tgt, direction):
    if not str(direction).lower().startswith("zh"):
        return check_qualifiers(src, tgt)
    issues = []
    for key, hints in QUALIFIERS_ZH.items():
        if key in src and not any(re.search(r"\b" + re.escape(hint) + r"\b", tgt, re.I) for hint in hints):
            issues.append(key)
    return issues


def glossary_consistency(seg, glossary):
    src = seg.get("source") or ""
    tgt = seg.get("target") or ""
    problems = []
    for term, target in glossary.items():
        pattern = r"(?<![A-Za-z0-9])" + re.escape(term) + r"(?![A-Za-z0-9])"
        if re.search(pattern, src, re.I) and target not in tgt:
            problems.append({"term": term, "expected": target})
    return problems


def contract_fields(contract):
    if isinstance(contract, list):
        fields = []
        for item in contract:
            if isinstance(item, str):
                fields.append(item)
            elif isinstance(item, dict):
                name = item.get("name") or item.get("field") or item.get("key") or item.get("id")
                if name:
                    fields.append(str(name))
        return fields
    if not isinstance(contract, dict):
        return []
    for key in ("properties", "fields"):
        value = contract.get(key)
        if isinstance(value, dict):
            return [str(name) for name in value]
        if isinstance(value, list):
            return contract_fields(value)
    required = contract.get("required")
    if isinstance(required, list) and all(isinstance(item, str) for item in required):
        return list(required)
    metadata = {"description", "title", "type", "additionalProperties", "$schema"}
    return [str(key) for key in contract if key not in metadata]


def add_review(review, item, loc, reason, suggestion):
    review.append({"item": item, "loc": loc, "reason": reason, "suggestion": suggestion})


def map_contract_field(field, values):
    low = field.lower()
    direct = {
        "case_id", "status", "status_reason", "language_direction", "scope",
        "sources", "evidence", "uncertainty", "change_records", "artifacts",
        "translation", "terminology_table", "verification_report",
    }
    if field in direct:
        return values.get(field)
    if any(key in low for key in ("glossary", "terminology", "term_table")) or "术语" in field or "词表" in field:
        return values["terminology_table"]
    if any(key in low for key in ("bilingual", "translation", "segments", "alignment")) or any(key in field for key in ("译文", "翻译", "对照", "段落")):
        if any(key in low for key in ("file", "path", "artifact")) or "文件" in field or "路径" in field:
            return "bilingual_alignment.md"
        return values["translation"]
    if any(key in low for key in ("verification", "review", "check")) or any(key in field for key in ("核验", "审校", "检查")):
        if any(key in low for key in ("file", "path", "artifact")) or "文件" in field or "路径" in field:
            return "verification_report.md"
        return values["verification_report"]
    if "evidence" in low or "证据" in field:
        if any(key in low for key in ("file", "path", "artifact")) or "文件" in field or "路径" in field:
            return "evidence_map.json"
        return values["evidence"]
    if any(key in low for key in ("summary", "coverage")) or any(key in field for key in ("摘要", "覆盖", "统计")):
        return values["verification_report"]["summary"]
    return None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--work", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()

    try:
        manifest = load_json(os.path.join(args.work, "case_manifest.json"), {}) or {}
        segment_data = load_json(os.path.join(args.work, "segments.json"), {}) or {}
        translation_data = load_json(os.path.join(args.work, "translations.json"), {}) or {}
        glossary_data = load_json(os.path.join(args.work, "glossary.json"), {"terms": []}) or {"terms": []}
        contract_values = load_json(os.path.join(args.work, "contract_values.json"), {}) or {}
        assumptions = load_json(os.path.join(args.work, "assumptions.json"), []) or []
        supplied_uncertainty = load_json(os.path.join(args.work, "uncertainty.json"), []) or []
        supplied_change_records = load_json(os.path.join(args.work, "change_records.json"), []) or []
        if not isinstance(translation_data, dict) or not isinstance(translation_data.get("segments", []), list):
            raise ValueError("translations.json must contain a segments array")
        if not isinstance(contract_values, dict):
            raise ValueError("contract_values.json must be a JSON object")
        if not all(isinstance(value, list) for value in (assumptions, supplied_uncertainty, supplied_change_records)):
            raise ValueError("assumptions.json, uncertainty.json and change_records.json must contain arrays")

        os.makedirs(args.output, exist_ok=True)
        case_id = manifest.get("case_id")
        contract = manifest.get("output_contract") or {}
        fields = contract_fields(contract)
        source_segments = segment_data.get("segments", []) or []
        translations = translation_data.get("segments", []) or []
        source_ids = [item.get("seg_id") for item in source_segments if item.get("seg_id")]
        source_id_set = set(source_ids)
        source_by_id = {item.get("seg_id"): item for item in source_segments if item.get("seg_id")}
        direction = manifest.get("language_direction") or translation_data.get("language_direction") or "en2zh"

        raw_unit_ids = [item.get("seg_id") for item in translations if item.get("seg_id")]
        duplicated_units = sorted(key for key, count in Counter(raw_unit_ids).items() if count > 1)
        covered_ids = []
        for unit in translations:
            ids = unit.get("source_ids") or ([unit.get("seg_id")] if unit.get("seg_id") else [])
            if not isinstance(ids, list):
                raise ValueError(f"source_ids must be an array for {unit.get('seg_id')}")
            covered_ids.extend(str(item) for item in ids if item)
        duplicated_sources = sorted(key for key, count in Counter(covered_ids).items() if count > 1)
        covered_set = set(covered_ids)
        missing = [item for item in source_ids if item not in covered_set]
        extra = sorted(item for item in covered_set if source_id_set and item not in source_id_set)
        observed_order = [item for item in covered_ids if item in source_id_set]
        expected_order = [item for item in source_ids if item in covered_set]
        order_mismatches = []
        if not duplicated_sources and observed_order != expected_order:
            for index, (observed, expected) in enumerate(zip(observed_order, expected_order)):
                if observed != expected:
                    order_mismatches.append({"position": index, "observed": observed, "expected": expected})
            if len(observed_order) != len(expected_order) and not order_mismatches:
                order_mismatches.append({"position": "length", "observed": len(observed_order), "expected": len(expected_order)})

        terms = glossary_data.get("terms", []) or []
        locked_glossary = {
            item["source"]: item["target"] for item in terms
            if item.get("source") and item.get("target") and item.get("status") == "locked"
        }
        review = []
        out_segments = []
        for unit in translations:
            sid = unit.get("seg_id")
            src = unit.get("source") or ""
            tgt = unit.get("target") or ""
            loc = unit.get("locator") or sid
            flags = unit.get("flags") or []
            unit_source_ids = unit.get("source_ids") or ([sid] if sid else [])
            expected_source_parts = [(source_by_id[item].get("text") or source_by_id[item].get("source") or "") for item in unit_source_ids if item in source_by_id]
            source_integrity_ok = bool(expected_source_parts) and compact(src) == "".join(compact(part) for part in expected_source_parts)
            source_hash = hashlib.sha256(src.encode("utf-8")).hexdigest()
            if not sid or not src:
                add_review(review, "对齐字段", loc, "译文单元缺 seg_id 或 source", "补齐原文与对齐标识")
            if source_ids and not source_integrity_ok:
                add_review(review, "源文完整性", loc, "译文单元的 source 与 source_ids 对应原文不一致", "恢复原文；合并段按 source_ids 顺序拼接，不得为通过检查修改源文")
            if not tgt:
                add_review(review, "未译段", loc, "无译文", "补译或说明无法翻译的原因")
                out_segments.append({
                    "seg_id": sid, "source_ids": unit.get("source_ids") or [sid],
                    "page": unit.get("page"), "kind": unit.get("kind"), "loc": unit.get("locator"),
                    "src": src, "src_sha256": source_hash, "tgt": "", "status": "untranslated", "flags": flags,
                    "verification": {key: "warn" for key in ("numbers", "units", "citations", "figrefs", "formulas", "negation", "qualifiers", "referents", "source_integrity")},
                })
                continue

            miss_num = check_numbers(src, tgt)
            extra_num = check_extra_numbers(src, tgt)
            miss_unit = check_units(src, tgt)
            miss_cit = check_citations(src, tgt)
            extra_cit = check_extra_citations(src, tgt)
            miss_fig = check_figrefs(src, tgt)
            miss_formula = check_formulas(src, tgt)
            miss_neg = check_semantic_negation(src, tgt, direction)
            miss_qua = check_semantic_qualifiers(src, tgt, direction)
            glossary_problems = glossary_consistency(unit, locked_glossary)
            verification = {
                "numbers": "ok" if not miss_num and not extra_num else "warn",
                "units": "ok" if not miss_unit else "warn",
                "citations": "ok" if not miss_cit and not extra_cit else "warn",
                "figrefs": "ok" if not miss_fig else "warn",
                "formulas": "ok" if not miss_formula else "warn",
                "negation": "ok" if not miss_neg else "warn",
                "qualifiers": "ok" if not miss_qua else "warn",
                "referents": "ok" if not flags else "warn",
                "source_integrity": "ok" if source_integrity_ok else "warn",
            }
            out_segments.append({
                "seg_id": sid, "source_ids": unit.get("source_ids") or [sid],
                "page": unit.get("page"), "kind": unit.get("kind"), "loc": unit.get("locator"),
                "src": src, "src_sha256": source_hash, "tgt": tgt, "rationale": unit.get("rationale"),
                "sentences": unit.get("sentences"), "flags": flags, "verification": verification,
            })
            checks = [
                ("数字", miss_num, "核对数值、符号与数量级是否守恒"),
                ("单位", miss_unit, "单位符号及其与数值的组合不得丢失"),
                ("文献引用", miss_cit, "引用标记与作者-年份应原位保留"),
                ("图表/公式编号", miss_fig, "编号与指向应保留"),
                ("显式公式", miss_formula, "核对 TeX 或公式转写是否完整"),
                ("否定/限定", miss_neg, "核对否定与限定范围"),
                ("限定强度", miss_qua, "不得删除或提升断言强度"),
            ]
            for item, missing_items, suggestion in checks:
                if missing_items:
                    add_review(review, item, loc, "译文中未找到：" + ", ".join(sorted(set(missing_items))), suggestion)
            if extra_num:
                add_review(review, "异常新增数字", loc, "译文出现原文没有或次数更多的数字：" + ", ".join(sorted(set(extra_num))), "删除无来源数字，或在 rationale 中说明任务要求的换算")
            if extra_cit:
                add_review(review, "异常新增引用", loc, "译文出现原文没有或次数更多的引用：" + ", ".join(sorted(set(extra_cit))), "删除无来源引用，不得补造文献")
            for problem in glossary_problems:
                add_review(review, "术语一致性", loc, f"{problem['term']} 未用锁定译名 {problem['expected']}", "按术语表回填或记录有依据的例外")

        if not source_ids:
            add_review(review, "覆盖核验", None, "segments.json 缺失或为空，无法证明原文段落覆盖完整", "运行 extract_pdf.py 或手工提供带 seg_id 的原文段落清单")
        for item in missing:
            add_review(review, "漏译/未对齐", item, "原文 seg_id 未被任何译文单元覆盖", "补译；合并段用 source_ids 列出全部原文 seg_id")
        for item in extra:
            add_review(review, "额外对齐", item, "译文引用了原文清单之外的 seg_id", "核对段号")
        for item in duplicated_sources:
            add_review(review, "重复对齐", item, "同一原文 seg_id 被多个译文单元覆盖", "去重或说明有意的分段关系")
        for item in duplicated_units:
            add_review(review, "重复段号", item, "译文单元 seg_id 重复", "为每个译文单元使用唯一 seg_id")
        for item in order_mismatches:
            add_review(review, "段序错位", item.get("observed"), f"位置 {item.get('position')} 应为 {item.get('expected')}，实际为 {item.get('observed')}", "按结构清单阅读顺序排列译文单元")
        if not case_id:
            add_review(review, "输入标识", None, "case_id 缺失", "从 case.json 回填")

        terminology_table = [{
            "src": item.get("source"), "tgt": item.get("target"),
            "abbrev": item.get("abbrev") or (item.get("source") if item.get("kind") == "acronym" else None),
            "first_use": item.get("first_use") or ("page " + str(min(item["pages"])) if item.get("pages") else None),
            "note": item.get("rationale") or item.get("note"), "status": item.get("status"),
        } for item in terms]
        for item in terms:
            if item.get("status") in ("review", "proposed"):
                add_review(review, "术语未锁定", item.get("first_use"), f"{item.get('source')} status={item.get('status')}", "确认译名后设为 locked，或保留不确定说明")

        title_unit = next((item for item in out_segments if item.get("kind") == "title"), None)
        translation = {
            "title": ({"src": title_unit.get("src"), "tgt": title_unit.get("tgt"), "loc": title_unit.get("loc")} if title_unit else None),
            "segments": out_segments,
            "figures_tables": [{
                "kind": item.get("kind"), "ref": item.get("seg_id"), "loc": item.get("loc"),
                "src": item.get("src"), "tgt": item.get("tgt"),
            } for item in out_segments if item.get("kind") in ("caption", "formula", "table")],
            "references": [{
                "id": item.get("seg_id"), "loc": item.get("loc"), "src": item.get("src"), "tgt": item.get("tgt"),
                "parsed": False, "note": "参考文献条目按原文保留，解析状态需人工核对",
            } for item in out_segments if item.get("kind") == "reference"],
        }
        translated_source_count = len(covered_set & source_id_set) if source_id_set else sum(1 for item in out_segments if item.get("tgt"))
        source_kind_counts = Counter(item.get("kind") or "unknown" for item in source_segments)
        translated_kind_counts = Counter(source_by_id[item].get("kind") or "unknown" for item in covered_set if item in source_by_id)
        verification_report = {
            "summary": {
                "segments_total": len(source_ids), "segments_translated": translated_source_count,
                "translation_units": len(translations), "terms_locked": len(locked_glossary),
                "human_review_items": len(review), "missing": missing, "extra": extra,
                "duplicated_sources": duplicated_sources, "duplicated_units": duplicated_units,
                "order_mismatches": order_mismatches, "order_ok": not order_mismatches,
                "source_by_kind": dict(source_kind_counts), "translated_by_kind": dict(translated_kind_counts),
                "pdf_sha256": segment_data.get("pdf_sha256"), "source_text_sha256": segment_data.get("source_text_sha256"),
                "checks_passed": False,
            },
            "needs_human_review": review,
        }
        evidence = [{
            "seg_id": item.get("seg_id"), "source_ids": item.get("source_ids"),
            "page": item.get("page"), "locator": item.get("loc"),
            "source_quote": item.get("src"), "target": item.get("tgt"),
        } for item in out_segments]
        uncertainty = list(supplied_uncertainty)
        for unit in translations:
            for flag in unit.get("flags") or []:
                uncertainty.append({"item": str(flag), "loc": unit.get("locator") or unit.get("seg_id")})
        for item in terms:
            if item.get("status") in ("review", "proposed"):
                uncertainty.append({"item": "术语未锁定", "term": item.get("source"), "reason": f"status={item.get('status')}"})

        artifact_names = ["structure_inventory.md", "terminology_table.md", "bilingual_alignment.md", "verification_report.md", "evidence_map.json", "result.json"]
        result = {
            "case_id": case_id,
            "status": "partial",
            "language_direction": direction,
            "scope": manifest.get("scope") or translation_data.get("scope") or "见 task.md",
            "assumptions": assumptions,
            "translation": translation,
            "terminology_table": terminology_table,
            "verification_report": verification_report,
            "sources": manifest.get("files") or ([{"path": segment_data.get("pdf"), "type": "pdf"}] if segment_data.get("pdf") else []),
            "evidence": evidence,
            "uncertainty": uncertainty,
            "change_records": supplied_change_records + [{
                "id": "assemble-1", "step": "verify_and_assemble",
                "note": "由脚本执行确定性对齐与守恒检查；warn 表示需人工核对，不等于已确认翻译错误。",
            }],
            "artifacts": artifact_names,
            "output_contract": {},
        }

        unmapped_fields = []
        for field in fields:
            if field in contract_values:
                value = contract_values[field]
            else:
                value = map_contract_field(field, result)
                if value is None and field not in result and field != "status_reason":
                    unmapped_fields.append(field)
            result["output_contract"][field] = value
            result[field] = value
        if unmapped_fields:
            add_review(review, "输出契约", None, "以下字段需显式赋值：" + ", ".join(unmapped_fields), "在 contract_values.json 中按 task.md 提供值后重新装配")
            verification_report["summary"]["human_review_items"] = len(review)

        if not translations:
            status, reason = "failed", "translations.json 缺失或为空，未生成任何译文段"
        elif missing or extra or duplicated_sources or duplicated_units or order_mismatches or not source_ids or review or unmapped_fields:
            status, reason = "partial", f"存在 {len(review)} 项待确认或覆盖/契约问题"
        else:
            status, reason = "success", ""
        result["status"] = status
        verification_report["summary"]["checks_passed"] = status == "success"
        verification_report["summary"]["human_review_items"] = len(review)
        if reason:
            result["status_reason"] = reason
        # Keep mirrored status fields synchronized after final status is known.
        for field in fields:
            if field == "status" and field not in contract_values:
                result["output_contract"][field] = status
                result[field] = status
            elif field == "status_reason" and field not in contract_values:
                result["output_contract"][field] = reason
                result[field] = reason

        with open(os.path.join(args.output, "structure_inventory.md"), "w", encoding="utf-8") as handle:
            handle.write("# 原文结构清单\n\n")
            handle.write(f"- PDF SHA-256：`{segment_data.get('pdf_sha256') or '未提供'}`\n")
            handle.write(f"- 抽取文本 SHA-256：`{segment_data.get('source_text_sha256') or '未提供'}`\n\n")
            handle.write("| 顺序 | 段号 | 页码 | 类型 | 原文开头 | 原文结尾 | 源段 SHA-256 |\n|---|---|---|---|---|---|---|\n")
            for index, item in enumerate(source_segments):
                text = item.get("text") or item.get("source") or ""
                digest = item.get("source_sha256") or hashlib.sha256(text.encode("utf-8")).hexdigest()
                handle.write(f"| {index} | {md_cell(item.get('seg_id'))} | {md_cell(item.get('page'))} | {md_cell(item.get('kind'))} | {md_cell(text[:100])} | {md_cell(text[-100:])} | `{digest}` |\n")
        with open(os.path.join(args.output, "terminology_table.md"), "w", encoding="utf-8") as handle:
            handle.write("# 锁定术语表\n\n| 原文 | 锁定译名 | 缩写 | 首次出现 | 状态 | 依据/备注 |\n|---|---|---|---|---|---|\n")
            for item in terminology_table:
                handle.write(f"| {md_cell(item.get('src'))} | {md_cell(item.get('tgt'))} | {md_cell(item.get('abbrev'))} | {md_cell(item.get('first_use'))} | {md_cell(item.get('status'))} | {md_cell(item.get('note'))} |\n")
        with open(os.path.join(args.output, "bilingual_alignment.md"), "w", encoding="utf-8") as handle:
            handle.write("# 双语对照译文\n\n")
            for item in out_segments:
                handle.write(f"## {item.get('seg_id')}（第 {item.get('page')} 页 · {item.get('kind') or ''}）\n\n")
                handle.write(f"- 定位：{item.get('loc') or ''}\n- 原文：{item.get('src') or ''}\n- 译文：{item.get('tgt') or ''}\n")
                if item.get("rationale"):
                    handle.write(f"- 依据：{item['rationale']}\n")
                if item.get("flags"):
                    handle.write(f"- 标注：{'；'.join(item['flags'])}\n")
                handle.write("\n")
        with open(os.path.join(args.output, "verification_report.md"), "w", encoding="utf-8") as handle:
            handle.write(f"# 译文核验报告\n\n状态：{status}\n\n")
            handle.write("## 覆盖\n\n")
            handle.write(f"- 原文段：{len(source_ids)}\n- 已覆盖原文段：{translated_source_count}\n- 漏译/未对齐：{len(missing)}\n- 重复对齐：{len(duplicated_sources)}\n\n")
            handle.write("## 待人工确认\n\n")
            if review:
                for item in review:
                    handle.write(f"- [{item.get('item')}] {item.get('loc')}：{item.get('reason')} → {item.get('suggestion')}\n")
            else:
                handle.write("无\n")
        with open(os.path.join(args.output, "evidence_map.json"), "w", encoding="utf-8") as handle:
            json.dump(evidence, handle, ensure_ascii=False, indent=2)
        with open(os.path.join(args.output, "result.json"), "w", encoding="utf-8") as handle:
            json.dump(result, handle, ensure_ascii=False, indent=2)

        print(json.dumps({
            "status": status, "status_reason": reason,
            "summary": verification_report["summary"], "unmapped_contract_fields": unmapped_fields,
            "output": args.output, "artifacts": artifact_names,
        }, ensure_ascii=False, indent=2))
        return 0
    except (OSError, ValueError, TypeError, json.JSONDecodeError) as exc:
        print(f"ERROR: assembly failed: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
