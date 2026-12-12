"""Выборка 60 статей без меток для эталонной разметки судьёй (план 3.2): 40 сложных + 20 случайных.

Решено автором 12.12:
- сложные = те, где базовая линия TF-IDF меньше всего уверена (разница вероятностей двух лучших
  уровней мала); признаки «секретности» (O5, Keter…) сложность не определяют;
- жёсткие квоты: эпоха (s1-2 / s3-5 / s6+ и прочие: 13 / 13 / 14) и граница неуверенности (каждая
  соседняя пара 1↔2 … 5↔6 — не меньше 5, если в пуле есть);
- мягкие: ни одно значение формата, скрытых блоков без подписи и класса содержания не занимает
  больше 60% сложных; раздел — не меньше 4 статей из особых (шуточные, explained, decommissioned,
  international): ограничение 60% для раздела невыполнимо, обычных статей подавляющее большинство;
- 20 случайных — простая случайная выборка из пула (оценка обычной точности).
Длина статьи 300–6000 слов — чтобы чтение судьи оставалось посильным (допущение ассистента).

Тексты судье: data/judge/articles/<link>.txt, блоки размечены «[[блок: подпись]]» … «[[конец блока]]».
Подписи с уровнем вырезаны (у этих статей их нет по построению). Предсказания модели судье не
показываются: они лежат в data/judge/sample.json.

Запуск: uv run --with scikit-learn --with beautifulsoup4 python -X utf8 explore/classifier/judge_sample.py
"""
import glob
import json
import pickle
import random
import sys
from collections import Counter
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "explore" / "chunking"))
sys.path.insert(0, str(ROOT / "explore" / "classifier"))
from html_events import events  # noqa: E402
from build_dataset import strip_levels  # noqa: E402

POOL = ROOT / "data" / "classifier" / "unlabeled.jsonl"
MODEL = ROOT / "data" / "classifier" / "tfidf.pkl"
RAW = ROOT / "data" / "raw" / "items"
OUT = ROOT / "data" / "judge"
EPOCH_Q = {"s1-2": 13, "s3-5": 13, "s6+|other": 14}
BOUNDARIES = ["1-2", "2-3", "3-4", "4-5", "5-6"]
SOFT_CAP = int(0.6 * 40)


def ep(u):
    return "s6+|other" if u["epoch"] in ("s6+", "other") else u["epoch"]


def section(u):
    return u["file"] if u["file"] in ("joke", "explained", "decommissioned", "international") else "normal"


def soft_keys(u):
    return [("format", u["classic_format"]), ("gates", u["unlabeled_gates"] > 0), ("cls", u["cls"])]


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
    return strip_levels("\n".join(lines))


def main():
    pool = [json.loads(l) for l in open(POOL, encoding="utf-8")]
    pool = [u for u in pool if 300 <= u["n_words"] <= 6000]
    m = pickle.load(open(MODEL, "rb"))
    P = m["clf"].predict_proba(m["vec"].transform([u["text"] for u in pool]))
    classes = list(m["clf"].classes_)
    for u, p in zip(pool, P):
        top = np.argsort(p)[::-1][:2]
        a, b = sorted(int(classes[i]) for i in top)
        u["margin"] = float(p[top[0]] - p[top[1]])
        u["boundary"] = f"{a}-{b}" if b - a == 1 else "wide"
        u["pred"] = int(classes[top[0]])
        u["proba"] = {int(c): round(float(x), 3) for c, x in zip(classes, p)}
    pool.sort(key=lambda u: u["margin"])
    chosen, epoch_n, soft = [], Counter(), Counter()

    def ok(u):
        return (epoch_n[ep(u)] < EPOCH_Q[ep(u)] and all(soft[k] < SOFT_CAP for k in soft_keys(u))
                and u not in chosen)

    def take(u):
        chosen.append(u)
        epoch_n[ep(u)] += 1
        soft.update(soft_keys(u))

    for bnd in BOUNDARIES:   # сначала минимумы по границам — самые неуверенные
        for u in [x for x in pool if x["boundary"] == bnd]:
            if sum(1 for c in chosen if c["boundary"] == bnd) >= 5:
                break
            if ok(u):
                take(u)
    for u in [x for x in pool if section(x) != "normal"]:   # особые разделы — не меньше 4
        if sum(1 for c in chosen if section(c) != "normal") >= 4:
            break
        if ok(u):
            take(u)
    for u in pool:           # остальное — по неуверенности
        if len(chosen) >= 40:
            break
        if ok(u):
            take(u)
    rnd = random.Random(12)
    rest = [u for u in pool if u not in chosen]
    randoms = rnd.sample(rest, 20)
    links = {u["link"]: ("hard", u) for u in chosen} | {u["link"]: ("random", u) for u in randoms}
    (OUT / "articles").mkdir(parents=True, exist_ok=True)
    found = set()
    for f in sorted(glob.glob(str(RAW / "content_*.json"))):
        for rec in json.load(open(f, encoding="utf-8")).values():
            if rec["link"] in links:
                text = render(rec.get("title") or rec["link"], events(rec.get("raw_content") or ""))
                (OUT / "articles" / f'{rec["link"]}.txt').write_text(text, encoding="utf-8")
                found.add(rec["link"])
    sample = [{"link": k, "kind": kind, "epoch": u["epoch"], "file": u["file"], "boundary": u["boundary"],
               "margin": round(u["margin"], 3), "tfidf_pred": u["pred"], "tfidf_proba": u["proba"],
               "classic_format": u["classic_format"], "unlabeled_gates": u["unlabeled_gates"], "cls": u["cls"],
               "n_words": u["n_words"]} for k, (kind, u) in links.items()]
    (OUT / "sample.json").write_text(json.dumps(sample, ensure_ascii=False, indent=1), encoding="utf-8")
    hard = [s for s in sample if s["kind"] == "hard"]
    print("сложных", len(hard), "случайных", len(sample) - len(hard), "текстов", len(found))
    print("эпохи", Counter(ep(u) for u in chosen))
    print("границы", Counter(s["boundary"] for s in hard))
    print("формат классический", Counter(s["classic_format"] for s in hard), "скрытые блоки",
          Counter(s["unlabeled_gates"] > 0 for s in hard))
    print("класс", Counter(s["cls"] for s in hard), "раздел", Counter(section(u) for u in chosen))
    print("слов всего", sum(s["n_words"] for s in sample))


if __name__ == "__main__":
    main()
