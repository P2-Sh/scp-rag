"""Общая часть опыта по нарезке (план 2.2): поток событий, нарезка по правилам, метрики.

Способы разбора (wikitext_events.py, html_events.py) переводят статью в поток событий:
    ("section", label)       — начался раздел (заголовок или метка вида **Description:**)
    ("enter", label, level)  — открылся свёрнутый блок или вкладка; level — уровень допуска или None
    ("exit",)                — блок закрылся
    ("break",)               — разрыв сцены (горизонтальная линия)
    ("para", text)           — абзац текста
    ("meta", key, value)     — данные статьи (уровень из ACS, класс объекта и т. п.)
Нарезка по правилам (make_chunks) общая для обоих способов, чтобы сравнивались способы разбора.
"""
import re
from dataclasses import dataclass, field

MAX_WORDS = 350   # предел фрагмента: ~460 токенов, влезает в контекст 512 у multilingual-e5
MIN_WORDS = 30    # короче — склеивается с соседом

# Метки, которые открывают раздел, а не реплику в протоколе («Dr. Gilman:», «SCP-682:»).
SECTION_WORDS = re.compile(
    r"^(item ?#|object class|special containment procedures?|description|addendum|appendix|"
    r"interview|incident|exploration|experiment|test|recovery|discovery|history|note|update|"
    r"document|log\b|foreword|preface|summary|background|report|transcript|memo|message|"
    r"supplement|procedure|containment|status|ecology|research|analysis|timeline)s?\b", re.I)
# итерация 3: слово целиком — «Interview Log» раздел, «Interviewer:» реплика
META_SECTIONS = re.compile(r"^(item ?#|object class)", re.I)
LEVEL_IN_LABEL = re.compile(r"level\s*([0-6])|clearance\s*([0-6])|(?<![\d/])([0-6])\s*/\s*\d{3,4}(?![\d/])", re.I)   # 12.12: не ловить даты 7/12/1977


def level_from_label(label: str):
    """Уровень допуска из подписи блока: «Enter Level 3 Credentials?» -> 3."""
    m = LEVEL_IN_LABEL.search(label or "")
    if not m:
        return None
    return int(next(g for g in m.groups() if g is not None))


def is_section_label(label: str) -> bool:
    return bool(SECTION_WORDS.match(label.strip()))


def nwords(text: str) -> int:
    return len(text.split())


@dataclass
class Chunk:
    address: str
    level: object          # int или None
    text: str
    words: int = 0
    meta: dict = field(default_factory=dict)


def split_long(text: str, limit: int) -> list[str]:
    """Абзац длиннее предела режется по предложениям."""
    sents = re.split(r"(?<=[.!?…])\s+", text)
    out, cur = [], []
    for s in sents:
        if cur and nwords(" ".join(cur + [s])) > limit:
            out.append(" ".join(cur))
            cur = []
        cur.append(s)
    if cur:
        out.append(" ".join(cur))
    # предложение длиннее предела (таблицы, сплошной текст) режется по словам
    res = []
    for o in out:
        w = o.split()
        res += [" ".join(w[i:i + limit]) for i in range(0, len(w), limit)] if len(w) > limit else [o]
    return res


