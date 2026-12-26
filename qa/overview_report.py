"""Локальная галерея сравнения. Использует PNG и результаты неизменённого compare.py."""

import importlib.util
import json
from pathlib import Path
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
PLAN = ROOT / "garage-plan"
OUT = ROOT / "tmp" / "garage-ui"


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def main():
    spec = importlib.util.spec_from_file_location(
        "kit_compare", PLAN / "qa" / "compare.py"
    )
    compare = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(compare)
    kit = read(PLAN / "reference" / "measurements.json")["measurements"]
    qt = read(OUT / "qt" / "measurements.json")["measurements"]
    tokens = read(PLAN / "assets" / "tokens.json")["themes"]
    measurements = {}
    for folder in ("diff", "extra-diff"):
        for name, result in read(OUT / folder / "summary.json").items():
            if name in measurements:
                continue
            assert not result["issues"] and result["geometry"] == "ok", (name, result)
            size, scene = name.split("/")
            reference = "ref" if folder == "diff" else "extra-ref"
            assert (OUT / reference / (name + ".png")).is_file()
            measurements[name] = dict(result, folder=folder, reference=reference)
            if name in kit:
                measurements[name]["kit"] = compare.compare_layout(kit[name], qt[name])
            if size == "1366x768":
                palette = tokens[scene if scene in ("day", "night") else "dark"]
                points = {
                    "rail": (5, 44),
                    "bg": (240, 114),
                    "card": (300, 535 if scene == "unplugged" else 503),
                }
                with Image.open(OUT / "qt" / (name + ".png")) as image:
                    for tone, pos in points.items():
                        assert (
                            bytes(image.getpixel(pos)[:3]).hex() == palette[tone][1:]
                        ), (name, tone, pos)
                measurements[name]["colors"] = points
    assert set(measurements) == set(qt)
    data = json.dumps(measurements, ensure_ascii=False, indent=2)
    (OUT / "overview.json").write_text(data, encoding="utf-8")
    (OUT / "index.html").write_text(gallery(data), encoding="utf-8")
    print(len(measurements), "пар, 15 цветовых проб")
    for key, item in measurements.items():
        if item.get("kit"):
            print(key, *item["kit"])


