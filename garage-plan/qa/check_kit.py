"""Проверка комплекта без установки библиотек, открытия портов и изменения файлов."""
from pathlib import Path
import hashlib
import json
import re
import sys
import xml.etree.ElementTree as ET

ROOT=Path(__file__).resolve().parents[1]


def verify(ok, reason):
    if not ok:
        raise ValueError(reason)


def check():
    files=(ROOT/"SHA256SUMS").read_text(encoding="utf-8").splitlines()
    verify(len(files)>25,"Отсутствует полный список контрольных сумм")
    for line in files:
        checksum,name=line.split("  ",1)
        p=ROOT/name
        verify(p.resolve().is_relative_to(ROOT) and p.is_file(),f"Нет файла {name}")
        verify(hashlib.sha256(p.read_bytes()).hexdigest()==checksum,f"Изменён файл {name}")
    src=(ROOT/"reference/Garage-Prototype.html").read_text(encoding="utf-8")
    mat=(ROOT/"COVERAGE.md").read_text(encoding="utf-8")
    cases=[
        ("Действия","function action(","document.addEventListener('click'"),
        ("Поля с немедленным действием","document.addEventListener('change'","function invalid("),
        ("Подтверждение форм","function invalid(","window.addEventListener('beforeprint'"),
    ]
    for section,begin,end in cases:
        segment=src.split(begin,1)[1].split(end,1)[0]
        names=re.findall(r"case '([^']+)':",segment)
        md=mat.split("## "+section+"\n",1)[1].split("\n## ",1)[0]
        items=[x for line in md.splitlines() if re.match(r"^\| \d\d \|",line) for x in line.split("|")[2].split()]
        verify(sorted(names)==sorted(items),f"Проверить строки {section}, отличия {sorted(set(names)^set(items))}")
        print(section,len(items))
    def data(fname):
        return json.loads((ROOT/fname).read_text(encoding="utf-8"))
    metrics=data("reference/measurements.json")
    verify(metrics["reference_sha256"]==hashlib.sha256((ROOT/"reference/Garage-Prototype.html").read_bytes()).hexdigest(),"Неверный эталон размеров")
    checks=metrics["measurements"]
    verify(len(checks)==58 and sum(k.startswith("1366x768/") for k in checks)==48,"Проверить измерения")
    verify(len(data("assets/icons.json"))==61,"Проверить набор иконок")
    verify(set(data("assets/tokens.json")["themes"])=={"dark","day","night"},"Проверить темы")
    for p in (ROOT/"assets/art").glob("*.svg"):
        ET.parse(p)
    print("OK",len(files),"files,",len(checks),"measurements")


if __name__=="__main__":
    try:
        check()
    except (ValueError,OSError,ET.ParseError,IndexError) as error:
        print("Ошибка проверки:",error,file=sys.stderr)
        sys.exit(1)

