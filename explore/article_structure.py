"""Разбор структуры статей SCP: годится ли она для нарезки по структуре.

Зачем: решение 2.2 плана (нарезка по структуре). Скрипт считает по вики-разметке (raw_source),
какими средствами авторы делят статью на части, и какого размера получаются части.

Запуск (из корня проекта):
    python -X utf8 explore/article_structure.py data/probe/content_series-1.json [...]

Что считает для каждого файла выгрузки scp-data:
- доля статей с классическими метками «Special Containment Procedures» и «Description»;
- доля статей с заголовками вики (строки «+ ...»), свёрнутыми блоками, вкладками, сносками;
- частые метки-разделители вида **Addendum 1:** в начале строки;
- длина статей в словах и длина частей при делении по меткам, заголовкам и свёрнутым блокам.
"""
import json
import re
import statistics
import sys
from collections import Counter

# Начало новой части: заголовок вики, жирная метка в начале строки, свёрнутый блок, вкладка.
HEADING = re.compile(r"^\+{1,6}\s+(.+)$", re.M)
BOLD_LABEL = re.compile(r"^\s*(?:>\s*)?\*\*([^*\n]{2,60}?)\*\*", re.M)
COLLAPSIBLE = re.compile(r"\[\[collapsible", re.I)
TABVIEW = re.compile(r"\[\[tabview", re.I)
TAB = re.compile(r"\[\[tab\s", re.I)
FOOTNOTE = re.compile(r"\[\[footnote\]\]", re.I)
SPLIT = re.compile(r"^\+{1,6}\s|^\s*(?:>\s*)?\*\*[^*\n]{2,60}?\*\*|\[\[collapsible|\[\[tab\s", re.M | re.I)
MARKUP = re.compile(r"\[\[.*?\]\]|\[\[|\]\]|@@|##\w*\||##|\*\*|//|__|--|\{\{|\}\}|\|\|")


def words(text: str) -> int:
    return len(MARKUP.sub(" ", text).split())


def norm_label(label: str) -> str:
    """'Addendum 7119-4:' -> 'addendum N'; убирает номера, двоеточие, регистр."""
    label = label.strip().rstrip(":").strip().lower()
    label = re.sub(r"[\d]+([-./]\w+)*", "N", label)
    return re.sub(r"\s+", " ", label)


# Метки, которые открывают раздел, а не реплику в протоколе («Dr. Gilman:», «SCP-682:»).
SECTION_WORDS = re.compile(
    r"^(item ?#|object class|special containment procedures|description|addendum|appendix|"
    r"interview|incident|exploration|experiment|test|recovery|discovery|history|note|update|"
    r"document|log\b|foreword|preface|summary|background|report|transcript|memo|message|"
    r"supplement|procedure|containment|status|ecology|research|analysis|timeline)", re.I)
SECTION_SPLIT = re.compile(
    r"^\+{1,6}\s|\[\[collapsible|\[\[tab\s|^\s*(?:>\s*)?\*\*([^*\n]{2,60}?)\*\*", re.M | re.I)


def section_parts(src: str) -> list[int]:
    """Длины частей в словах при делении только по разделам: заголовки, свёрнутые блоки,
    вкладки и жирные метки из SECTION_WORDS. Реплики протоколов разделом не считаются."""
    cuts = []
    for m in SECTION_SPLIT.finditer(src):
        label = m.group(1)
        if label is None or SECTION_WORDS.match(label.strip()):
            cuts.append(m.start())
    cuts.append(len(src))
    out, prev = [], 0
    for c in cuts:
        w = words(src[prev:c])
        if w:
            out.append(w)
        prev = c
    return out


def analyze_sections(path: str) -> None:
    data = json.load(open(path, encoding="utf-8"))
    parts, per_art = [], []
    for rec in data.values():
        p = section_parts(rec.get("raw_source") or "")
        parts += p
        per_art.append(len(p))
    xs = sorted(parts)
    q = lambda p: xs[min(len(xs) - 1, int(p * len(xs)))]
    print(f"  [только разделы] частей {len(parts)}, на статью медиана {statistics.median(per_art):.0f}; "
          f"слов: медиана {statistics.median(parts):.0f}, 75% {q(.75)}, 90% {q(.9)}, 99% {q(.99)}; "
          f"<30 слов {100 * sum(w < 30 for w in parts) / len(parts):.0f}%, "
          f">600 слов {100 * sum(w > 600 for w in parts) / len(parts):.0f}%")


def analyze(path: str) -> None:
    data = json.load(open(path, encoding="utf-8"))
    n = len(data)
    has = Counter()
    labels = Counter()
    art_words, part_words = [], []
    for rec in data.values():
        src = rec.get("raw_source") or ""
        if re.search(r"special containment procedures", src, re.I):
            has["SCP_label"] += 1
        if re.search(r"\*\*\s*description\s*:?\s*\*\*", src, re.I):
            has["Description_label"] += 1
        if HEADING.search(src):
            has["headings"] += 1
        if COLLAPSIBLE.search(src):
            has["collapsible"] += 1
        if TABVIEW.search(src):
            has["tabview"] += 1
        if FOOTNOTE.search(src):
            has["footnote"] += 1
        if not (HEADING.search(src) or BOLD_LABEL.search(src) or COLLAPSIBLE.search(src)):
            has["no_structure"] += 1
        for m in BOLD_LABEL.finditer(src):
            labels[norm_label(m.group(1))] += 1
        art_words.append(words(src))
        cuts = [m.start() for m in SPLIT.finditer(src)] + [len(src)]
        prev = 0
        for c in cuts:
            w = words(src[prev:c])
            if w:
                part_words.append(w)
            prev = c

    def q(xs, p):
        xs = sorted(xs)
        return xs[min(len(xs) - 1, int(p * len(xs)))]

    print(f"\n=== {path}: {n} страниц")
    for k in ["SCP_label", "Description_label", "headings", "collapsible", "tabview", "footnote", "no_structure"]:
        print(f"  {k:18s} {has[k]:5d}  ({100 * has[k] / n:4.0f}%)")
    print(f"  слов в статье: медиана {statistics.median(art_words):.0f}, 90% {q(art_words, .9)}, макс {max(art_words)}")
    small = sum(w < 30 for w in part_words) / len(part_words)
    big = sum(w > 600 for w in part_words) / len(part_words)
    print(f"  частей {len(part_words)}: медиана {statistics.median(part_words):.0f} слов, 90% {q(part_words, .9)}, "
          f"макс {max(part_words)}; <30 слов {100 * small:.0f}%, >600 слов {100 * big:.0f}%")
    print("  частые метки:", ", ".join(f"{k} ({v})" for k, v in labels.most_common(25)))


if __name__ == "__main__":
    for p in sys.argv[1:]:
        analyze(p)
        analyze_sections(p)