def make_chunks(title: str, events, base_level=None) -> tuple[list[Chunk], dict]:
    """Нарезка по правилам 1–8 (см. ответ ассистента 12.12 и docs/article_structure.md)."""
    meta = {}
    gates = []            # стек открытых блоков: (label, level)
    section = None        # текущий раздел внутри самого внутреннего блока
    groups = []           # (path, level, [paragraphs]) — подряд идущие абзацы одного места
    skip_section = False

    def cur_level():
        lv = [g[1] for g in gates if g[1] is not None]
        if lv:
            return max(lv)
        return meta.get("level", base_level)

    def cur_path():
        p = [g[0] for g in gates]
        if section:
            p.append(section)
        return tuple(p)

    new_group = True
    for ev in events:
        kind = ev[0]
        if kind == "meta":
            meta[ev[1]] = ev[2]
        elif kind == "enter":
            gates.append((ev[1], ev[2]))
            section, new_group, skip_section = None, True, False
        elif kind == "exit":
            if gates:
                gates.pop()
            section, new_group, skip_section = None, True, False
        elif kind == "section":
            label = ev[1].split(":")[0].strip()[:60] or ev[1].strip()[:60]   # итерация 1: имя до двоеточия
            skip_section = bool(META_SECTIONS.match(label))       # правило 1: шапка -> метаданные
            section, new_group = label, True
        elif kind == "break":
            new_group = True
        elif kind == "para":
            text = re.sub(r"\s+", " ", ev[1]).strip()
            if not text:
                continue
            if skip_section:
                key = section.lower()
                meta[key] = text
                skip_section = False      # итерация 4: в метаданные идёт только абзац с самой меткой
                continue
            if new_group or not groups:
                groups.append((cur_path(), cur_level(), []))
                new_group = False
            groups[-1][2].append(text)

    # упаковка абзацев группы во фрагменты не длиннее MAX_WORDS (правило 3)
    chunks = []
    for path, level, paras in groups:
        addr = " › ".join([title] + [p for p in path if p])
        cur = []
        pieces = []
        for p in paras:
            for piece in (split_long(p, MAX_WORDS) if nwords(p) > MAX_WORDS else [p]):
                if cur and nwords(" ".join(cur + [piece])) > MAX_WORDS:
                    pieces.append(" ".join(cur))
                    cur = []
                cur.append(piece)
        if cur:
            pieces.append(" ".join(cur))
        for i, t in enumerate(pieces):
            a = addr + (f" (часть {i + 1})" if len(pieces) > 1 else "")
            chunks.append(Chunk(a, level, t))

    # правило 2: короткий фрагмент склеивается с соседом того же уровня
    merged = []
    i = 0
    while i < len(chunks):
        c = chunks[i]
        if nwords(c.text) < MIN_WORDS:
            nxt = chunks[i + 1] if i + 1 < len(chunks) else None
            if nxt and nxt.level == c.level and nwords(c.text + " " + nxt.text) <= MAX_WORDS:
                chunks[i + 1] = Chunk(c.address, c.level, c.text + "\n" + nxt.text)
                i += 1
                continue
            if merged and merged[-1].level == c.level and nwords(merged[-1].text + " " + c.text) <= MAX_WORDS:
                merged[-1].text += "\n" + c.text
                i += 1
                continue
        merged.append(c)
        i += 1
    for c in merged:
        c.words = nwords(c.text)
        c.text = f"[{c.address}]\n{c.text}"                    # правило 4: адрес в начале
    return merged, meta


def truth_from_events(events) -> list[tuple[str, object]]:
    """Эталон для метрик: каждый абзац с уровнем допуска. Уровень = уровень самого строгого
    открытого блока, иначе 'base' (общий текст статьи)."""
    gates, out = [], []
    for ev in events:
        if ev[0] == "enter":
            gates.append(ev[2])
        elif ev[0] == "exit" and gates:
            gates.pop()
        elif ev[0] == "para":
            lv = [g for g in gates if g is not None]
            out.append((ev[1], max(lv) if lv else "base"))
    return out


# ---------- метрики ----------
def norm(s: str) -> str:
    return " ".join(re.sub(r"[^\w]+", " ", s.lower()).split())


def evaluate(chunks_text: list[str], truth: list[tuple[str, object]]) -> dict:
    """truth — абзацы статьи с уровнем (из HTML). Абзац считается попавшим во фрагмент,
    если в нём есть первые 8 слов абзаца. Смешанный фрагмент — содержит абзацы разных уровней."""
    normed = [norm(t) for t in chunks_text]
    # уровни каждого абзаца: один и тот же абзац бывает в версиях статьи под разные уровни
    probe_levels = {}
    for t, lv in truth:
        if nwords(t) >= 8:
            probe_levels.setdefault(" ".join(norm(t).split()[:8]), set()).add(lv)
    found = 0
    chunk_sets = [[] for _ in normed]
    for probe, lvs in probe_levels.items():
        hit = False
        for i, c in enumerate(normed):
            if probe in c:
                chunk_sets[i].append(lvs)
                hit = True
        found += hit
    probes = probe_levels
    # смешанный фрагмент: нет уровня, общего для всех его абзацев
    levels_per_chunk = [set() if not s or set.intersection(*s) else {0, 1} for s in chunk_sets]
    words = [nwords(t) for t in chunks_text]
    n = len(words) or 1
    ws = sorted(words)
    return {
        "chunks": len(words),
        "total_words": sum(words),
        "median_words": ws[len(ws) // 2] if ws else 0,
        "max_words": max(words) if words else 0,
        "short_pct": round(100 * sum(w < MIN_WORDS for w in words) / n),
        "long_pct": round(100 * sum(w > 600 for w in words) / n),
        "mixed_level_chunks": sum(len(s) > 1 for s in levels_per_chunk),
        "coverage_pct": round(100 * found / len(probes)) if probes else 100,
    }
