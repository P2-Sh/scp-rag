"""Сколько статей во всей английской вики размечено уровнем допуска (план 3.3, «где можно застрять»).

Зачем: доля статей с блоками допуска была проверена только на series-1 и series-8.0. Скрипт считает
её по всем объектам (items, ~575 МБ) тем же разбором, что утверждён для нарезки (способ B).

Для каждой статьи определяется:
- уровень всей статьи из ACS или из заголовка «Level N/XXXX»;
- есть ли свёрнутые блоки / вкладки с уровнем в подписи;
- есть ли свёрнутые блоки / вкладки вообще.

Файлы скачиваются в data/raw/items/ через socks5://127.0.0.1:10810; уже скачанные (и копии из
data/probe/) не качаются заново, так что прогон можно перезапустить с места обрыва.

Запуск (из корня проекта):
    uv run --with beautifulsoup4 --with httpx[socks] python -X utf8 explore/clearance_coverage.py
Итог: explore/out/clearance_coverage.json и таблица в логе.
"""
import json
import shutil
import sys
import time
from collections import Counter
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "explore" / "chunking"))
from html_events import events  # noqa: E402

BASE = "https://scp-data.tedivm.com/data/scp/items/"
RAW = ROOT / "data" / "raw" / "items"
PROBE = ROOT / "data" / "probe"
OUT = ROOT / "explore" / "out" / "clearance_coverage.json"
PROXY = "socks5://127.0.0.1:10810"


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def fetch(name: str) -> Path:
    dst = RAW / name
    if dst.exists():
        return dst
    if (PROBE / name).exists():
        shutil.copy(PROBE / name, dst)
        return dst
    tmp = dst.with_suffix(".part")
    for attempt in range(1, 6):
        try:
            with httpx.Client(proxy=PROXY, timeout=120) as c, c.stream("GET", BASE + name) as r:
                r.raise_for_status()
                with open(tmp, "wb") as f:
                    for b in r.iter_bytes(1 << 20):
                        f.write(b)
            tmp.replace(dst)
            log("скачан", name, f"{dst.stat().st_size / 2**20:.0f} МБ")
            return dst
        except Exception as e:  # обрыв сети: ждать и повторить
            log("ошибка", name, "попытка", attempt, repr(e)[:200])
            time.sleep(30 * attempt)
    raise RuntimeError(f"не скачан {name}")


def analyse(html: str) -> dict:
    ev = events(html or "")
    meta_level = any(e[0] == "meta" and e[1] == "level" for e in ev)
    acs = any(e[0] == "meta" and e[1] == "acs" for e in ev)
    gates = [e for e in ev if e[0] == "enter"]
    return {
        "acs": acs,
        "article_level": meta_level,
        "gate_any": bool(gates),
        "gate_level": any(e[2] is not None for e in gates),
    }


def main():
    RAW.mkdir(parents=True, exist_ok=True)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    index = json.loads(fetch("index.json").read_text(encoding="utf-8"))
    files = sorted({v["content_file"] for v in index.values()})
    log("файлов:", len(files), "статей в индексе:", len(index))
    result = {}
    for name in files:
        data = json.loads(fetch(name).read_text(encoding="utf-8"))
        cnt = Counter()
        for rec in data.values():
            cnt["n"] += 1
            try:
                a = analyse(rec.get("raw_content"))
            except Exception as e:
                cnt["parse_error"] += 1
                log("ошибка разбора", rec.get("link"), repr(e)[:150])
                continue
            for k, v in a.items():
                cnt[k] += v
            cnt["any_level"] += a["article_level"] or a["gate_level"]
        result[name] = dict(cnt)
        log(name, dict(cnt))
        OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    tot = Counter()
    for c in result.values():
        tot.update(c)
    result["TOTAL"] = dict(tot)
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    log("ИТОГ", dict(tot))


if __name__ == "__main__":
    main()
