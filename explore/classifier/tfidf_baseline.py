"""Базовая линия классификатора уровней: TF-IDF + логистическая регрессия (ступень 1 лестницы, план 3.2).

Зачем: (1) первая ступень сравнения; (2) по её неуверенности отбираются сложные статьи для судьи —
если на валидации она попадает в ±1 уровень в 75%+ случаев и лучше константы (порог автора 12.12).

Настройки базовой линии (простые и стандартные; не подбирались, кроме C):
- TF-IDF по словам, 1–2-граммы, sublinear_tf, min_df=2, max_features=200 000;
- логистическая регрессия, class_weight="balanced" (уровни 5–6 редки, а ошибки на них дороже всего);
- C выбирается по средней ошибке (MAE) на валидации из [0.3, 1, 3, 10]. Тест не используется.

Метрики: точность, доля в пределах ±1, MAE, macro-F1, доля занижений и занижений на 2+ уровня;
то же для константы «всегда самый частый уровень обучения». Разрез по эпохам.

Запуск: uv run --with scikit-learn python -X utf8 explore/classifier/tfidf_baseline.py
Итог: explore/out/tfidf_val.json; модель — data/classifier/tfidf.pkl
"""
import json
import pickle
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import confusion_matrix, f1_score

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data" / "classifier" / "dataset.jsonl"
OUT = ROOT / "explore" / "out" / "tfidf_val.json"
MODEL = ROOT / "data" / "classifier" / "tfidf.pkl"
LEVELS = [1, 2, 3, 4, 5, 6]


def metrics(y, p):
    y, p = np.array(y), np.array(p)
    d = p - y
    return {"n": int(len(y)), "acc": round(float((d == 0).mean()), 3),
            "within1": round(float((abs(d) <= 1).mean()), 3), "mae": round(float(abs(d).mean()), 3),
            "macro_f1": round(float(f1_score(y, p, labels=LEVELS, average="macro", zero_division=0)), 3),
            "under": round(float((d < 0).mean()), 3), "under2": round(float((d <= -2).mean()), 3),
            "over": round(float((d > 0).mean()), 3)}


def main():
    rows = [json.loads(l) for l in open(DATA, encoding="utf-8")]
    tr = [r for r in rows if r["split"] == "train"]
    va = [r for r in rows if r["split"] == "val"]
    vec = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, min_df=2, max_features=200_000)
    Xtr = vec.fit_transform([r["text"] for r in tr])
    Xva = vec.transform([r["text"] for r in va])
    ytr = [r["label"] for r in tr]
    yva = [r["label"] for r in va]
    best = None
    sweep = {}
    for C in [0.3, 1, 3, 10]:
        clf = LogisticRegression(C=C, max_iter=3000, class_weight="balanced")
        clf.fit(Xtr, ytr)
        m = metrics(yva, clf.predict(Xva))
        sweep[C] = m
        print("C", C, m, flush=True)
        if best is None or m["mae"] < best[1]["mae"]:
            best = (C, m, clf)
    C, m, clf = best
    pred = clf.predict(Xva)
    const = Counter(ytr).most_common(1)[0][0]
    by_epoch = defaultdict(lambda: ([], []))
    for r, p in zip(va, pred):
        by_epoch[r["epoch"]][0].append(r["label"])
        by_epoch[r["epoch"]][1].append(p)
    res = {"best_C": C, "val": m, "constant": {"level": const, **metrics(yva, [const] * len(yva))},
           "sweep": sweep, "by_epoch": {e: metrics(*v) for e, v in by_epoch.items()},
           "confusion_rows_true_cols_pred": confusion_matrix(yva, pred, labels=LEVELS).tolist(),
           "passes_threshold": bool(m["within1"] >= 0.75 and m["mae"] < metrics(yva, [const] * len(yva))["mae"])}
    OUT.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    with open(MODEL, "wb") as f:
        pickle.dump({"vec": vec, "clf": clf}, f)
    print(json.dumps({k: res[k] for k in ("best_C", "val", "constant", "by_epoch", "passes_threshold")},
                     ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
