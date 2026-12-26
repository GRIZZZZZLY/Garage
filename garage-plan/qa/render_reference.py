"""Воспроизводимые экраны и геометрия Garage. Запускать только для вложенного HTML."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path

from playwright.sync_api import sync_playwright

PLAN = Path(__file__).resolve().parents[1]
HTML = PLAN / "reference" / "Garage-Prototype.html"
HASH = "2a375427a05c57a85521d2d4cec663ab3275b701a9ae421305126483761326ed"
CLOCK = datetime(2026, 12, 25, 16, 0, 0, tzinfo=timezone.utc)
# Применяем события к DOM на чистой странице, не касаясь реальных портов.
SCENES = {
    "home": [], "unplugged": ["demo","disconnect"],
    "scenarios": ["demo"], "adapter": ["demo","disconnect","connect"],
    "bluetooth": ["demo","disconnect","connect","transport:spp"],
    "ble": ["demo","disconnect","connect","transport:ble"],
    "consent": ["demo","disconnect","connect","verify","?read"],
    "kalina": ["demo","case:ok"], "repaired": ["demo","case:repair"],
    "unknown": ["demo","case:fresh"], "no-vin": ["demo","case:missing"],
    "assign": ["demo","case:missing","assign"],
    "conflict": ["demo","case:conflict"], "partial": ["demo","case:partial"],
    "no-ecu": ["demo","case:noecu"], "no-adapter": ["demo","case:absent"],
    "codes": ["nav:diag"], "freeze": ["issue:P0301"], "pending": ["issue:P0133"],
    "values": ["nav:diag","diag:values"], "systems": ["diag:blocks"],
    "extended": ["diag:blocks","extended","doExtended","?closed"],
    "log": ["nav:diag","diag:log"], "monitor": ["nav:monitor"],
    "overlay": ["nav:monitor","=second:2"], "gap": ["demo","case:partial","nav:monitor"],
    "mark": ["nav:monitor","mark"], "history": ["nav:history"],
    "compare": ["compare"], "note": ["nav:diag","memo"], "profile": ["carEdit"],
    "service": ["nav:care"], "new-job": ["nav:care","newJob"],
    "owner": ["nav:reports"], "workshop": ["nav:reports","report:shop"],
    "config": ["nav:tune"], "cluster": ["nav:tune","+trip","+clock","+temp"],
    "preview": ["nav:tune","+trip","+clock","preview"],
    "backups": ["nav:tune","config:copies"],
    "versions": ["nav:tune","+trip","preview","apply","config:journal"],
    "firmware": ["nav:fw"], "assistant": ["nav:assistant"], "answer": ["issue:P0301","ask:P0301"],
    "settings": ["nav:settings"], "help": ["help"], "alerts": ["bell"],
    "day": ["nav:settings","theme:day","nav:home"],
    "night": ["nav:settings","theme:night","nav:home"],
}
SIZES = [(1366,768),(1280,800),(1440,900),(1920,1080),(1093,614),
         (1024,640),(960,600),(911,512),(900,700),(768,820),(390,844)]
SELECTORS = {
    "rail":".rail", "logo":".rail .brand", "navActive":".rail .nav.active",
    "top":".bar","topInner":".bar-inner","demo":".demo","main":"main",
    "heading":".head h1","head":".head","hero":".hero","heroText":".hero-copy",
    "car":".vehicle-art","adapter":".adapter-art","heroTitle":".hero h1",
    "primary":".hero .prime","secondary":".hero-action button:nth-child(2)",
    "firstMetric":".kpis .kpi:first-child","metrics":".kpis","metricValue":".kpi .num",
    "navBottom":".navbot","firstPanel":"main .panel:not(.kpi)",
    "firstColumn":".cols > :first-child","secondColumn":".cols > :nth-child(2)",
    "tabs":".tabs","firstCode":".issuecode","chart":"#plot","preview":"#cluster",
    "report":".report-page","modal":"dialog[open]","dialogTitle":".modal-top h2",
    "dialogPrimary":"dialog .prime","footer":".endline"
}
MEASURE = """sels => {
  const values = {};
  for (const [k,v] of Object.entries(sels)) {
    const n = document.querySelector(v);
    if(!n || n.getClientRects().length===0) continue;
    const c=getComputedStyle(n), r=n.getBoundingClientRect();
    const rect=[r.x,r.y,r.width,r.height].map(x=>Math.round(x*100)/100);
    values[k]={rect,font:c.fontSize,weight:c.fontWeight,line:c.lineHeight,
      radius:c.borderTopLeftRadius,padding:c.padding,gap:c.gap,fg:c.color,bg:c.backgroundColor};
  }
  return {inner:[innerWidth,innerHeight],page:[document.documentElement.scrollWidth,
    document.documentElement.scrollHeight],title:document.title,elements:values};
}"""


def open_ref(browser, wh):
    w,h = wh
    ctx=browser.new_context(viewport={"width":w,"height":h},device_scale_factor=1,
                            offline=True,locale="ru-RU",timezone_id="Europe/Moscow",
                            reduced_motion="reduce")
    ctx.route("**/*",lambda route:route.continue_() if route.request.url.startswith(("file:", "data:", "blob:")) else route.abort())
    tab=ctx.new_page()
    tab.set_default_timeout(5000)
    tab.clock.set_fixed_time(CLOCK)
    failures=[]
    tab.on("pageerror",lambda ex:failures.append(str(ex)))
    tab.on("request",lambda req:failures.append(req.url) if req.url.startswith(("http:","https:","ws:","wss:")) else None)
    tab.goto(HTML.as_uri())
    tab.evaluate("document.fonts.ready")
    tab.add_style_tag(content="#snack{display:none!important}*{transition:none!important;animation:none!important;caret-color:transparent!important}")
    return ctx,tab,failures


def go(tab,step):
    if step=="?closed":
        tab.wait_for_selector("dialog[open]",state="detached")
    elif step.startswith("?"):
        tab.wait_for_selector(f'dialog[open] [data-a="{step[1:]}"]')
    elif step.startswith("+"):
        tab.locator("#cfg-"+step[1:]).evaluate("n=>n.click()")
    elif step.startswith("="):
        key,val=step[1:].split(":")
        tab.select_option("#"+key,val)
    else:
        tab.evaluate("""action=>{
        const q='[data-a="'+action+'"]';
        const scope=document.querySelector('dialog[open]')||document;
        const el=[...scope.querySelectorAll(q)].find(n=>n.getClientRects().length)||scope.querySelector(q);
        if (!el||el.disabled)throw Error('Control missing: '+action);
        el.click();
        }""",step)


def capture(browser,wh,scene,dest,write_png):
    ctx,tab,failures=open_ref(browser,wh)
    try:
        for step in SCENES[scene]:
            go(tab,step)
        tab.evaluate("window.scrollTo(0,0); document.fonts.ready")
        tab.evaluate("()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>resolve(true))))")
        info=tab.evaluate(MEASURE,SELECTORS)
        if failures or info["page"][0]>wh[0]:
            raise RuntimeError((scene,wh,failures,info["page"]))
        name=f"{wh[0]}x{wh[1]}/{scene}"
        if write_png:
            out=dest/(name+".png")
            out.parent.mkdir(parents=True,exist_ok=True)
            tab.screenshot(path=str(out),full_page=False,animations="disabled")
        return name,info
    finally:
        ctx.close()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",type=Path,required=True)
    parser.add_argument("--chrome",default=os.getenv("CHROMIUM_PATH"))
    parser.add_argument("--size",action="append",help="Например, 1366x768. Допускается несколько.")
    parser.add_argument("--scene",action="append",choices=SCENES)
    parser.add_argument("--metrics-only",action="store_true")
    parser.add_argument("--matrix",action="store_true",help="Все сцены на основном размере и обзор на дополнительных.")
    opts=parser.parse_args()
    if hashlib.sha256(HTML.read_bytes()).hexdigest()!=HASH:
        raise SystemExit("Хеш HTML не совпадает. Остановлено до запуска.")
    opts.out.mkdir(exist_ok=True,parents=True)
    sizes=[tuple(map(int,n.split("x"))) for n in opts.size] if opts.size else SIZES[:1]
    cases=[(sz,k) for sz in sizes for k in (opts.scene or list(SCENES))]
    if opts.matrix:
        cases=[(SIZES[0],k) for k in SCENES]+[(sz,"home") for sz in SIZES[1:]]
    with sync_playwright() as pw:
        browser=pw.chromium.launch(**({"executable_path":str(Path(opts.chrome).resolve())} if opts.chrome else {}))
        try:
            stats={"viewport":"CSS px, DPR=1","clock":CLOCK.isoformat(),"reference_sha256":HASH,
                   "chromium":browser.version,"measurements":{}}
            for sz,k in cases:
                name,entry=capture(browser,sz,k,opts.out,not opts.metrics_only)
                stats["measurements"][name]=entry
                print(name,flush=True)
            (opts.out/"measurements.json").write_text(json.dumps(stats,ensure_ascii=False,indent=1)+"\n",encoding="utf-8")
        finally:
            browser.close()


if __name__=="__main__":
    main()

