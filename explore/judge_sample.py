"""Выборка 60 сложных статей без разметки уровня — для эталонной разметки судьёй (план 3.2).

Зачем: классификатор проверяется на старых статьях без меток; эталон ставит ассистент (решено 12.12).
Автор попросила брать сложные статьи, а не случайные.

Что считается сложным (балл = сумма признаков, каждый 0..1):
- длинная статья (до 6000 слов, чтобы чтение судьи оставалось посильным);
- много свёрнутых блоков и вкладок без уровня в подписи (скрытое есть, а уровень не назван);
- упоминания высшего руководства и секретности: O5, Overseer, Ethics Committee, need-to-know,
  classified, [DATA EXPUNGED], [REDACTED];
- высокий класс угрозы: Keter, Apollyon, Archon, Thaumiel.
Слои: по 10 статей из series-1…5 и 10 из остальных файлов. В каждом слое — случайно из верхней
трети по баллу (seed 12), чтобы не брать одни и те же крайности.

Тексты пишутся в data/judge/articles/<link>.txt: заголовок, затем абзацы; свёрнутые блоки и
вкладки размечены строками «[[блок: подпись]]» … «[[конец блока]]».

Запуск: uv run --with beautifulsoup4 python -X utf8 explore/judge_sample.py
"""
import glob
import json
import random
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "explore" / "chunking"))
from html_events import events  # noqa: E402

RAW = ROOT / "data" / "raw" / "items"
OUT = ROOT / "data" / "judge" / "articles"
SECRET = re.compile(r"\bO5\b|overseer|ethics committee|need[- ]to[- ]know|classified|data expunged|redacted", re.I)
THREAT = re.compile(r"\b(keter|apollyon|archon|thaumiel)\b", re.I)
LAYERS = ["series-1", "series-2", "series-3", "series-4", "series-5"]


def render(title, ev):
    lines = [title, ""]
    for e in ev:
        if e[0] == "para":
            lines.append(e[1])
        elif e[0] == "section":
            lines.append(f"## {e[1]}")
        elif e[0] == "enter":
            lines.append(f"[[блок: {e[1]}]]")
        elif e[0] == "exit":
            lines.append("[[конец блока]]")
    return "\n".join(lines)


def main():
    pool = {k: [] for k in LAYERS + ["other"]}
    for f in sorted(glob.glob(str(RAW / "content_*.json"))):
        name = Path(f).stem.replace("content_", "")
        layer = name if name in LAYERS else "other"
        for r in json.load(open(f, encoding="utf-8")).values():
            ev = events(r.get("raw_content") or "")
            if any(e[0] == "meta" and e[1] == "level" for e in ev):
                continue
            gates = [e for e in ev if e[0] == "enter"]
            if any(e[2] is not None for e in gates):
                continue
            text = render(r.get("title") or r["link"], ev)
            words = len(text.split())
            if words < 300 or words > 6000:
                continue
            score = (min(words / 4000, 1) + min(len(gates) / 6, 1)
                     + min(len(SECRET.findall(text)) / 15, 1) + (1 if THREAT.search(text[:3000]) else 0))
            pool[layer].append((score, r["link"], text, words))
    rnd = random.Random(12)
    OUT.mkdir(parents=True, exist_ok=True)
    chosen = []
    for layer, items in pool.items():
        items.sort(key=lambda x: -x[0])
        top = items[: max(10, len(items) // 3)]
        for score, link, text, words in rnd.sample(top, min(10, len(top))):
            (OUT / f"{link}.txt").write_text(text, encoding="utf-8")
            chosen.append({"link": link, "layer": layer, "score": round(score, 2), "words": words})
        print(layer, "кандидатов:", len(items))
    (OUT.parent / "sample.json").write_text(json.dumps(chosen, ensure_ascii=False, indent=1), encoding="utf-8")
    print("выбрано", len(chosen), "слов всего", sum(c["words"] for c in chosen))


if __name__ == "__main__":
    main()
