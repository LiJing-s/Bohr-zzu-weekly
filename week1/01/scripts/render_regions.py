#!/usr/bin/env python3
"""Render physical pages and table regions as real PNGs for visual verification."""
import argparse
import json
import math
import subprocess
import sys
from pathlib import Path


def run(cmd):
    try:
        p=subprocess.run(cmd,capture_output=True,text=True,timeout=180)
        return p.returncode,p.stderr
    except FileNotFoundError:
        return 127,"pdftoppm not found"
    except subprocess.TimeoutExpired:
        return 124,"render timeout"


def parse_pages(text):
    result=[]
    for part in text.split(","):
        if "-" in part:
            a,b=part.split("-",1);result.extend(range(int(a),int(b)+1))
        elif part.strip():result.append(int(part))
    return sorted(set(result))


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--work",default="/app/work")
    ap.add_argument("--pages",default="")
    ap.add_argument("--tables",action="store_true")
    ap.add_argument("--dpi",type=int,default=170)
    args=ap.parse_args()
    work=Path(args.work);data=json.loads((work/"pages.json").read_text(encoding="utf-8"))
    pdf=data["pdf"];out=work/"renders";out.mkdir(exist_ok=True)
    records=[]
    selected=parse_pages(args.pages)
    for page in data.get("pages",[]):
        if page["page"] not in selected:continue
        base=out/f"page-{page['page']:04d}"
        code,err=run(["pdftoppm","-f",str(page["page"]),"-l",str(page["page"]),"-r",str(args.dpi),
                      "-png","-singlefile",pdf,str(base)])
        records.append({"kind":"page","page":page["page"],"path":str(base.with_suffix('.png')),
                        "status":"success" if code==0 and base.with_suffix('.png').is_file() else "failed","error":err[:200] if code else ""})
    if args.tables:
        tables=json.loads((work/"tables.json").read_text(encoding="utf-8")) if (work/"tables.json").is_file() else []
        page_map={p["page"]:p for p in data.get("pages",[])}
        for i,table in enumerate(tables,1):
            page=page_map.get(table["page"])
            if not page:continue
            scale=args.dpi/72;loc=table["loc"]
            x=max(0,math.floor((loc["x0"]-5)*scale));y=max(0,math.floor((loc["y0"]-5)*scale))
            w=max(20,math.ceil((loc["x1"]-loc["x0"]+10)*scale));h=max(20,math.ceil((loc["y1"]-loc["y0"]+10)*scale))
            base=out/f"page-{page['page']:04d}-table-{table.get('number') or i}"
            code,err=run(["pdftoppm","-f",str(page["page"]),"-l",str(page["page"]),"-r",str(args.dpi),
                          "-x",str(x),"-y",str(y),"-W",str(w),"-H",str(h),"-png","-singlefile",pdf,str(base)])
            records.append({"kind":"table","page":page["page"],"table":table.get("number"),"loc":loc,
                            "path":str(base.with_suffix('.png')),"status":"success" if code==0 and base.with_suffix('.png').is_file() else "failed",
                            "error":err[:200] if code else ""})
    (work/"render_manifest.json").write_text(json.dumps(records,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps({"status":"success" if records and all(x["status"]=="success" for x in records) else "partial",
                      "renders":records,"manifest":str(work/"render_manifest.json")},ensure_ascii=False,indent=2))
    return 0 if records else 2


if __name__=="__main__":sys.exit(main())
