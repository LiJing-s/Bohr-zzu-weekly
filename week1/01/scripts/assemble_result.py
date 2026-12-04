#!/usr/bin/env python3
"""Assemble task-specific answers, structured parsing and page-level evidence.

The baseline is intentionally partial until the Agent supplies task_result.json and
completes required reviews. All output_contract fields are emitted with exact names.
"""
import argparse
import datetime as dt
import json
import re
import shutil
import sys
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parent))
from inspect_input import contract_fields  # noqa: E402


def load(path,default):
    p=Path(path)
    return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else default


def bbox_locator(page,block):
    return {"block_index":block.get("block_index"),"bbox":block.get("loc"),
            "coordinate_system":"PDF points, top-left origin"}


def truncate(text,n=700):
    return text if len(text)<=n else text[:n-1]+"…"


def section_info(text):
    m=re.match(r"^([1-9]\d{0,2}(?:\.\d{1,3}){0,3})\s+(.+)$",text)
    if m:return m.group(1),m.group(2),m.group(1).count(".")+1
    return "",text,1


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--work",default="/app/work")
    ap.add_argument("--output",default="/app/output")
    args=ap.parse_args()
    work,out=Path(args.work),Path(args.output);out.mkdir(parents=True,exist_ok=True)
    manifest=load(work/"case_manifest.json",{})
    page_data=load(work/"pages.json",{"pages":[]})
    tables=load(work/"tables.json",[])
    ocr=load(work/"ocr_pages.json",{"status":"skipped","pages":[],"uncertainties":[]})
    task_path=work/"task_result.json"
    task=load(task_path,{})
    diagnostics=load(work/"diagnostics.json",{})
    source=page_data.get("pdf") or (manifest.get("pdfs") or [{}])[0].get("path","unknown.pdf")
    source_name=Path(source).name
    pages=page_data.get("pages",[])
    evidence=[]
    evidence_by_id={}

    def add_block_evidence(page,block,kind,quote=None):
        eid=f"p{page['page']:04d}-b{block.get('block_index',0):03d}"
        if eid not in evidence_by_id:
            item={"id":eid,"source":source_name,"page":page["page"],"locator":bbox_locator(page,block),
                  "quote":truncate(quote if quote is not None else block.get("raw_text",block.get("paragraph_text",""))),
                  "kind":[kind]}
            evidence_by_id[eid]=item;evidence.append(item)
        elif kind not in evidence_by_id[eid]["kind"]:
            evidence_by_id[eid]["kind"].append(kind)
        return eid

    table_blocks=set()
    table_by_caption={}
    for i,table in enumerate(tables,1):
        table["id"]=f"p{table['page']:04d}-table-{table.get('number') or i}"
        table_by_caption[(table["page"],table.get("caption"))]=table
        for bi in table.get("evidence",{}).get("block_indices",[]):
            table_blocks.add((table["page"],bi))
    for page in pages:
        for candidate in page.get("table_candidates",[]):
            for bi in candidate.get("block_indices",[]):
                table_blocks.add((page["page"],bi))

    # Title and author/affiliation blocks from the physical first page.
    title_block=None;title_score=0
    if pages:
        first=pages[0]
        for block in first.get("blocks",[]):
            if block.get("tag") in {"margin_note","running_header","running_footer","page_number","table_caption","figure_caption"}:
                continue
            text=block.get("paragraph_text","").strip()
            if not 4<=len(text)<=250 or block["loc"]["y0"]>first["height"]*0.45 or text.lower()=="abstract":
                continue
            sizes=[line.get("font",{}).get("size") or line.get("height",0) for line in block.get("lines",[])]
            score=max(sizes or [0])
            if score>title_score:title_block,title_score=block,score
    abstract_heading=None
    if pages:
        for block in pages[0].get("blocks",[]):
            if block.get("paragraph_text","").strip().lower().strip(" :.")=="abstract":
                abstract_heading=block;break
    title=title_block.get("paragraph_text","") if title_block else ""
    title_eid=add_block_evidence(pages[0],title_block,"title") if title_block and pages else None
    authors=[];affiliations=[];author_evidence=[]
    if pages:
        started=title_block is None
        for block in pages[0].get("blocks",[]):
            if block is title_block:started=True;continue
            if block is abstract_heading:break
            if not started or block.get("tag") in {"margin_note","running_header","running_footer","page_number","footnote"}:continue
            lines=[x["raw_text"].strip() for x in block.get("lines",[]) if x.get("raw_text","").strip()]
            if not lines:continue
            authors.append(lines[0]);author_evidence.append(add_block_evidence(pages[0],block,"author"))
            for line in lines[1:]:
                if "@" not in line:affiliations.append(line)
    abstract_parts=[];abstract_evidence=[]
    if pages and abstract_heading is not None:
        active=False
        for block in pages[0].get("blocks",[]):
            if block is abstract_heading:active=True;abstract_evidence.append(add_block_evidence(pages[0],block,"abstract_heading"));continue
            if not active:continue
            if block.get("tag") in {"heading","table_caption","figure_caption","footnote","running_footer","page_number"}:break
            abstract_parts.append(block.get("paragraph_text",""));abstract_evidence.append(add_block_evidence(pages[0],block,"abstract"))
    abstract=" ".join(x for x in abstract_parts if x).strip()

    sections=[];figures=[];formulas=[];footnotes=[];marginals=[];references=[];reading_order=[]
    in_references=False
    for page in pages:
        for block in page.get("blocks",[]):
            tag=block.get("tag","body");text=block.get("paragraph_text","").strip()
            if not text:continue
            eid=add_block_evidence(page,block,tag)
            reading_order.append({"page":page["page"],"block_index":block.get("block_index"),"type":tag,"evidence_id":eid})
            if (page["page"],block.get("block_index")) in table_blocks:continue
            if tag=="heading" and block is not title_block and text.lower().strip(" :.")!="abstract":
                number,heading,level=section_info(text)
                if heading.lower() in {"references","bibliography"}:in_references=True
                sections.append({"number":number,"title":heading,"level":level,"page":page["page"],
                                 "loc":block["loc"],"evidence_id":eid,"content":[]})
            elif tag=="figure_caption":
                images=page.get("images",[]);image_loc=None
                if images:image_loc=min(images,key=lambda image:abs(image["y1"]-block["loc"]["y0"]))
                figures.append({"caption":text,"page":page["page"],"loc":block["loc"],"image_loc":image_loc,"evidence_id":eid})
            elif tag in {"footnote","footnote_anchor"}:
                footnotes.append({"text":text,"page":page["page"],"loc":block["loc"],"evidence_id":eid})
            elif tag in {"running_header","running_footer","page_number","margin_note"}:
                marginals.append({"type":tag,"text":text,"page":page["page"],"loc":block["loc"],"evidence_id":eid})
            elif in_references and tag=="body":
                references.append({"text":text,"page":page["page"],"loc":block["loc"],"evidence_id":eid})
            elif tag=="body" and len(text)<350:
                math_chars=sum(c in "αβγδεζηθικλμνξπρστυφχψωΓΔΘΛΞΠΣΦΨΩ∑∏∫√∂∇∞±×÷·≤≥≠≈" for c in text)
                scripted=bool(re.search(r"[A-Za-z0-9][\^_][A-Za-z0-9]",text))
                if (math_chars or scripted) and (len(text.split())<=30 or math_chars>=2):
                    formulas.append({"text":text,"raw_text":block.get("raw_text",text),"latex":None,
                                     "page":page["page"],"loc":block["loc"],"evidence_id":eid,
                                     "needs_review":True,
                                     "note":"normalized text is not claimed to be LaTeX or glyph-complete; inspect the original region before semantic conversion"})
            if sections and tag=="body" and not in_references:
                sections[-1]["content"].append({"text":text,"evidence_id":eid})

    # Nest the flat, ordered section list without changing its evidence links.
    roots=[];stack=[]
    for section in sections:
        node={k:v for k,v in section.items() if k!="content"};node["children"]=[]
        while stack and stack[-1]["level"]>=section["level"]:stack.pop()
        if stack:stack[-1]["children"].append(node)
        else:roots.append(node)
        stack.append(node)

    ocr_by_page={p["page"]:p for p in ocr.get("pages",[])}
    page_summaries=[]
    for page in pages:
        op=ocr_by_page.get(page["page"],{})
        page_summaries.append({"page":page["page"],"scanned":page.get("scanned",False),
                               "ocr":bool(op),"ocr_status":op.get("status"),"ocr_confidence":op.get("mean_confidence"),
                               "estimated_columns":page.get("column_estimate",{}).get("estimated_columns"),
                               "text_characters":page.get("n_chars",0),"loc":{"width":page["width"],"height":page["height"]}})
        for line in op.get("lines",[]):
            eid=f"p{page['page']:04d}-ocr-l{line['line_index']:03d}"
            evidence.append({"id":eid,"source":source_name,"page":page["page"],
                             "locator":{"line_index":line["line_index"],"bbox":line["loc"],"ocr_confidence":line["confidence"]},
                             "quote":line["raw_text"],"kind":["ocr"]})

    # Human-readable document, grouping reconstructed tables at their captions.
    doc=["# "+(title or source_name),f"\nSource: `{source_name}`; physical page numbers are 1-based.\n"]
    plain=[]
    for page in pages:
        doc.append(f"\n## Physical page {page['page']}\n")
        op=ocr_by_page.get(page["page"],{})
        if page.get("scanned") and op.get("lines"):
            for line in op["lines"]:doc.append(line["text"]+"\n");plain.append(line["text"])
            continue
        doc.append(f"=== PAGE {page['page']} ===")
        for block in page.get("blocks",[]):
            tag=block.get("tag","body");text=block.get("paragraph_text","").strip();bi=block.get("block_index")
            if not text or (page["page"],bi) in table_blocks or tag in {"running_header","running_footer","page_number"}:continue
            if block is title_block:continue
            if tag=="table_caption":
                table=table_by_caption.get((page["page"],text))
                if table is None:
                    table=next((t for t in tables if t["page"]==page["page"] and t.get("caption")==text),None)
                doc.append("\n### "+text+"\n")
                if table and table.get("markdown"):doc.append(table["markdown"]+"\n")
                else:doc.append(block.get("raw_text",text)+"\n")
                plain.append(text)
            elif tag=="heading":doc.append("\n### "+text+"\n");plain.append(text)
            elif tag=="figure_caption":doc.append("\n*"+text+"*\n");plain.append(text)
            elif tag in {"footnote","footnote_anchor","margin_note"}:doc.append("> "+tag+": "+text+"\n");plain.append(text)
            else:doc.append(text+"\n");plain.append(text)
    if marginals:
        doc.append("\n## Running headers, footers and margin notes\n")
        for item in marginals:doc.append(f"- p. {item['page']} `{item['type']}`: {item['text']}")
    (out/"document.md").write_text("\n".join(doc),encoding="utf-8")
    table_doc=[]
    for table in tables:
        table_doc.extend([f"## Table {table.get('number')} — physical page {table['page']}",table.get("caption",""),table.get("markdown",""),""])
    (out/"tables.md").write_text("\n".join(table_doc),encoding="utf-8")

    parse={"title":title,"authors":authors,"affiliations":affiliations,"abstract":abstract,
           "sections":sections,"section_hierarchy":roots,"tables":tables,"formulas":formulas,"figures":figures,
           "footnotes":footnotes,"references":references,"headers_footers":marginals,"pages":page_summaries,
           "reading_order":reading_order,"full_text":"\n".join(plain),
           "title_evidence":title_eid,"abstract_evidence":abstract_evidence,"author_evidence":author_evidence}

    # Evidence for tables uses the reconstructed region and verbatim caption/raw table text.
    for table in tables:
        eid=table["id"]
        evidence.append({"id":eid,"source":source_name,"page":table["page"],
                         "locator":{"table":table.get("number"),"bbox":table["loc"],"n_rows":table["n_rows"],"n_cols":table["n_cols"]},
                         "quote":truncate((table.get("caption","")+"\n"+table.get("raw_text","")).strip()),
                         "kind":["table"]})
        table["evidence_id"]=eid
    fields=contract_fields(manifest.get("output_contract",{}))
    supplied=task.get("fields",{}) if isinstance(task.get("fields",{}),dict) else {}
    aliases={"paper":"title","metadata":"title","正文":"full_text","全文":"full_text","标题":"title","作者":"authors",
             "单位":"affiliations","摘要":"abstract","章节":"sections","章节层级":"section_hierarchy","表格":"tables",
             "公式":"formulas","图":"figures","图题":"figures","脚注":"footnotes","参考文献":"references",
             "页眉页脚":"headers_footers","页面":"pages","阅读顺序":"reading_order","原文":"full_text"}
    field_sources={};issues=[];uncertainty=list(task.get("uncertainty",[]))
    result={"case_id":manifest.get("case_id","unknown"),"output_contract":manifest.get("output_contract",{})}
    for field in fields:
        name=field["name"]
        if name in supplied:value=supplied[name];origin="agent"
        elif name in task and name not in {"status","status_reason","uncertainty","change_records","reviews"}:
            value=task[name];origin="agent"
        else:
            key=name
            if key=="answer" and task.get("answer"):value=task["answer"];origin="agent"
            else:
                key=aliases.get(key,key)
                if key=="metadata":value={"title":title,"authors":authors,"affiliations":affiliations};origin="auto"
                elif key in parse:value=parse[key];origin="auto"
                else:
                    value=parse;origin="generic_fallback"
                    issues.append(f"contract field '{name}' has no task-specific value; generic parse was retained as a partial fallback")
        result[name]=value;field_sources[name]=origin
    if not fields:
        result.update(parse)
    if not task_path.is_file():issues.append("task_result.json is absent; baseline parsing is not a task-specific final answer")

    reviewed={r.get("target") for r in task.get("reviews",[]) if isinstance(r,dict)}
    for table in tables:
        if table.get("needs_review"):
            if table["id"] in reviewed:table["review_status"]="agent_reviewed"
            else:
                msg=f"Table {table.get('number')} on physical page {table['page']} requires visual review of columns, blanks and merged cells"
                uncertainty.append({"type":"table_review","page":table["page"],"table":table.get("number"),"reason":msg})
                issues.append(f"unreviewed complex table: {table['id']}")
    uncertainty.extend(ocr.get("uncertainties",[]))
    if ocr.get("status") in {"partial","failed","unavailable"}:issues.append(f"OCR status is {ocr['status']}")
    for warning in diagnostics.get("warnings",[]):
        uncertainty.append({"type":"extraction_warning","detail":warning})
    if not pages:issues.append("no PDF pages were extracted")
    if manifest.get("case_id","unknown")=="unknown":issues.append("case_id is missing")

    requested_status=task.get("status","partial" if not task_path.is_file() else "success")
    status=requested_status
    if issues and status=="success":status="partial"
    status_reason="; ".join(dict.fromkeys(issues))
    if task.get("status_reason"):status_reason="; ".join(x for x in [task["status_reason"],status_reason] if x)
    now=dt.datetime.now(dt.timezone.utc).isoformat()
    changes=[{"time":now,"type":"native_block_extraction","detail":{"pages":len(pages),"mutool_used":diagnostics.get("mutool_used",False)}},
             {"time":now,"type":"table_reconstruction","detail":{"tables":len(tables),"reviewed":len(reviewed)}},
             {"time":now,"type":"ocr","detail":{"status":ocr.get("status"),"engine":ocr.get("engine"),"language":ocr.get("language")}},
             {"time":now,"type":"assembly","detail":{"contract_fields":len(fields),"field_sources":field_sources}}]
    changes.extend(task.get("change_records",[]))
    sources=[{"path":source,"kind":"pdf"},{"path":manifest.get("task_path","/input/task.md"),"kind":"task"},
             {"tools":{"poppler":bool(shutil.which("pdftotext")),"mupdf":bool(shutil.which("mutool")),
                       "tesseract":bool(shutil.which("tesseract"))},"ocr_engine":ocr.get("engine")}]
    # Serialize only after table evidence IDs and Agent review statuses have been attached.
    (out/"evidence.json").write_text(json.dumps(evidence,ensure_ascii=False,indent=2),encoding="utf-8")
    (out/"parse.json").write_text(json.dumps(parse,ensure_ascii=False,indent=2),encoding="utf-8")
    artifacts=["document.md","tables.md","parse.json","evidence.json","validation_report.json","result.json"]
    result.update({"status":status,"status_reason":status_reason,"sources":sources,"evidence":evidence,
                   "uncertainty":uncertainty,"change_records":changes,"artifacts":artifacts,"parse":parse,
                   "field_sources":field_sources})
    validation={"case_id_match":manifest.get("case_id","unknown")!="unknown",
                "contract_fields":[{"name":f["name"],"present":f["name"] in result,"source":field_sources.get(f["name"])} for f in fields],
                "issues":issues,"artifact_paths":artifacts,"status":status,
                "note":"structural validation does not prove scientific correctness or a platform score"}
    (out/"validation_report.json").write_text(json.dumps(validation,ensure_ascii=False,indent=2),encoding="utf-8")
    (out/"result.json").write_text(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False),encoding="utf-8")
    print(json.dumps({"status":status,"case_id":result["case_id"],"contract_fields":validation["contract_fields"],
                      "issues":issues,"artifacts":artifacts,"result":str(out/"result.json")},ensure_ascii=False,indent=2))
    return 0


if __name__=="__main__":sys.exit(main())