PAGE = """<!doctype html>
<html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src 'self' file:">
<title>Garage Lab · /*TITLE*/</title>
<style>
*{box-sizing:border-box} body{margin:0 auto;max-width:2100px;background:#101317;color:#f4f6f9;font:15px/1.5 'Segoe UI',sans-serif;padding:24px 3vw}
h1{font-size:26px;margin:0} header,nav,footer{display:flex;flex-wrap:wrap;gap:12px;align-items:center}
header{justify-content:space-between}nav{margin:20px 0 12px}button,select{font:inherit;padding:8px 14px;border:1px solid #41464e;background:#1a1f26;color:inherit;border-radius:10px;cursor:pointer}
button[aria-pressed=true]{color:#211906;background:#ffbd51;border-color:#ffbd51;font-weight:600}
a{color:#91baff}strong{color:#ffbd51}p,span{color:#a7b1c0}#pane{position:relative;line-height:0;max-width:100%;margin:auto;border:1px solid #41464e;overflow:hidden}
img{width:100%;height:auto}#front{position:absolute;inset:0;clip-path:inset(0 0 0 50%)}
#split{position:absolute;top:0;bottom:0;left:50%;border-left:2px solid #ffbd51;pointer-events:none}
input{width:100%;accent-color:#ffbd51;cursor:ew-resize}
footer{padding:10px 0}#hint{max-width:95ch}button:focus-visible,select:focus-visible{outline:2px solid #91baff;outline-offset:3px}
</style>
<header><h1>Garage Lab <strong> / </strong> /*TITLE*/</h1><span>Этап /*STAGE*/ · Windows · Учебные данные</span></header>
<nav><select id="scene" aria-label="Сценарий"></select><select id="size" aria-label="Размер окна"></select>
<button data-mode="slide">Шторка</button><button data-mode="pair">Рядом</button><button data-mode="qt">Приложение</button><button data-mode="ref">Эталон</button><button data-mode="diff">Разница</button></nav>
<p id="info"></p>
<div id="pane"><img id="image" alt="Сравнительный снимок"><img id="front" alt="Приложение"><div id="split"></div></div>
<input type="range" min="0" max="100" value="50" aria-label="Граница эталона и приложения">
<p id="hint"></p>
<footer><a id="raw">Снимок Qt</a><a id="original">Эталон</a><a id="diff">Разница</a>/*LINKS*/<a href="overview.json">Все измерения</a></footer>
<script>
const data=/*DATA*/;
const $=s=>document.querySelector(s),scene=$('#scene'),size=$('#size'),slider=$('input');
let mode='qt';
for(const [v,t] of Object.entries(/*SCENES*/))scene.add(new Option(t,v));
function sizes(){
 const last=size.value;size.replaceChildren();
 for(const key of Object.keys(data)){const [wh,k]=key.split('/');if(k===scene.value)size.add(new Option(wh.replace('x',' × '),wh))}
 if(data[last+'/'+scene.value])size.value=last;render()
}
function render(){
 const key=size.value+'/'+scene.value,d=data[key],base=d.folder+'/'+key;
 const paths={slide:d.reference+'/'+key+'.png',pair:base+'.pair.png',qt:'qt/'+key+'.png',ref:d.reference+'/'+key+'.png',diff:base+'.diff.png'};
 for(const id of ['#front','#split','input'])$(id).hidden=mode!=='slide';
 $('#image').src=paths[mode];$('#front').src=paths.qt;
 $('#raw').href=paths.qt;$('#original').href=paths.ref;$('#diff').href=paths.diff;
 $('#pane').style.width=mode==='pair'?'100%':size.value.split('x')[0]+'px';
 document.querySelectorAll('button').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.mode===mode)));
 const heading={slide:'Слева эталон, справа Qt. Передвигайте ползунок под снимком.',pair:'Слева эталон, справа Qt.',diff:'Светлым показаны различия, усиленные в четыре раза.',qt:'Приложение Qt.',ref:'HTML-прототип.'};
 $('#info').textContent=heading[mode]+(d.issues.length?' Вне допуска — '+d.issues.join(', ')+'.':' Геометрия в допуске локального эталона.')+' Доля пикселей с разницей более 24 по одному из каналов — '+d.pixels_delta_over_24_percent.toLocaleString('ru')+' %.';
 $('#hint').textContent=d.hint||(scene.value==='unplugged'?'На чистом запуске журнал пуст. У прототипа уже есть вымышленная запись. Определение по VIN пока недоступно.':'В Garage Lab машина показана одноцветным контуром. В исходном прототипе сохранён цветной рисунок.'+(d.kit?.length?' При ширине 1024 пикселя локальный браузер переносит оба описания кодов. В исходных измерениях комплекта переносится только одно.':''));
}
slider.oninput=()=>{$('#front').style.clipPath='inset(0 0 0 '+slider.value+'%)';$('#split').style.left=slider.value+'%'};
document.querySelectorAll('button').forEach(b=>b.onclick=()=>{mode=b.dataset.mode;render()});
scene.onchange=sizes;size.onchange=render;sizes();
</script></html>"""


def gallery(data, *, stage="01", title="Сравнение обзора", scenes=None, links=None):
    scenes = scenes or dict(
        home="Renault Logan II",
        unplugged="Без подключения",
        kalina="Lada Kalina",
        day="Дневная",
        night="Ночная трасса",
    )
    links = links or {
        "qt/1366x768/bottom.png": "После прокрутки",
        "before/before.png": "До изменений",
        "scale-125/1093x614/home.png": "125 %",
        "scale-150/911x512/home.png": "150 %",
    }
    return (
        PAGE.replace("/*DATA*/", data)
        .replace("/*TITLE*/", title)
        .replace("/*STAGE*/", stage)
        .replace("/*SCENES*/", json.dumps(scenes, ensure_ascii=False))
        .replace(
            "/*LINKS*/",
            "".join(
                f'<a href="{href}">{caption}</a>' for href, caption in links.items()
            ),
        )
    )


if __name__ == "__main__":
    main()
