#!/usr/bin/env python3
"""Verify bilingual alignment and assemble /app/output deliverables.

Reads (in --work): case_manifest.json, segments.json, translations.json,
glossary.json (optional). Writes result.json (reference contract), plus
bilingual_alignment.md, verification_report.md, evidence_map.json under --output.
Pure standard library; no third-party deps.
"""
import argparse
import json
import os
import re
import sys
from collections import Counter

QUALIFIERS = {
    "uncertain": ["尚不清楚", "不确定", "未知"], "unclear": ["尚不清楚", "不清楚"],
    "may": ["可能", "可"], "might": ["可能"], "could": ["可能", "可以"],
    "possibly": ["可能"], "suggest": ["提示", "表明", "暗示", "提示"],
    "imply": ["暗示", "意味着", "提示"], "indicate": ["提示", "表明", "显示"],
    "show": ["表明", "显示", "证明"], "demonstrate": ["表明", "证明", "证实"],
    "confirm": ["证实", "确认", "证明"], "prove": ["证明"], "establish": ["确立", "证实"],
    "associated": ["相关", "关联"], "correlated": ["相关"], "although": ["尽管", "虽然"],
    "whereas": ["而", "然而"], "however": ["然而", "但是"], "despite": ["尽管", "虽然"],
    "preliminary": ["初步"], "in vitro": ["体外", "离体"], "in vivo": ["体内", "在体"],
}
NEGATION = {
    "not": ["不", "未", "没有", "无", "非"], "no": ["无", "没有", "不", "非"],
    "without": ["不", "无", "未", "没有"], "never": ["从不", "从未", "绝不"],
    "none": ["没有", "无", "均不", "无一"], "cannot": ["不能", "无法", "不可能"],
    "only": ["仅", "只", "只有"], "except": ["除", "除了"], "unless": ["除非"],
}
HARD_NEGATION = {"not", "no", "without", "never", "none", "cannot", "only", "except", "unless"}


