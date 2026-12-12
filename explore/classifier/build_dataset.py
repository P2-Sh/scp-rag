"""Выборка для классификатора уровней допуска (план 3.2).

Зачем: классификатор на всю статью учится на том, что видит пользователь каждого уровня.
Статья с блоками «для уровня N» входит в выборку несколькими версиями: без блоков (метка — уровень
статьи) и с блоками до уровня k включительно (метка — k). Решено автором 12.12.

Метки (шкала проекта — ACS 1–6, рабочее допущение 12.12):
- уровень статьи — из шаблона ACS или из заголовка «Level N/XXXX» (классическая шкала 0–5,
  переводится по номеру, 0 → 1); всё ниже 1 → 1;
- блоки и вкладки с уровнем в подписи открываются с этого уровня; блок без уровня наследует уровень
  родителя (вложенный блок открыт, только если открыты все внешние).
Исключаются: статьи с блоком ниже уровня статьи (7 шт., разбираются вручную — техдолг) и статьи
без уровня статьи, но с уровнями у блоков (базовый уровень неизвестен).

Надписи об уровне модели не видны: шапка ACS удаляется разбором; из текста и подписей блоков
вырезаются «Level N/XXXX», «level/clearance N» рядом со словами доступа (clearance, credential,
access, classified, restricted, required, authorized) и подписи блоков с уровнем целиком.

Разбиение по статьям (все версии статьи в одной части), с расслоением по эпохе и уровню полной
версии: обучение 70% / валидация 15% / тест 15%, seed 12. Тест не трогать до финала.

Также пишется пул статей без меток (для отбора судьёй) с признаками для квот.

Запуск: uv run --with beautifulsoup4 python -X utf8 explore/classifier/build_dataset.py
Итог: data/classifier/dataset.jsonl, data/classifier/unlabeled.jsonl, explore/out/dataset_stats.json
"""
import glob
import json
import random
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "explore" / "chunking"))
from html_events import events  # noqa: E402

RAW = ROOT / "data" / "raw" / "items"
OUT = ROOT / "data" / "classifier"
STATS = ROOT / "explore" / "out" / "dataset_stats.json"

ACCESS = r"(?:clearance|credential|access|classified|restricted|required|authori[sz])"
LEVEL_REFS = [
    re.compile(r"(?<![\d/])[0-6]\s*/\s*\d{3,4}(?![\d/])"),                    # 4/7147
    re.compile(rf"\b(?:level|clearance)\s*[0-6]\b[^.\n]{{0,40}}{ACCESS}\w*", re.I),
    re.compile(rf"{ACCESS}\w*[^.\n]{{0,40}}\b(?:level|clearance)\s*[0-6]\b", re.I),
]
CLASSES = ("safe", "euclid", "keter", "esoteric-class", "thaumiel", "apollyon", "archon", "neutralized",
           "explained", "decommissioned", "pending")


def epoch(file_stem: str) -> str:
    m = re.match(r"series-(\d+)", file_stem)
    if not m:
        return "other"
    n = int(m.group(1))
    return "s1-2" if n <= 2 else "s3-5" if n <= 5 else "s6+"


def strip_levels(text: str) -> str:
    for rx in LEVEL_REFS:
        text = rx.sub(" ", text)
    return re.sub(r"[ \t]+", " ", text)


ACS_ONE = re.compile(r"Item\s*#\s*:?.{0,40}?Level\s*([0-6])\s*(?:Containment|Object) Class"
                     r"(?:.{0,300}?Risk Class\s*:?\s*\S+)?", re.I | re.S)
ITEM_LINE = re.compile(r"^\s*Item\s*#", re.I)
LEVEL_LINE = re.compile(r"^\s*Level\s*([0-6])\s*$", re.I)
RISK_LINE = re.compile(r"^\s*Risk Class", re.I)


def mark_inner_acs(ev):
    """Вторые шапки ACS в тексте -> событие ("acs", уровень); сам текст шапки удаляется.

    Шапка бывает одним абзацем («Item#: 7039 Level4 Containment Class: …») или разбита на короткие
    абзацы («Item#: 9037» / «Level1» / «Containment Class:» / …).
    """
    out, i = [], 0
    while i < len(ev):
        e = ev[i]
        if e[0] == "para" and ITEM_LINE.match(e[1]) and len(e[1]) < 40:
            look = [x for x in ev[i + 1:i + 5]]
            lv = next((LEVEL_LINE.match(x[1]) for x in look if x[0] == "para" and LEVEL_LINE.match(x[1])), None)
            if lv:
                j = i + 1
                while j < len(ev) and j < i + 18 and ev[j][0] == "para" and len(ev[j][1]) < 60:
                    if RISK_LINE.match(ev[j][1]):
                        j += 2
                        break
                    j += 1
                out.append(("acs", int(lv.group(1))))
                i = j
                continue
        if e[0] == "para":
            m = ACS_ONE.search(e[1])
            if m:
                before, after = e[1][:m.start()].strip(), e[1][m.end():].strip()
                if before:
                    out.append(("para", before))
                out.append(("acs", int(m.group(1))))
                if after:
                    out.append(("para", after))
                i += 1
                continue
        out.append(e)
        i += 1
    return out


