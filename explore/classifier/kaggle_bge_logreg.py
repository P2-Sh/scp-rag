"""Ступень 2 лестницы классификатора (план 3.2): векторы bge-m3 + логистическая регрессия. Kaggle, GPU.

Зачем: сравнить с базовой линией TF-IDF (explore/out/tfidf_val.json) на той же валидации.
Те же условия, что у TF-IDF: обучение на train, C из [0.3, 1, 3, 10] по MAE на валидации,
class_weight="balanced"; тест не оценивается. Векторы — плотные bge-m3 (BAAI/bge-m3), нормированные,
вход обрезается до 8192 токенов (предел модели; ~16% версий длиннее 6000 слов теряют хвост).

Запускается как Kaggle-ноутбук (скрипт), вход — приватный датасет с data/classifier/dataset.jsonl.
Публикация и запуск: explore/classifier/kaggle_push.py. Итог в /kaggle/working:
bge_val.json (метрики), emb_bge.npy + emb_ids.json (векторы, для следующих опытов).
"""
import glob
import json
import time
from collections import Counter, defaultdict

import numpy as np
import torch
from sentence_transformers import SentenceTransformer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import confusion_matrix, f1_score

LEVELS = [1, 2, 3, 4, 5, 6]
src = glob.glob("/kaggle/input/**/dataset.jsonl", recursive=True)[0]
rows = [json.loads(l) for l in open(src, encoding="utf-8")]
print("строк", len(rows), "GPU", torch.cuda.get_device_name(0), flush=True)


def metrics(y, p):
    y, p = np.array(y), np.array(p)
    d = p - y
    return {"n": int(len(y)), "acc": round(float((d == 0).mean()), 3),
            "within1": round(float((abs(d) <= 1).mean()), 3), "mae": round(float(abs(d).mean()), 3),
            "macro_f1": round(float(f1_score(y, p, labels=LEVELS, average="macro", zero_division=0)), 3),
            "under": round(float((d < 0).mean()), 3), "under2": round(float((d <= -2).mean()), 3),
            "over": round(float((d > 0).mean()), 3)}


model = SentenceTransformer("BAAI/bge-m3", device="cuda", model_kwargs={"torch_dtype": torch.float16})
model.max_seq_length = 8192
texts = [r["text"] for r in rows]
t0 = time.time()
short = [i for i, t in enumerate(texts) if len(t.split()) < 1500]
long_ = [i for i, t in enumerate(texts) if len(t.split()) >= 1500]
emb = np.zeros((len(rows), 1024), dtype=np.float32)
emb[short] = model.encode([texts[i] for i in short], batch_size=8, normalize_embeddings=True, show_progress_bar=False)
print("короткие готовы", round(time.time() - t0), "с", flush=True)
emb[long_] = model.encode([texts[i] for i in long_], batch_size=1, normalize_embeddings=True, show_progress_bar=False)
print("векторы готовы", round(time.time() - t0), "с", flush=True)
np.save("/kaggle/working/emb_bge.npy", emb)
json.dump([r["id"] for r in rows], open("/kaggle/working/emb_ids.json", "w"))

tr = [i for i, r in enumerate(rows) if r["split"] == "train"]
va = [i for i, r in enumerate(rows) if r["split"] == "val"]
ytr = [rows[i]["label"] for i in tr]
yva = [rows[i]["label"] for i in va]
best, sweep = None, {}
for C in [0.3, 1, 3, 10]:
    clf = LogisticRegression(C=C, max_iter=5000, class_weight="balanced").fit(emb[tr], ytr)
    m = metrics(yva, clf.predict(emb[va]))
    sweep[C] = m
    print("C", C, m, flush=True)
    if best is None or m["mae"] < best[1]["mae"]:
        best = (C, m, clf)
C, m, clf = best
pred = clf.predict(emb[va])
const = Counter(ytr).most_common(1)[0][0]
by_epoch = defaultdict(lambda: ([], []))
for i, p in zip(va, pred):
    by_epoch[rows[i]["epoch"]][0].append(rows[i]["label"])
    by_epoch[rows[i]["epoch"]][1].append(p)
res = {"best_C": C, "val": m, "constant": {"level": const, **metrics(yva, [const] * len(yva))}, "sweep": sweep,
       "by_epoch": {e: metrics(*v) for e, v in by_epoch.items()},
       "confusion_rows_true_cols_pred": confusion_matrix(yva, pred, labels=LEVELS).tolist(),
       "seconds": round(time.time() - t0)}
json.dump(res, open("/kaggle/working/bge_val.json", "w"), ensure_ascii=False, indent=1)
print(json.dumps(res, ensure_ascii=False, indent=1))
