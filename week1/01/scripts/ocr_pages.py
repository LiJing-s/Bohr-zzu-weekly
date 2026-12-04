#!/usr/bin/env python3
"""OCR only pages with little/no text layer, using actually installed tools.

Tesseract TSV supplies reading order, boxes and confidence. No OCR engine/language is
assumed. Missing dependencies produce status=unavailable and explicit page numbers.
"""
import argparse
import csv
import io
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parent))
from extract_pdf import normalize_scripts  # noqa: E402


def run(cmd,timeout=120):
    try:
        p=subprocess.run(cmd,capture_output=True,text=True,timeout=timeout)
        return p.returncode,p.stdout,p.stderr
    except subprocess.TimeoutExpired:
        return 124,"",f"timeout after {timeout}s"
    except FileNotFoundError:
        return 127,"",f"command not found: {cmd[0]}"


def choose_language(requested,task_text):
    code,out,err=run(["tesseract","--list-langs"],30)
    if code:
        return None,[],err
    available=[x.strip() for x in out.splitlines() if x.strip() and not x.startswith("List of")]
    if requested:
        wanted=requested.split("+")
    else:
        wanted=["eng"]
        if re.search(r"[\u4e00-\u9fff]",task_text) and "chi_sim" in available:
            wanted.append("chi_sim")
    missing=[x for x in wanted if x not in available]
    if missing:
        return None,available,"missing language data: "+",".join(missing)
    return "+".join(wanted),available,""


def parse_tsv(text,page,dpi):
    rows=list(csv.DictReader(io.StringIO(text),delimiter="\t"))
    groups={}
    for row in rows:
        if row.get("level")!="5" or not (row.get("text") or "").strip():
            continue
        try:
            conf=float(row.get("conf",-1))
            if conf < 0:
                continue
            key=(row["block_num"],row["par_num"],row["line_num"])
            x,y,w,h=(int(row[k]) for k in ("left","top","width","height"))
            word={"text":row["text"].strip(),"confidence":conf,
                  "loc":{"x0":x*72/dpi,"y0":y*72/dpi,"x1":(x+w)*72/dpi,"y1":(y+h)*72/dpi}}
            groups.setdefault(key,[]).append(word)
        except (ValueError,KeyError):
            continue
    lines=[]
    for key,words in groups.items():
        words.sort(key=lambda w:w["loc"]["x0"])
        loc={"x0":min(w["loc"]["x0"] for w in words),"y0":min(w["loc"]["y0"] for w in words),
             "x1":max(w["loc"]["x1"] for w in words),"y1":max(w["loc"]["y1"] for w in words)}
        weight=sum(max(1,len(w["text"])) for w in words)
        conf=sum(w["confidence"]*max(1,len(w["text"])) for w in words)/max(1,weight)
        lines.append({"page":page,"line_index":len(lines),"block_par_line":list(key),
                      "raw_text":" ".join(w["text"] for w in words),
                      "text":normalize_scripts(words),"loc":loc,"confidence":round(conf,2),"words":words})
    return lines


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--work",default="/app/work")
    ap.add_argument("--pages",default="",help="optional physical page numbers/ranges; default scanned pages")
    ap.add_argument("--lang",default="")
    ap.add_argument("--dpi",type=int,default=250)
    ap.add_argument("--psm",type=int,default=3,help="3=automatic page segmentation; use 6 only for verified single blocks")
    args=ap.parse_args()
    work=Path(args.work); data=json.loads((work/"pages.json").read_text(encoding="utf-8"))
    pdf=Path(data["pdf"])
    selected=[]
    if args.pages:
        for part in args.pages.split(","):
            if "-" in part:
                a,b=part.split("-",1);selected.extend(range(int(a),int(b)+1))
            elif part.strip():selected.append(int(part))
    else:
        selected=[p["page"] for p in data.get("pages",[]) if p.get("scanned")]
    result={"status":"skipped" if not selected else "pending","engine":None,"language":None,
            "dpi":args.dpi,"psm":args.psm,"pages":[],"uncertainties":[]}
    if not selected:
        (work/"ocr_pages.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
        print(json.dumps(result,ensure_ascii=False,indent=2));return 0
    if not shutil.which("tesseract") or not shutil.which("pdftoppm"):
        result["status"]="unavailable"
        result["uncertainties"]=[{"page":p,"reason":"Tesseract or pdftoppm is not installed; no OCR text was generated"} for p in selected]
        (work/"ocr_pages.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
        print(json.dumps(result,ensure_ascii=False,indent=2));return 0
    task=""
    if (work/"case_manifest.json").is_file():
        task=json.loads((work/"case_manifest.json").read_text(encoding="utf-8")).get("task","")
    lang,available,error=choose_language(args.lang,task)
    result["available_languages"]=available
    if not lang:
        result["status"]="unavailable";result["uncertainties"]=[{"page":p,"reason":error} for p in selected]
        (work/"ocr_pages.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
        print(json.dumps(result,ensure_ascii=False,indent=2));return 0
    result["engine"]="tesseract";result["language"]=lang
    out_dir=work/"ocr";out_dir.mkdir(exist_ok=True)
    for page in selected:
        base=out_dir/f"page-{page:04d}"
        code,_out,err=run(["pdftoppm","-f",str(page),"-l",str(page),"-r",str(args.dpi),"-png","-singlefile",str(pdf),str(base)],180)
        image=base.with_suffix(".png")
        if code or not image.is_file():
            result["pages"].append({"page":page,"status":"failed","reason":err[:300]});continue
        code,out,err=run(["tesseract",str(image),"stdout","-l",lang,"--psm",str(args.psm),"tsv"],240)
        (out_dir/f"page-{page:04d}.tsv").write_text(out,encoding="utf-8")
        if code:
            result["pages"].append({"page":page,"status":"failed","reason":err[:300]});continue
        lines=parse_tsv(out,page,args.dpi)
        confidences=[x["confidence"] for x in lines]
        mean=sum(confidences)/len(confidences) if confidences else 0.0
        status="success" if lines and mean>=70 else "partial"
        page_result={"page":page,"status":status,"image":str(image),"tsv":str(out_dir/f"page-{page:04d}.tsv"),
                     "mean_confidence":round(mean,2),"lines":lines}
        result["pages"].append(page_result)
        if status!="success":
            result["uncertainties"].append({"page":page,"reason":f"OCR mean confidence {mean:.1f}; inspect rendered page and low-confidence words"})
    statuses={p["status"] for p in result["pages"]}
    result["status"]="success" if statuses=={"success"} else ("failed" if statuses=={"failed"} else "partial")
    text=[]
    for page in result["pages"]:
        text.append(f"\n=== PAGE {page['page']} (OCR) ===\n")
        text.extend(x["text"]+"\n" for x in page.get("lines",[]))
    (work/"text"/f"{pdf.stem}-ocr.txt").write_text("".join(text),encoding="utf-8")
    (work/"ocr_pages.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps({"status":result["status"],"pages":[{"page":p["page"],"status":p["status"],
                      "mean_confidence":p.get("mean_confidence"),"lines":len(p.get("lines",[]))} for p in result["pages"]],
                      "uncertainties":result["uncertainties"],"output":str(work/"ocr_pages.json")},ensure_ascii=False,indent=2))
    return 0


if __name__=="__main__":
    sys.exit(main())
