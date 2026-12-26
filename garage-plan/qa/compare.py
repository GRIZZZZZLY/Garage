"""Сначала сравнить геометрию, затем проверить визуальные расхождения по PNG."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from statistics import mean

from PIL import Image, ImageChops, ImageStat

FIXED = {"rail","top","topInner","navActive","navBottom","primary","secondary","demo","dialogPrimary"}
# Заголовок с короткой строкой может иметь немного другую ширину текста.
ANCHORS = {"rail","top","navActive","navBottom","hero","car","adapter","primary","secondary",
           "firstMetric","metrics","firstColumn","secondColumn","tabs","firstCode","chart",
           "preview","report","modal","dialogPrimary","firstPanel"}


def compare_layout(reference, target):
    problems=[]
    if target.get("inner")!=reference["inner"]:
        problems.append("Разный размер клиентской области")
    count=0
    for name in sorted(ANCHORS & set(reference["elements"])):
        r=reference["elements"][name]["rect"]
        q=target.get("elements",{}).get(name,{}).get("rect")
        if not isinstance(q,list) or len(q)!=4 or not all(type(v) in (float,int) and abs(v)<100000 for v in q):
            problems.append(f"Нет координат {name}")
            continue
        count+=1
        limit=2 if name in FIXED else 4
        delta=[round(qi-ri,2) for qi,ri in zip(q,r)]
        if any(abs(x)>limit for x in delta):
            problems.append(f"{name} Δx,y,w,h = {delta}, допуск ±{limit} px")
    if not count:
        problems.append("Не сравнено ни одного элемента")
    return problems


def compare_png(src, dst, out):
    with Image.open(src) as f, Image.open(dst) as g:
        x=f.convert("RGB")
        y=g.convert("RGB")
    if x.size!=y.size:
        raise ValueError(f"PNG разных размеров {x.size} / {y.size}. Сверьте DPR.")
    raw=ImageChops.difference(x,y)
    maxdiff=ImageChops.lighter(ImageChops.lighter(raw.getchannel(0),raw.getchannel(1)),raw.getchannel(2))
    hist=maxdiff.histogram()
    out.parent.mkdir(parents=True,exist_ok=True)
    heat=maxdiff.point(lambda v:min(v*4,255))
    heat.save(out.with_suffix(".diff.png"))
    pair=Image.new("RGB",(x.width*2+8,x.height),(96,96,96))
    pair.paste(x);pair.paste(y,(x.width+8,0))
    pair.save(out.with_suffix(".pair.png"))
    return {"mean_abs_rgb":round(mean(ImageStat.Stat(raw).mean),3),
            "pixels_delta_over_24_percent":round(100*sum(hist[25:])/sum(hist),3)}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for k in ("ref","qt","out"):
        parser.add_argument("--"+k,required=True,type=Path)
    parser.add_argument("--scene",action="append",help="Например, home. Повторять для нескольких экранов.")
    parser.add_argument("--size",action="append",help="Например, 1366x768.")
    parser.add_argument("--images-only",action="store_true",help="Только обзор PNG без оценки вёрстки.")
    args=parser.parse_args()
    def read(base):
        return json.loads((base/"measurements.json").read_text(encoding="utf-8"))["measurements"]
    refs=read(args.ref)
    targets={} if args.images_only else read(args.qt)
    ids=[k for k in refs if (not args.size or k.split("/")[0] in args.size)
         and (not args.scene or k.split("/")[1] in args.scene)]
    if not ids:
        raise SystemExit("Нет выбранных эталонов")
    for value in args.size or []:
        if not any(k.startswith(value+"/") for k in ids):
            raise SystemExit("Нет такого размера в выборке "+value)
    for value in args.scene or []:
        if not any(k.endswith("/"+value) for k in ids):
            raise SystemExit("Нет такой сцены в выборке "+value)
    args.out.mkdir(exist_ok=True,parents=True)
    report={}
    for key in ids:
        if len(key.split("/"))!=2 or not all(t.replace("-","").isalnum() for t in key.split("/")):
            raise SystemExit("Недопустимый ключ")
        err=[] if args.images_only else compare_layout(refs[key],targets.get(key,{}))
        row={"issues":err,"geometry":"skipped" if args.images_only else ("fail" if err else "ok")}
        try:
            row.update(compare_png(args.ref/(key+".png"),args.qt/(key+".png"),args.out/key))
        except (ValueError,OSError) as exc:
            err.append(str(exc))
        report[key]=row
        print(key, row["geometry"], *err)
    (args.out/"summary.json").write_text(json.dumps(report,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    print("Числа по PNG служат для поиска различий. Проверьте пары экранов вручную.")
    if any(v["issues"] for v in report.values()):
        raise SystemExit(1)


if __name__=="__main__":
    main()