def load_json(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def compact(s):
    return re.sub(r"\s+", "", s or "")


def check_citations(src, tgt_c):
    missing = []
    for m in re.finditer(r"\[\s*\d+(?:\s*[-,–]\s*\d+)*\s*\]", src):
        if compact(m.group(0)) not in tgt_c:
            missing.append(m.group(0))
    return missing


def check_figrefs(src, tgt_c):
    missing = []
    for m in re.finditer(r"(?:Fig(?:ure)?\.?|Table|Eq(?:uation)?\.?|Eq\.)\s*(\d+[a-z]?(?:\s*[-,–]\s*\d+[a-z]?)?)", src, re.I):
        nums = re.findall(r"\d+[a-z]?", m.group(0))
        if nums and not any(n in tgt_c for n in nums):
            missing.append(m.group(0))
    return missing


def check_numbers(src, tgt_c):
    missing = []
    for m in re.finditer(r"\d+(?:\.\d+)?(?:\s*(?:%|nm|μm|mm|cm|m|s|ms|K|eV|kJ|mol|M|Pa|bar|Hz|kHz|MHz|GHz|V|A|W|L|mL|g|mg|kg|°C|℃))", src):
        num = re.search(r"\d+(?:\.\d+)?", m.group(0))
        if num and num.group(0) not in tgt_c:
            missing.append(m.group(0))
    return missing


def check_negation(src, tgt):
    issues = []
    for tok in re.findall(r"[A-Za-z]+", src):
        low = tok.lower()
        if low in NEGATION:
            if not any(h in tgt for h in NEGATION[low]):
                issues.append(tok)
    return issues


def check_qualifiers(src, tgt):
    issues = []
    low_src = src.lower()
    for key, hints in QUALIFIERS.items():
        if re.search(r"\b" + re.escape(key) + r"\b", low_src):
            if not any(h in tgt for h in hints):
                issues.append(key)
    return issues


def glossary_consistency(seg, glossary):
    src, tgt = seg.get("source", "") or "", seg.get("target", "") or ""
    problems = []
    for term, target in glossary.items():
        if re.search(r"\b" + re.escape(term) + r"\b", src):
            if target and target not in tgt:
                problems.append({"term": term, "expected": target})
    return problems


def map_contract_field(field, canonical):
    f = field.lower()
    if any(k in f for k in ("glossary", "term", "术语", "词表")):
        return canonical["terminology_table"]
    if any(k in f for k in ("verif", "核验", "check", "审校", "report")):
        return canonical["verification_report"]
    if any(k in f for k in ("summary", "cover", "概", "统计")):
        return canonical["verification_report"]["summary"]
    if any(k in f for k in ("translat", "bilingual", "对照", "译文", "翻译", "segment", "段落", "align")):
        return canonical["translation"]
    return canonical


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    ap.add_argument("--output", required=True)
    args = ap.parse_args()

    os.makedirs(args.output, exist_ok=True)
    work = args.work

    manifest = load_json(os.path.join(work, "case_manifest.json")) if os.path.isfile(os.path.join(work, "case_manifest.json")) else {}
    case_id = manifest.get("case_id")
    output_contract = manifest.get("output_contract") or {}

    segments = []
    if os.path.isfile(os.path.join(work, "segments.json")):
        segments = load_json(os.path.join(work, "segments.json")).get("segments", [])

    translations = []
    if os.path.isfile(os.path.join(work, "translations.json")):
        translations = load_json(os.path.join(work, "translations.json")).get("segments", [])

    tr_by_id = {t.get("seg_id"): t for t in translations if t.get("seg_id")}
    src_ids = [s["seg_id"] for s in segments]
    tr_ids = list(tr_by_id.keys())
    missing = [i for i in src_ids if i not in tr_ids]
    extra = [i for i in tr_ids if i not in src_ids]
    duplicated = [i for i, c in Counter(tr_ids).items() if c > 1]

    glossary = {}
    if os.path.isfile(os.path.join(work, "glossary.json")):
        for t in load_json(os.path.join(work, "glossary.json")).get("terms", []):
            if t.get("source") and t.get("target"):
                glossary[t["source"]] = t["target"]

    # per-segment verification + canonical translation structure
    out_segments = []
    needs_human_review = []
    for seg in translations:
        sid = seg.get("seg_id")
        src = seg.get("source", "") or ""
        tgt = seg.get("target", "") or ""
        tgt_c = compact(tgt)
        if not tgt:
            missing.append(sid)
            out_segments.append({
                "seg_id": sid, "page": seg.get("page"), "kind": seg.get("kind"),
                "loc": seg.get("locator"), "src": src, "tgt": "",
                "status": "untranslated", "flags": seg.get("flags", []),
                "verification": {"numbers": "warn", "citations": "warn", "figrefs": "warn",
                                 "negation": "warn", "qualifiers": "warn", "referents": "warn"},
            })
            needs_human_review.append({"item": "未译段", "loc": seg.get("locator") or sid, "reason": "无译文", "suggestion": "补译或标注原因"})
            continue
        miss_cit = check_citations(src, tgt_c)
        miss_fig = check_figrefs(src, tgt_c)
        miss_num = check_numbers(src, tgt_c)
        miss_neg = check_negation(src, tgt)
        miss_qua = check_qualifiers(src, tgt)
        gloss_probs = glossary_consistency(seg, glossary)
        flags = seg.get("flags") or []
        verification = {
            "numbers": "ok" if not miss_num else "warn",
            "citations": "ok" if not miss_cit else "warn",
            "figrefs": "ok" if not miss_fig else "warn",
            "negation": "ok" if not miss_neg else "warn",
            "qualifiers": "ok" if not miss_qua else "warn",
            "referents": "ok" if not flags else "warn",
        }
        out_segments.append({
            "seg_id": sid, "page": seg.get("page"), "kind": seg.get("kind"),
            "loc": seg.get("locator"), "src": src, "tgt": tgt,
            "rationale": seg.get("rationale"), "sentences": seg.get("sentences"),
            "flags": flags, "verification": verification,
        })
        if miss_num:
            needs_human_review.append({"item": "数字/单位", "loc": seg.get("locator") or sid,
                                       "reason": "译文中未找到：%s" % ", ".join(sorted(set(miss_num))), "suggestion": "核对是否等价改写或遗漏"})
        if miss_cit:
            needs_human_review.append({"item": "文献引用", "loc": seg.get("locator") or sid,
                                       "reason": "缺失：" + ", ".join(sorted(set(miss_cit))), "suggestion": "引用标记应原位保留"})
        if miss_fig:
            needs_human_review.append({"item": "图表/公式编号", "loc": seg.get("locator") or sid,
                                       "reason": "缺失：" + ", ".join(sorted(set(miss_fig))), "suggestion": "编号应保留"})
        if miss_neg:
            needs_human_review.append({"item": "否定/限定", "loc": seg.get("locator") or sid,
                                       "reason": "缺失：" + ", ".join(sorted(set(miss_neg))), "suggestion": "否定/限定范围不得丢失"})
        if miss_qua:
            needs_human_review.append({"item": "限定强度", "loc": seg.get("locator") or sid,
                                       "reason": "缺失：" + ", ".join(sorted(set(miss_qua))), "suggestion": "限定/弱化词不得删除"})
        for g in gloss_probs:
            needs_human_review.append({"item": "术语一致性", "loc": seg.get("locator") or sid,
                                       "reason": "%s 未用锁定译名 %s" % (g["term"], g["expected"]), "suggestion": "按术语表回填"})

    # terminology table
    terminology_table = []
    if os.path.isfile(os.path.join(work, "glossary.json")):
        for t in load_json(os.path.join(work, "glossary.json")).get("terms", []):
            terminology_table.append({
                "src": t.get("source"), "tgt": t.get("target"),
                "abbrev": t.get("source") if t.get("kind") == "acronym" else t.get("abbrev"),
                "first_use": "page " + str(min(t.get("pages", [0]))) if t.get("pages") else None,
                "note": t.get("rationale") or t.get("note"),
                "status": t.get("status"),
            })

    coverage = {"total_source": len(src_ids), "total_translated": len(tr_ids),
                "missing": missing, "extra": extra, "duplicated": duplicated}

    if not translations:
        status, status_reason = "failed", "未生成任何译文段（translations.json 缺失或为空）"
    elif missing:
        status, status_reason = "partial", f"存在 {len(missing)} 个未翻译/未对齐的原文段"
    elif needs_human_review:
        status, status_reason = "partial", f"存在 {len(needs_human_review)} 项待人工确认"
    else:
        status, status_reason = "success", ""

    verification_report = {
        "summary": {"segments_total": len(src_ids), "segments_translated": len(tr_ids),
                    "terms_locked": len(glossary), "human_review_items": len(needs_human_review)},
        "needs_human_review": needs_human_review,
    }

    translation = {
        "title": None,
        "segments": out_segments,
        "figures_tables": [{"kind": "figure_caption", "ref": s.get("seg_id"), "loc": s.get("locator"),
                            "src": s.get("source", "")[:200], "tgt": s.get("target", "")[:200]}
                           for s in translations if s.get("kind") in ("caption", "formula", "table")],
        "references": [{"id": s.get("seg_id"), "src": s.get("source", "")[:200], "tgt": s.get("target", "")[:200],
                        "parsed": False, "note": "参考条目，需人工核对解析"} for s in translations if s.get("kind") == "reference"],
    }

    canonical = {
        "translation": translation,
        "terminology_table": terminology_table,
        "verification_report": verification_report,
    }

    evidence = [{"seg_id": s.get("seg_id"), "page": s.get("page"), "locator": s.get("locator"),
                 "source_quote": (s.get("source") or "")[:200], "target": (s.get("target") or "")[:200]}
                for s in translations]

    uncertainty = []
    for s in translations:
        for f in (s.get("flags") or []):
            uncertainty.append({"item": str(f), "loc": s.get("locator") or s.get("seg_id")})
    if os.path.isfile(os.path.join(work, "glossary.json")):
        for t in load_json(os.path.join(work, "glossary.json")).get("terms", []):
            if t.get("status") in ("review", "proposed"):
                uncertainty.append({"item": "术语未锁定", "reason": "status=" + str(t.get("status")),
                                    "suggestion": "确认译名 " + str(t.get("source"))})

    change_records = [{
        "id": "c1", "step": "assemble",
        "note": "result.json 由 verify_and_assemble.py 生成；output_contract 字段按名称启发式映射到规范结果，完整结构保留在 translation 中，并在 output_contract 镜像原字段",
        "output_contract_fields": list(output_contract.keys()),
    }]

    result = {
        "case_id": case_id,
        "status": status,
        "language_direction": "en2zh",
        "scope": "见 task.md",
        "translation": translation,
        "terminology_table": terminology_table,
        "verification_report": verification_report,
        "sources": [{"path": "input", "note": "逐段来源见 evidence 的 locator 与 source_quote"}],
        "evidence": evidence,
        "uncertainty": uncertainty,
        "change_records": change_records,
        "artifacts": [],
        "output_contract": {},
    }
    if status_reason:
        result["status_reason"] = status_reason
    # mirror output_contract: nested + top-level
    for field in output_contract:
        mapped = map_contract_field(field, canonical)
        result["output_contract"][field] = mapped
        result[field] = mapped

    # artifacts
    artifacts = []
    bpath = os.path.join(args.output, "bilingual_alignment.md")
    with open(bpath, "w", encoding="utf-8") as fh:
        fh.write("# 双语对照译文\n\n")
        for seg in translations:
            fh.write(f"## {seg.get('seg_id')}（第 {seg.get('page')} 页 · {seg.get('kind', '')}）\n\n")
            fh.write(f"- 定位：{seg.get('locator', '')}\n- 原文：{seg.get('source', '')}\n- 译文：{seg.get('target', '')}\n")
            if seg.get("rationale"):
                fh.write(f"- 依据：{seg.get('rationale')}\n")
            if seg.get("flags"):
                fh.write(f"- 标注：{'；'.join(seg['flags'])}\n")
            fh.write("\n")
    artifacts.append("bilingual_alignment.md")

    vpath = os.path.join(args.output, "verification_report.md")
    with open(vpath, "w", encoding="utf-8") as fh:
        fh.write(f"# 译文核验报告\n\n状态：{status}\n\n## 覆盖\n\n- 原文段：{coverage['total_source']}\n- 已译段：{coverage['total_translated']}\n- 漏译段：{len(missing)}\n- 重复段：{len(duplicated)}\n\n## 待人工确认\n\n")
        if not needs_human_review:
            fh.write("无\n")
        else:
            for it in needs_human_review:
                fh.write(f"- [{it.get('item')}] {it.get('loc')}：{it.get('reason')} → {it.get('suggestion')}\n")
    artifacts.append("verification_report.md")

    epath = os.path.join(args.output, "evidence_map.json")
    with open(epath, "w", encoding="utf-8") as fh:
        json.dump(evidence, fh, ensure_ascii=False, indent=2)
    artifacts.append("evidence_map.json")

    rpath = os.path.join(args.output, "result.json")
    artifacts.append("result.json")
    result["artifacts"] = artifacts
    with open(rpath, "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)

    print(json.dumps({"status": status, "status_reason": status_reason,
                      "summary": verification_report["summary"], "output": args.output,
                      "artifacts": artifacts}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
