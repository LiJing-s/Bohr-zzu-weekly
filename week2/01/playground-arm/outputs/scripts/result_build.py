#!/usr/bin/env python3
"""构建 result.json：合并 output_contract 字段 + case_id + 证据与核验记录。

规则：
- result.json 必须包含原 output_contract 的全部字段（字段名原样保留，不漏字段、
  不改字段名、不编造内容）；
- case_id 从 /input/case.json 提取，字段值由 --values 显式提供，缺失字段填 null 并
  记录到 missing_fields；
- 额外写入 status / partial / limitations / sources / uncertainty / change_records /
  files(sha256) / verification，便于独立复核；
- 对 outputs 目录内实际交付文件计算 SHA-256 与大小，保证图稿、预览、记录指向同一次运行。

用法：
  python3 result_build.py \
    --case /input/case.json \
    --outputs-dir /app/output \
    --values values.json \
    --status partial \
    --spec /app/work/spec.json \
    --verify-json /app/output/verify.json \
    --notes-file /app/work/notes.json \
    --out /app/output/result.json

values.json 示例（键为 output_contract 字段名）：
  {"editable_source": "figure.svg", "preview_png": "figure.png", "export_pdf": "figure.pdf",
   "source_notes": "figure_sources.md"}
路径相对 outputs-dir 解析；值可为字符串（文件路径）、对象或数组。
退出码：0 = 成功；1 = 找不到 case_id；2 = 参数/文件错误。
"""

import argparse
import hashlib
import json
import os
import sys


def _find_case_id(case):
    if not isinstance(case, dict):
        return None
    for k in ("case_id", "caseId", "id", "case"):
        v = case.get(k)
        if isinstance(v, str) and v.strip():
            return v
        if isinstance(v, int):
            return str(v)
    # 嵌套：case.meta.case_id 之类
    for k, v in case.items():
        if isinstance(v, dict):
            r = _find_case_id(v)
            if r:
                return r
    return None


def _find_contract(case):
    """从 case.json 中定位 output_contract，返回字段名列表。"""
    if not isinstance(case, dict):
        return []
    for k in ("output_contract", "outputs_contract", "outputs", "contract", "output_contract_fields", "expected_outputs"):
        v = case.get(k)
        fields = _fields_from(v)
        if fields:
            return fields
    # 递归查找
    for k, v in case.items():
        if isinstance(v, dict):
            r = _find_contract(v)
            if r:
                return r
    return []


def _fields_from(v):
    if isinstance(v, dict):
        return list(v.keys())
    if isinstance(v, list):
        out = []
        for x in v:
            if isinstance(x, str):
                out.append(x)
            elif isinstance(x, dict):
                for fk in ("name", "field", "id", "key", "path"):
                    if isinstance(x.get(fk), str):
                        out.append(x[fk])
                        break
        return out
    return []


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def _resolve(value, outputs_dir):
    """把字符串值解析为文件路径并附加 sha256/size；非字符串原样返回。"""
    if isinstance(value, str):
        p = value
        if not os.path.isabs(p):
            p = os.path.join(outputs_dir, p)
        if os.path.isfile(p):
            return {"path": p, "rel_path": os.path.relpath(p, outputs_dir),
                    "sha256": _sha256(p), "size": os.path.getsize(p)}
        return {"path": p, "exists": False, "error": "file not found"}
    return value


