"""Способ A: разбор вики-разметки Wikidot (поле raw_source) регулярными выражениями."""
import re

from common import is_section_label, level_from_label

A_TAG = re.compile(r"<a [^>]*>(.*?)</a>", re.S)          # выгрузка вставляет <a> внутрь [[include]]
INCLUDE = re.compile(r"\[\[include\s+([^\s\]|]+)(.*?)\]\]", re.S | re.I)
FOOTNOTE = re.compile(r"\[\[footnote\]\](.*?)\[\[/footnote\]\]", re.S | re.I)
COLL_OPEN = re.compile(r"\[\[collapsible\b([^\]]*)\]\]", re.I)
COLL_CLOSE = re.compile(r"\[\[/collapsible\]\]", re.I)
TAB_OPEN = re.compile(r"\[\[tab\s+([^\]]*)\]\]", re.I)
TAB_CLOSE = re.compile(r"\[\[/tab\]\]", re.I)
BOLD_LABEL = re.compile(r"^\s*(?:>\s*)*\*\*([^*\n]{2,60}?)\*\*")
TOKEN = re.compile(r"(\[\[collapsible\b[^\]]*\]\]|\[\[/collapsible\]\]|\[\[tab\s+[^\]]*\]\]|\[\[/tab\]\])", re.I)


def attr(s: str, name: str) -> str:
    m = re.search(name + r'\s*=\s*"([^"]*)"', s, re.I)
    return m.group(1) if m else ""


def inline_clean(s: str) -> str:
    s = re.sub(r"\[\[\[([^\]|]*)\|?([^\]]*)\]\]\]", lambda m: m.group(2) or m.group(1), s)   # [[[page|text]]]
    s = re.sub(r"\[(https?://|/)\S+\s+([^\]]+)\]", r"\2", s)                                    # [url text]
    s = re.sub(r"##[\w#]+\|(.*?)##", r"\1", s)                                                  # ##color|text##
    s = re.sub(r"\[\[/?[^\]]*\]\]", " ", s)                                                     # [[div]], [[span]]...
    s = re.sub(r"@@(.*?)@@", r"\1", s)
    s = re.sub(r"\{\{(.*?)\}\}", r"\1", s)
    s = s.replace("**", "").replace("//", "").replace("__", "").replace("||", " | ")
    s = re.sub(r"^\s*[>*#]+\s?", "", s)                                                         # цитаты, списки
    return re.sub(r"\s+", " ", s).strip()


def preprocess(src: str, out: list) -> str:
    src = A_TAG.sub(r"\1", src)
    # блок лицензии: от license-box до license-box-end (правило 7)
    src = re.sub(r"\[\[include[^\]]*license-box(?!-end).*?license-box-end[^\]]*\]\]", " ", src, flags=re.S | re.I)

    def inc(m):
        name, args = m.group(1).lower(), m.group(2)
        if "anomaly-class-bar" in name or "acs" in name.split(":")[-1]:
            lv = re.search(r"clearance\s*=\s*([0-6])", args, re.I)
            if lv:
                out.append(("meta", "level", int(lv.group(1))))
            out.append(("meta", "acs", re.sub(r"\s+", " ", args)[:300]))
            return " "
        if "image-block" in name or re.search(r"caption\s*=", args):   # итерация 2: любой шаблон с подписью
            cap = re.search(r"caption\s*=\s*([^|\]]+)", args)
            return f"\n\n[изображение: {cap.group(1).strip()}]\n\n" if cap else " "
        return " "
    src = INCLUDE.sub(inc, src)
    src = FOOTNOTE.sub(lambda m: f" [сноска: {inline_clean(m.group(1))}] ", src)   # правило 6
    src = re.sub(r"\[\[footnoteblock[^\]]*\]\]", " ", src, flags=re.I)
    src = re.sub(r"\[\[module\s+css[^\]]*\]\].*?\[\[/module\]\]", " ", src, flags=re.I | re.S)   # стили
    src = re.sub(r"\[\[module[^\]]*\]\]", " ", src, flags=re.I)
    src = re.sub(r"^.*<<.*\|.*>>.*$", " ", src, flags=re.M)                                     # навигация
    return src


def text_events(text: str, out: list):
    """Абзацы — куски между пустыми строками; заголовки «+ », линии «----», метки разделов."""
    for block in re.split(r"\n\s*\n", text):
        lines = [l for l in block.split("\n") if l.strip()]
        para = []
        for line in lines:
            if re.match(r"^\+{1,6}\s", line):
                if para:
                    out.append(("para", inline_clean(" ".join(para)))); para = []
                out.append(("section", inline_clean(line.lstrip("+ "))))
                continue
            if re.match(r"^\s*-{4,}\s*$", line):
                if para:
                    out.append(("para", inline_clean(" ".join(para)))); para = []
                out.append(("break",))
                continue
            m = BOLD_LABEL.match(line)
            if m and is_section_label(m.group(1)) and not para:
                out.append(("section", inline_clean(m.group(1))))
            para.append(line)
        if para:
            t = inline_clean(" ".join(para))
            if t:
                out.append(("para", t))


def events(src: str):
    out = []
    src = preprocess(src, out)
    for part in TOKEN.split(src):
        if COLL_OPEN.fullmatch(part):
            label = attr(part, "show")
            lvl = level_from_label(label) or level_from_label(attr(part, "hide"))
            out.append(("enter", label.strip("+-▶◀▷◁■□◆•‡<>» ").strip(), lvl))
        elif TAB_OPEN.fullmatch(part):
            label = TAB_OPEN.fullmatch(part).group(1).strip()
            out.append(("enter", label, level_from_label(label)))
        elif COLL_CLOSE.fullmatch(part) or TAB_CLOSE.fullmatch(part):
            out.append(("exit",))
        else:
            text_events(part, out)
    # уровень из заголовка «Level 3/7010» — в начале очищенного текста, как в способе B
    full = " ".join(e[1] for e in out if e[0] == "para")
    m = re.search(r"level\s*([0-6])\s*/\s*\d{3,4}", full[:1500], re.I) or \
        re.search(r"following file is (?:classified )?level\s*([0-6])\s*/", full, re.I)   # итерация 4
    if m and not any(e[0] == "meta" and e[1] == "level" for e in out):
        out.insert(0, ("meta", "level", int(m.group(1))))
    return out
