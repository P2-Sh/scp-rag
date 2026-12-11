"""Опыт по нарезке (план 2.2): сравнение способов разбора статей.

A — вики-разметка + регулярные выражения (wikitext_events.py) + общие правила нарезки;
B — HTML + BeautifulSoup (html_events.py) + те же правила;
C — готовый нарезчик LangChain: HTMLHeaderTextSplitter + RecursiveCharacterTextSplitter.

Запуск из корня проекта:
    uv run --with beautifulsoup4 --with langchain-text-splitters python -X utf8 explore/chunking/run.py [dev|test]
Пишет explore/out/chunking_<набор>.html (фрагменты рядом) и explore/out/chunking_<набор>.json (метрики).
Эталон для метрик «смешанные уровни» и «покрытие» строится из HTML (способ B), поэтому B в
метриках имеет фору: их смысл — поймать A и C на смешении уровней и потере текста.
"""
import html as H
import json
import random
import re
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import html_events  # noqa: E402
import wikitext_events  # noqa: E402
from common import evaluate, make_chunks, truth_from_events  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
PROBE = ROOT / "data" / "probe"
OUT = ROOT / "explore" / "out"


def load(name):
    return json.load(open(PROBE / name, encoding="utf-8"))


def pick_sets():
    s1, s5, s8 = load("content_series-1.json"), load("content_series-5.json"), load("content_series-8.0.json")
    joke, tales = load("content_joke.json"), load("content_2015.json")
    # статья 5-й серии с самым длинным протоколом: больше всего реплик Interviewer
    interview5 = max(s5, key=lambda k: (s5[k].get("raw_source") or "").count("**Interviewer"))
    tab8 = [k for k in sorted(s8) if "[[tabview" in (s8[k].get("raw_source") or "").lower()]
    plain_tales = sorted(
        [k for k, v in tales.items() if not re.search(r"^\+|\[\[collapsible|\*\*[^*\n]{2,40}:", v.get("raw_source") or "", re.M)],
        key=lambda k: len(tales[k].get("raw_source") or ""))
    jokes = sorted(joke, key=lambda k: len(joke[k].get("raw_source") or ""))
    dev = [("s1", s1, "SCP-173"), ("s1", s1, "SCP-682"), ("s5", s5, interview5),
           ("s8", s8, "SCP-7080"), ("s8", s8, "SCP-7119"), ("s8", s8, "SCP-7010"),
           ("s8", s8, tab8[0]), ("joke", joke, jokes[len(jokes) // 2]),
           ("tale", tales, plain_tales[len(plain_tales) // 2])]
    # проверочный набор: случайные статьи тех же видов, не из dev
    rnd = random.Random(42)
    used = {k for _, _, k in dev}
    def r(src, n, cond=lambda v: True):
        ks = [k for k in sorted(src) if k not in used and cond(src[k])]
        return rnd.sample(ks, n)
    has_coll = lambda v: "[[collapsible" in (v.get("raw_source") or "").lower()
    test = ([("s1", s1, k) for k in r(s1, 2)] + [("s5", s5, k) for k in r(s5, 2, has_coll)] +
            [("s8", s8, k) for k in r(s8, 2, has_coll)] + [("s8", s8, k) for k in r(s8, 1, lambda v: "[[tabview" in (v.get("raw_source") or "").lower())] +
            [("joke", joke, k) for k in r(joke, 1)] + [("tale", tales, k) for k in r(tales, 2)])
    used |= {k for _, _, k in test}
    rnd = random.Random(7)
    test2 = ([("s1", s1, k) for k in r(s1, 2)] + [("s5", s5, k) for k in r(s5, 3, has_coll)] +
             [("s8", s8, k) for k in r(s8, 3, has_coll)] + [("s8", s8, k) for k in r(s8, 1, lambda v: "[[tabview" in (v.get("raw_source") or "").lower())] +
             [("joke", joke, k) for k in r(joke, 1)] + [("tale", tales, k) for k in r(tales, 2)])
    return {"dev": dev, "test": test, "test2": test2}


def method_c(html: str):
    from langchain_text_splitters import HTMLHeaderTextSplitter, RecursiveCharacterTextSplitter
    root = html_events.prepare(html)              # тот же мусор убран, чтобы сравнивать именно нарезку
    hs = HTMLHeaderTextSplitter([("h1", "h1"), ("h2", "h2"), ("h3", "h3")])
    docs = hs.split_text(str(root))
    rs = RecursiveCharacterTextSplitter(chunk_size=2000, chunk_overlap=200)   # ~350 слов, как MAX_WORDS
    return [d.page_content for d in rs.split_documents(docs)]


def run(which: str):
    OUT.mkdir(parents=True, exist_ok=True)
    rows, sections = [], []
    for kind, src, key in pick_sets()[which]:
        rec = src[key]
        title = rec.get("title") or key
        ev_b = html_events.events(rec.get("raw_content") or "")
        truth = truth_from_events(ev_b)
        res = {}
        ch_a, meta_a = make_chunks(title, wikitext_events.events(rec.get("raw_source") or ""))
        ch_b, meta_b = make_chunks(title, ev_b)
        ch_c = method_c(rec.get("raw_content") or "")
        res["A"] = (ch_a, meta_a, evaluate([c.text for c in ch_a], truth))
        res["B"] = (ch_b, meta_b, evaluate([c.text for c in ch_b], truth))
        res["C"] = ([type("C", (), {"address": "", "level": None, "words": len(t.split()), "text": t})() for t in ch_c],
                    {}, evaluate(ch_c, truth))
        gated = sorted({lv for _, lv in truth if lv != "base"})
        for m in "ABC":
            rows.append({"set": which, "kind": kind, "page": key, "method": m, **res[m][2],
                         "article_level": res[m][1].get("level"), "gated_levels": gated})
        sections.append((kind, key, title, res, gated))
    json.dump(rows, open(OUT / f"chunking_{which}.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    write_html(which, rows, sections)
    print_table(rows)


def print_table(rows):
    print(f"{'страница':28s} м  слов  фрагм  мед  макс  <30%  >600%  смеш  покр%  ур.статьи")
    for r in rows:
        print(f"{r['kind'] + ' ' + r['page']:28.28s} {r['method']} {r['total_words']:5d} {r['chunks']:5d} {r['median_words']:4d} {r['max_words']:5d}"
              f" {r['short_pct']:5d} {r['long_pct']:6d} {r['mixed_level_chunks']:5d} {r['coverage_pct']:6d}  {r['article_level']}")
    for m in "ABC":
        rs = [r for r in rows if r["method"] == m]
        print(f"ИТОГО {m}: смешанных {sum(r['mixed_level_chunks'] for r in rs)}, покрытие медиана "
              f"{statistics.median(r['coverage_pct'] for r in rs)}%, мин {min(r['coverage_pct'] for r in rs)}%")


def write_html(which, rows, sections):
    css = """body{font:14px sans-serif;margin:16px} table{border-collapse:collapse} td,th{border:1px solid #ccc;padding:3px 6px}
    .cols{display:flex;gap:8px} .col{flex:1;min-width:0} .ch{border:1px solid #bbb;margin:4px 0;padding:4px;background:#fafafa}
    .ch pre{white-space:pre-wrap;max-height:220px;overflow:auto;margin:2px 0;font:12px monospace}
    .lv{color:#a00;font-weight:bold} h2{margin-top:32px;border-top:3px solid #333;padding-top:8px}"""
    p = [f"<!DOCTYPE html><meta charset=utf-8><title>Нарезка: {which}</title><style>{css}</style>",
         f"<h1>Опыт по нарезке, набор {which}</h1><p>A — вики-разметка; B — HTML; C — LangChain. "
         "смеш — фрагментов с текстом разных уровней допуска; покр — доля абзацев статьи, попавших во фрагменты.</p><table><tr>"]
    keys = ["kind", "page", "method", "total_words", "chunks", "median_words", "max_words", "short_pct", "long_pct",
            "mixed_level_chunks", "coverage_pct", "article_level", "gated_levels"]
    p.append("".join(f"<th>{k}</th>" for k in keys) + "</tr>")
    for r in rows:
        p.append("<tr>" + "".join(f"<td>{H.escape(str(r[k]))}</td>" for k in keys) + "</tr>")
    p.append("</table>")
    for kind, key, title, res, gated in sections:
        p.append(f"<h2>{H.escape(kind)} · {H.escape(key)} · {H.escape(title)} · закрытые уровни: {gated}</h2><div class=cols>")
        for m in "ABC":
            chunks, meta, ev = res[m]
            p.append(f"<div class=col><h3>{m}: {ev['chunks']} фрагм., уровень статьи {meta.get('level')}</h3>")
            if meta:
                p.append("<div class=ch><b>метаданные</b><pre>" + H.escape(json.dumps(meta, ensure_ascii=False, indent=0)[:600]) + "</pre></div>")
            for c in chunks:
                lv = f"<span class=lv>уровень {c.level}</span> · " if c.level is not None else ""
                p.append(f"<div class=ch>{lv}{c.words} сл.<pre>{H.escape(c.text)}</pre></div>")
            p.append("</div>")
        p.append("</div>")
    (OUT / f"chunking_{which}.html").write_text("\n".join(p), encoding="utf-8")


if __name__ == "__main__":
    run(sys.argv[1] if len(sys.argv) > 1 else "dev")