def main():
    ap = argparse.ArgumentParser(description="构建 result.json")
    ap.add_argument("--case", default=None, help="/input/case.json 路径")
    ap.add_argument("--case-id", default=None, help="case_id 显式覆盖")
    ap.add_argument("--contract-json", default=None, help="显式 output_contract JSON（字段名列表或对象）")
    ap.add_argument("--outputs-dir", required=True, help="交付文件目录 /app/output")
    ap.add_argument("--values", required=True, help="values.json：字段名 -> 值")
    ap.add_argument("--status", default="partial", choices=["success", "partial", "failed", "stuck"])
    ap.add_argument("--spec", default=None, help="spec.json（含来源证据）")
    ap.add_argument("--verify-json", default=None, help="render_export 的核验报告")
    ap.add_argument("--notes-file", default=None, help="额外说明 JSON（limitations/sources/uncertainty/change_records）")
    ap.add_argument("--out", required=True, help="输出 result.json 路径")
    args = ap.parse_args()

    case = {}
    if args.case and os.path.isfile(args.case):
        try:
            with open(args.case, "r", encoding="utf-8") as f:
                case = json.load(f)
        except Exception as e:
            print("警告：无法解析 case.json: %s" % e, file=sys.stderr)

    case_id = args.case_id or _find_case_id(case)
    if not case_id:
        print("错误：无法从 case.json 提取 case_id，且未提供 --case-id", file=sys.stderr)
        sys.exit(1)

    # 定位 output_contract 字段
    contract_fields = []
    if args.contract_json and os.path.isfile(args.contract_json):
        try:
            with open(args.contract_json, "r", encoding="utf-8") as f:
                cv = json.load(f)
            contract_fields = _fields_from(cv) if isinstance(cv, (dict, list)) else []
        except Exception as e:
            print("警告：无法解析 contract-json: %s" % e, file=sys.stderr)
    if not contract_fields:
        contract_fields = _find_contract(case)

    if not os.path.isfile(args.values):
        print("错误：values.json 不存在: %s" % args.values, file=sys.stderr)
        sys.exit(2)
    try:
        with open(args.values, "r", encoding="utf-8") as f:
            values = json.load(f)
    except Exception as e:
        print("错误：values.json 解析失败: %s" % e, file=sys.stderr)
        sys.exit(2)
    if not isinstance(values, dict):
        print("错误：values.json 顶层必须是对象", file=sys.stderr)
        sys.exit(2)

    notes = {}
    if args.notes_file and os.path.isfile(args.notes_file):
        try:
            with open(args.notes_file, "r", encoding="utf-8") as f:
                notes = json.load(f)
        except Exception as e:
            print("警告：notes-file 解析失败: %s" % e, file=sys.stderr)

    spec = {}
    if args.spec and os.path.isfile(args.spec):
        try:
            with open(args.spec, "r", encoding="utf-8") as f:
                spec = json.load(f)
        except Exception as e:
            print("警告：spec.json 解析失败: %s" % e, file=sys.stderr)

    verify = {}
    if args.verify_json and os.path.isfile(args.verify_json):
        try:
            with open(args.verify_json, "r", encoding="utf-8") as f:
                verify = json.load(f)
        except Exception as e:
            print("警告：verify-json 解析失败: %s" % e, file=sys.stderr)

    os.makedirs(args.outputs_dir, exist_ok=True)

    result = {"case_id": case_id}
    missing_fields = []
    for fld in contract_fields:
        if fld in values:
            result[fld] = _resolve(values[fld], args.outputs_dir)
        else:
            result[fld] = None
            missing_fields.append(fld)

    # 元数据字段（附加，不改动 contract 字段名）
    result["status"] = args.status
    result["partial"] = args.status in ("partial", "failed", "stuck")
    result["missing_fields"] = missing_fields
    if "limitations" in notes:
        result["limitations"] = notes["limitations"]
    result["sources"] = notes.get("sources", spec.get("sources", []))
    result["uncertainty"] = notes.get("uncertainty", spec.get("uncertain", []))
    result["change_records"] = notes.get("change_records", [])
    if spec.get("title"):
        result["diagram_title"] = spec["title"]
    if spec.get("kind"):
        result["diagram_kind"] = spec["kind"]
    result["verification"] = verify

    # 计算 outputs 目录内所有实际交付文件的校验值
    files = []
    if os.path.isdir(args.outputs_dir):
        for root, _, names in os.walk(args.outputs_dir):
            for n in sorted(names):
                p = os.path.join(root, n)
                if os.path.isfile(p):
                    files.append({"path": p, "rel_path": os.path.relpath(p, args.outputs_dir),
                                  "sha256": _sha256(p), "size": os.path.getsize(p)})
    result["files"] = files

    outdir = os.path.dirname(os.path.abspath(args.out))
    os.makedirs(outdir, exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)

    print("已写入 result.json: %s" % args.out)
    print("case_id=%s contract_fields=%d status=%s missing_fields=%s files=%d" % (
        case_id, len(contract_fields), args.status, ",".join(missing_fields) or "-", len(files)))
    sys.exit(0)


if __name__ == "__main__":
    main()