def parse(ev):
    """Дерево блоков: список узлов {kind, text|label, level, children}.

    Вторая шапка ACS внутри текста (напр. «обновлённый файл» за вводом кредов, scp-7039) — это уровень
    блока, в котором она стоит: задаёт уровень блоку без подписи. Если она стоит вне распознанных
    блоков (самодельный переключатель вёрсткой), всё после неё до конца статьи считается блоком её
    уровня — допущение 12.12.
    """
    root = {"children": [], "level": None}
    stack = [root]
    for e in mark_inner_acs(ev):
        if e[0] == "acs":
            node = stack[-1]
            if node is not root and node["level"] is None:
                node["level"] = e[1]
            elif node is root:
                if "lead_acs" not in root:   # первая шапка в тексте и сколько слов до неё
                    root["lead_acs"] = (e[1], sum(len(c.get("text", "").split()) for c in root["children"]))
                gate = {"kind": "gate", "label": "", "level": e[1], "children": []}
                root["children"].append(gate)
                stack.append(gate)
        elif e[0] in ("para", "section"):
            stack[-1]["children"].append({"kind": "para", "text": e[1]})
        elif e[0] == "enter":
            node = {"kind": "gate", "label": e[1], "level": e[2], "children": []}
            stack[-1]["children"].append(node)
            stack.append(node)
        elif e[0] == "exit" and len(stack) > 1:
            stack.pop()
    return root


def render(node, k, base, out):
    for ch in node["children"]:
        if ch["kind"] == "para":
            out.append(ch["text"])
        else:
            lvl = ch["level"] if ch["level"] is not None else base
            if lvl <= k:
                if ch["level"] is None and ch["label"]:
                    out.append(ch["label"])   # подпись без уровня — часть текста
                render(ch, k, lvl, out)
    return out


def gate_levels(node, acc):
    for ch in node["children"]:
        if ch["kind"] == "gate":
            if ch["level"] is not None:
                acc.append(ch["level"])
            gate_levels(ch, acc)
    return acc


def to_acs(level: int, from_acs: bool) -> int:
    return max(1, level)   # классическая 0 → 1; номера 1–6 совпадают по смыслу (clearance_levels.md)


def features(rec, ev, tree, file_stem):
    tags = set(rec.get("tags") or [])
    cls = next((c for c in CLASSES if c in tags), "other")
    sections = " ".join(e[1].lower() for e in ev if e[0] == "section")
    classic = "containment procedure" in sections and "description" in sections
    unl_gates = sum(1 for e in ev if e[0] == "enter" and e[2] is None)
    return {"epoch": epoch(file_stem), "file": file_stem, "cls": cls, "classic_format": classic,
            "unlabeled_gates": unl_gates, "joke": "joke" in tags}


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    articles, unlabeled = [], []
    stat = Counter()
    for f in sorted(glob.glob(str(RAW / "content_*.json"))):
        stem = Path(f).stem.replace("content_", "")
        for rec in json.load(open(f, encoding="utf-8")).values():
            ev = events(rec.get("raw_content") or "")
            acs = any(e[0] == "meta" and e[1] == "acs" for e in ev)
            art = next((e[2] for e in ev if e[0] == "meta" and e[1] == "level"), None)
            tree = parse(ev)
            gls = gate_levels(tree, [])
            feat = features(rec, ev, tree, stem)
            lead = tree.get("lead_acs")
            if art is None and lead and lead[1] < 300:
                art = lead[0]   # шапка ACS текстом в начале статьи, без шаблона — это уровень статьи
                stat["lead_text_acs"] += 1
            if art is None and not gls:
                text = strip_levels("\n".join(render(tree, 99, 0, [])))
                unlabeled.append({"link": rec["link"], "text": text, "n_words": len(text.split()), **feat})
                stat["unlabeled"] += 1
                continue
            if art is None:
                stat["excluded_gate_only"] += 1
                continue
            base = to_acs(art, acs)
            gls = [to_acs(g, True) for g in gls]
            if any(g < base for g in gls):
                stat["excluded_lower_block"] += 1
                continue
            versions = []
            for k in sorted({base, *gls}):
                text = strip_levels("\n".join(render(tree, k, base, [])))
                versions.append({"version_level": k, "label": k, "text": text, "n_words": len(text.split())})
            articles.append({"link": rec["link"], "base": base, "full": max(v["label"] for v in versions),
                             "source": "acs" if acs else "header", "versions": versions, **feat})
            stat["labeled_articles"] += 1
            stat["versions"] += len(versions)
    # разбиение по статьям с расслоением по (эпоха, уровень полной версии)
    rnd = random.Random(12)
    strata = defaultdict(list)
    for a in articles:
        strata[(a["epoch"], a["full"])].append(a)
    for group in strata.values():
        rnd.shuffle(group)
        n = len(group)
        for i, a in enumerate(group):
            r = i / n
            a["split"] = "train" if r < 0.70 else "val" if r < 0.85 else "test"
    with open(OUT / "dataset.jsonl", "w", encoding="utf-8") as w:
        for a in articles:
            for v in a["versions"]:
                row = {k: a[k] for k in a if k != "versions"}
                row.update(v)
                row["id"] = f'{a["link"]}#{v["version_level"]}'
                w.write(json.dumps(row, ensure_ascii=False) + "\n")
    with open(OUT / "unlabeled.jsonl", "w", encoding="utf-8") as w:
        for u in unlabeled:
            w.write(json.dumps(u, ensure_ascii=False) + "\n")
    split_lab = defaultdict(Counter)
    for a in articles:
        for v in a["versions"]:
            split_lab[a["split"]][v["label"]] += 1
    stat_out = {"counts": dict(stat),
                "labels_by_split": {s: dict(sorted(c.items())) for s, c in split_lab.items()},
                "articles_by_split": dict(Counter(a["split"] for a in articles)),
                "unlabeled_by_epoch": dict(Counter(u["epoch"] for u in unlabeled))}
    STATS.write_text(json.dumps(stat_out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(stat_out, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
