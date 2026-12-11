"""Способ B: разбор отрисованного HTML статьи (поле raw_content) через BeautifulSoup."""
import re

from bs4 import BeautifulSoup, NavigableString, Tag

from common import is_section_label, level_from_label

BLOCK = {"p", "li", "tr", "pre", "dd", "dt"}
HEADINGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
INLINE = {"span", "strong", "b", "em", "i", "a", "sup", "sub", "u", "s", "code", "br", "img", "tt", "big", "small", "font"}
JUNK_CLASSES = ("page-rate-widget", "rate-box", "creditRate", "footer-wikiwalk-nav", "licensebox",
                "credit", "page-tags", "info-container", "authorlink", "earthworm")


def clean_label(s: str) -> str:
    s = re.sub(r"\s+", " ", s or "").strip()
    return s.strip("+-▶◀▷◁■□◆•‡<>» ").strip()   # итерация 2: «>> Letter»


def prepare(html: str) -> Tag:
    """Корень #page-content без мусора; сноски подставлены в текст (правило 6)."""
    soup = BeautifulSoup(html, "html.parser")
    root = soup.select_one("#page-content") or soup
    for t in root.find_all(["script", "style"]):
        t.decompose()
    for t in root.find_all(class_=lambda c: c and any(j.lower() in c.lower() for j in JUNK_CLASSES)):
        t.decompose()
    # блок лицензии — свёрнутый блок «Licensing / Citation» (правило 7)
    for c in root.select("div.collapsible-block"):
        f = c.select_one(".collapsible-block-folded")
        if f and "licens" in f.get_text().lower():
            c.decompose()
    notes = {}
    for f in root.select("div.footnote-footer"):
        num = (f.get("id") or "").replace("footnote-", "")
        txt = re.sub(r"^\s*\d+\s*\.\s*", "", f.get_text(" ", strip=True))   # итерация 2: «2 . текст»
        notes[num] = txt
    for s in root.select("sup.footnoteref"):
        a = s.find("a")
        num = (a.get("id") or "").replace("footnoteref-", "") if a else ""
        s.replace_with(f" [сноска: {notes.get(num, '')}] ")
    for f in root.select("div.footnotes-footer"):
        f.decompose()
    return root


def events(html: str):
    root = prepare(html)
    out = []
    # ACS: уровень и классы — в метаданные (правило 1), сам блок из текста убрать
    acs = root.select_one("div.anom-bar-container")
    if acs:
        t = acs.get_text(" ", strip=True)
        m = re.search(r"Level\s*([0-6])", t)
        if m:
            out.append(("meta", "level", int(m.group(1))))
        out.append(("meta", "acs", t))
        acs.decompose()
    # старый заголовок «The following file is Level 4/7147 classified» в начале статьи
    full = root.get_text(" ", strip=True)
    m = re.search(r"level\s*([0-6])\s*/\s*\d{3,4}", full[:1500], re.I) or \
        re.search(r"following file is (?:classified )?level\s*([0-6])\s*/", full, re.I)   # итерация 4
    if m and not any(e[1] == "level" for e in out):
        out.append(("meta", "level", int(m.group(1))))
    walk(root, out)
    return out


def text_of(node) -> str:
    return re.sub(r"\s+", " ", node.get_text(" ", strip=True)).strip()


def walk(node: Tag, out: list):
    buf = []

    def flush():
        t = re.sub(r"\s+", " ", " ".join(buf)).strip()
        if t:
            out.append(("para", t))
        buf.clear()

    for ch in node.children:
        if isinstance(ch, NavigableString):
            buf.append(str(ch))
            continue
        if not isinstance(ch, Tag):
            continue
        name = ch.name
        cls = " ".join(ch.get("class", []))
        if name in INLINE:
            if name == "br":
                flush()
            else:
                buf.append(ch.get_text(" "))
            continue
        flush()
        if "collapsible-block" == cls.strip() or "collapsible-block" in cls.split():
            f = ch.select_one(".collapsible-block-folded")
            label = clean_label(f.get_text(" ") if f else "")
            unf = ch.select_one(".collapsible-block-unfolded")
            hide = unf.select_one(".collapsible-block-unfolded-link") if unf else None
            hide_label = clean_label(hide.get_text(" ")) if hide else ""
            if hide:
                hide.decompose()
            lvl = level_from_label(label) or level_from_label(hide_label)
            out.append(("enter", label, lvl))
            if unf:
                walk(unf, out)
            out.append(("exit",))
        elif "yui-navset" in cls:
            names = [clean_label(li.get_text(" ")) for li in ch.select("ul.yui-nav > li")]
            content = ch.select_one("div.yui-content")
            tabs = [d for d in content.find_all("div", recursive=False)] if content else []
            for i, d in enumerate(tabs):
                label = names[i] if i < len(names) else f"tab {i + 1}"
                out.append(("enter", label, level_from_label(label)))
                walk(d, out)
                out.append(("exit",))
        elif name in HEADINGS:
            out.append(("section", text_of(ch)))
        elif name == "hr":
            out.append(("break",))
        elif name in BLOCK:
            strong = ch.find(["strong", "b"])
            if name == "p" and strong is not None and ch.get_text(strip=True).startswith(strong.get_text(strip=True)):
                label = strong.get_text(" ", strip=True)
                if is_section_label(label):
                    out.append(("section", label))
            if name == "tr":
                t = " | ".join(text_of(c) for c in ch.find_all(["td", "th"]))
            else:
                t = text_of(ch)
            if t:
                out.append(("para", t))
        elif "scp-image-block" in cls:
            cap = ch.select_one(".scp-image-caption")
            if cap and text_of(cap):
                out.append(("para", "[изображение: " + text_of(cap) + "]"))
        else:
            walk(ch, out)
    flush()
