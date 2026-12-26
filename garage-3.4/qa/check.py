"""Сверка синтетических примеров Garage 3.4 и фактического результата тестов."""
import argparse
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
LISTS = ("added", "repeated", "not_seen")


def read(path):
    if path.stat().st_size > 1000000:
        raise ValueError("Слишком большой файл")
    rows = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(rows, list) or not all(isinstance(r,dict) and isinstance(r.get("id"),str) for r in rows):
        raise ValueError("Ожидается список объектов со строковым id")
    indexed = {r["id"]:r for r in rows}
    if len(indexed) != len(rows) or set(indexed) != {f"C{i:02}" for i in range(1,23)}:
        raise ValueError("Ожидались все C01–C22 по одному разу")
    return indexed


def normalize(row):
    if set(row) != {"id","comparable", *LISTS} or type(row["comparable"]) is not bool:
        raise ValueError(f"{row['id']} • проверьте поля и тип comparable")
    seen=set()
    out=[row["comparable"]]
    for key in LISTS:
        value=row[key]
        if not isinstance(value,list) or not all(type(v) is str and v for v in value):
            raise ValueError(f"{row['id']} • нужен список кодов в {key}")
        if len(set(value)) != len(value) or seen.intersection(value):
            raise ValueError(f"{row['id']} • дублирующийся код")
        seen.update(value)
        out.append(sorted(value))
    if seen and not row['comparable']:
        raise ValueError(f"{row['id']} • некорректный вывод при несопоставимых данных")
    return out


def validate(pairs,expected):
    for k,item in pairs.items():
        a,b = item['before'],item['after']
        for d in (a,b):
            if (d['outcome']=='ok' and not isinstance(d['codes'],list)) or (d['outcome']!='ok' and d['codes'] is not None):
                raise ValueError(k+" • противоречивый ответ")
        fields=('vehicle_id','source','address','phase','condition','group')
        ok=all(a[f] and a[f]==b[f] for f in fields) and a['outcome']==b['outcome']=='ok'
        if a['software'] and b['software'] and a['software']!=b['software']:
            ok=False
        left,right=(set(d['codes'] or []) for d in (a,b))
        want=[True,sorted(right-left),sorted(left&right),sorted(left-right)] if ok else [False,[],[],[]]
        if normalize(expected[k])!=want:
            raise ValueError(k+" • конфликт входа и ожидаемого результата")


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results",type=Path,help="JSON с результатами сравнения, полученными из Garage")
    args=parser.parse_args()
    pairs=read(HERE/'pairs.json')
    expected=read(HERE/'expected.json')
    validate(pairs,expected)
    if not args.results:
        print(f"Проверена согласованность {len(pairs)} примеров. Приложение Garage не запускалось.")
        return 0
    if args.results.resolve() in {(HERE/'pairs.json').resolve(),(HERE/'expected.json').resolve()}:
        raise ValueError("Укажите фактические результаты из Garage")
    actual=read(args.results)
    errors=[]
    for k in sorted(expected):
        if normalize(actual[k])!=normalize(expected[k]):
            errors.append(k)
            print(k,pairs[k]["title"],"• ожидалось",expected[k],"• получено",actual[k])
    print(f"Совпали {len(pairs)-len(errors)} из {len(pairs)} результатов в файле. Источник результатов проверяется отдельно.")
    return int(bool(errors))


if __name__=="__main__":
    try:
        raise SystemExit(main())
    except (OSError,ValueError,KeyError,TypeError,RecursionError) as exc:
        raise SystemExit(f"Проверка не пройдена. {exc}")
