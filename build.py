#!/usr/bin/env python
"""Build aiact_openrag.db — a structurally-chunked, pre-embedded corpus of
Regulation (EU) 2024/1689 (the AI Act) from the EUR-Lex consolidated text.

Stages (each idempotent, cached under data/):
    fetch   download source HTML from EUR-Lex
    parse   structural parse -> data/chunks.json (runs verify assertions)
    report  print the parsed structure for human review
    embed   BGE-M3 embeddings -> data/embeddings.npy (resumable)
    db      write aiact_openrag.db

Usage:
    python build.py                 # run all stages
    python build.py --stage parse   # run one stage (and its prerequisites)
    python build.py --force         # ignore caches

Source: EUR-Lex, (c) European Union, 1998-2026. Reuse permitted under
Commission Decision 2011/833/EU. Only the EUR-Lex text is included; no
harmonised standards, no Commission guidance.
"""

import argparse
import hashlib
import json
import re
import sys
import unicodedata
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")

DATA = Path(__file__).parent / "data"

# The English text of the only consolidated version (02024R1689-20240712) is
# character-identical to the OJ text: all four corrigenda (R(01)-R(04)) concern
# other language versions only and no amending act exists (checked 2026-07-09).
# EUR-Lex serves no HTML manifestation for the consolidated CELEX, so we fetch
# the OJ HTML and record both identifiers.
CELEX_CONSOLIDATED = "02024R1689-20240712"
CELEX_OJ = "32024R1689"
SOURCE_URL = "https://eur-lex.europa.eu/legal-content/EN/TXT/HTML/?uri=OJ:L_202401689"
ELI_BASE = "https://eur-lex.europa.eu/eli/reg/2024/1689/oj/eng"

SOURCE_HTML = DATA / "aiact_oj.html"
CHUNKS_JSON = DATA / "chunks.json"

N_ARTICLES = 113
N_RECITALS = 180
ANNEXES = ["I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI", "XII", "XIII"]
ANNEX_III_TOP_POINTS = 8  # eight areas of high-risk use, Annex III
ANNEX_III_FIXTURE = {  # lettered points per area, consolidated text 02024R1689-20240712
    1: "abc", 2: "", 3: "abcd", 4: "ab", 5: "abcd", 6: "abcde", 7: "abcd", 8: "ab",
}

MAX_CHARS = 4000  # ~1000 tokens; beyond this, split on subparagraph boundaries


class ParseError(Exception):
    pass


def die(msg):
    raise ParseError(msg)


# ---------------------------------------------------------------- fetch

def stage_fetch(force=False):
    DATA.mkdir(exist_ok=True)
    if SOURCE_HTML.exists() and not force:
        print(f"[fetch] cached: {SOURCE_HTML} ({SOURCE_HTML.stat().st_size} bytes)")
        return
    import urllib.request
    req = urllib.request.Request(SOURCE_URL, headers={"User-Agent": "Mozilla/5.0"})
    html = urllib.request.urlopen(req, timeout=120).read()
    if len(html) < 1_000_000:
        die(f"fetch: got {len(html)} bytes, expected >1MB — EUR-Lex served an error page?")
    SOURCE_HTML.write_bytes(html)
    print(f"[fetch] wrote {SOURCE_HTML} ({len(html)} bytes)")


# ---------------------------------------------------------------- parse: text handling

NBSP = "\xa0"

def norm(s):
    s = unicodedata.normalize("NFC", s)
    s = s.replace(NBSP, " ").replace(" ", " ").replace(" ", " ")
    return re.sub(r"\s+", " ", s).strip()


class Coverage:
    """Tracks consumption of every text node so nothing is silently dropped."""

    def __init__(self, soup):
        from bs4 import NavigableString
        self.NavigableString = NavigableString
        self.consumed = {}  # id(node) -> how

    def take(self, el, how="chunk"):
        """Extract normalized text of el, marking all its text nodes consumed."""
        out = []
        for node in el.descendants if hasattr(el, "descendants") else []:
            if isinstance(node, self.NavigableString):
                self._mark(node, how)
                out.append(str(node))
        if isinstance(el, self.NavigableString):
            self._mark(el, how)
            out.append(str(el))
        return norm(" ".join(out))

    def _mark(self, node, how):
        k = id(node)
        if k in self.consumed and self.consumed[k] == "chunk" and how == "chunk" and norm(str(node)):
            die(f"text node consumed twice: {norm(str(node))[:120]!r}")
        self.consumed[k] = how

    def unconsumed_in(self, root):
        out = []
        for node in root.descendants:
            if isinstance(node, self.NavigableString) and norm(str(node)):
                if id(node) not in self.consumed:
                    out.append(norm(str(node)))
        return out


ENUM_RE = re.compile(r"^\(?([0-9]{1,3}(\.[0-9]{1,3})*|[a-z]{1,4}|[ivxl]{1,6})\)?[.)]?$")


def cell_marker(text):
    """'(a)' / '1.' / '(12)' / '3.1.' -> normalized marker string, or None."""
    t = text.strip()
    if not t or len(t) > 8:
        return None
    return t if ENUM_RE.match(t.strip("().")) else None


def marker_num(m):
    """'(a)' -> 'a', '3.1.' -> '3.1', '12.' -> '12'."""
    return m.strip().strip("()").rstrip(".").strip()


# ---------------------------------------------------------------- parse: chunk assembly

class Chunk:
    __slots__ = ("content_type", "chapter", "section", "article_num", "heading",
                 "heading_level", "text", "anchor", "parts")

    def __init__(self, content_type, article_num, heading, heading_level,
                 chapter=None, section=None, anchor=None):
        self.content_type = content_type
        self.article_num = article_num
        self.heading = heading
        self.heading_level = heading_level
        self.chapter = chapter
        self.section = section
        self.anchor = anchor
        self.text = ""
        self.parts = []  # list of (boundary_ok, text) for oversize splitting

    def add(self, text, boundary=True):
        if text:
            self.parts.append((boundary, text))
            self.text = (self.text + " " + text).strip() if self.text else text

    def finalize(self):
        """Split into one or more chunk dicts if oversize (on part boundaries).
        Recitals are never split: the spec is one chunk per recital."""
        if not self.text.strip():
            die(f"empty chunk: {self.article_num} ({self.heading})")
        base = dict(content_type=self.content_type, chapter=self.chapter,
                    section=self.section, article_num=self.article_num,
                    heading=self.heading, heading_level=self.heading_level,
                    anchor=self.anchor)
        if len(self.text) <= MAX_CHARS or self.content_type == "recital":
            return [dict(base, chunk_text=self.text, continued=0)]
        # split greedily on part boundaries
        pieces, cur = [], ""
        for _, t in self.parts:
            if cur and len(cur) + len(t) + 1 > MAX_CHARS:
                pieces.append(cur)
                cur = t
            else:
                cur = (cur + " " + t).strip()
        if cur:
            pieces.append(cur)
        if len(pieces) < 2:
            die(f"oversize chunk with no split boundary: {self.article_num}")
        print(f"  [split] {self.article_num}: {len(self.text)} chars -> {len(pieces)} chunks")
        return [dict(base, chunk_text=p, continued=i) for i, p in enumerate(pieces)]


def direct_tds(table):
    """Direct cells of a table, not descending into nested tables."""
    rows = table.find("tbody") or table
    tds = []
    for tr in rows.find_all("tr", recursive=False):
        tds.extend(tr.find_all("td", recursive=False))
    return tds


def table_unit_text(table, cov, inline_marker=True):
    """Extract an enumerated table row: returns (marker, text_with_nested_markers)."""
    tds = direct_tds(table)
    if not tds:
        die("table without cells")
    # marker cell(s): leading cells whose text is a bare enumeration marker (or empty)
    marker = None
    body_cells = []
    for td in tds:
        t = norm(td.get_text(" "))
        if marker is None and not body_cells:
            if not t:
                cov.take(td, "chunk")
                continue
            m = cell_marker(t)
            if m is not None:
                marker = m
                cov.take(td, "chunk")
                continue
        body_cells.append(td)
    parts = []
    for td in body_cells:
        parts.append(walk_inline(td, cov))
    return marker, norm(" ".join(p for p in parts if p))


def walk_inline(el, cov):
    """Flatten an element to text, inlining nested enumerated tables with markers."""
    from bs4 import NavigableString, Tag
    out = []
    for child in el.children:
        if isinstance(child, NavigableString):
            cov._mark(child, "chunk")
            out.append(str(child))
        elif isinstance(child, Tag):
            if child.name == "table":
                m, t = table_unit_text(child, cov)
                out.append(f"({m.strip('().')}) {t}" if m else t)
            else:
                out.append(walk_inline(child, cov))
    return norm(" ".join(o for o in out if o and o.strip()))


# ---------------------------------------------------------------- parse: recitals

def parse_recitals(soup, cov):
    chunks = []
    for n in range(1, N_RECITALS + 1):
        div = soup.find("div", id=f"rct_{n}")
        if div is None:
            die(f"recital {n} not found")
        marker_seen = False
        c = Chunk("recital", f"recital {n}", f"Recital ({n})", 1,
                  anchor=f"rct_{n}")
        for table in div.find_all("table", recursive=False):
            m, t = table_unit_text(table, cov)
            if m and m.strip("().") == str(n):
                marker_seen = True
            c.add(t)
        for p in div.find_all("p", recursive=False):
            c.add(cov.take(p))
        if not marker_seen:
            die(f"recital {n}: marker '({n})' not found in first cell")
        leftovers = cov.unconsumed_in(div)
        if leftovers:
            die(f"recital {n}: unconsumed text: {leftovers[:2]}")
        chunks.extend(c.finalize())
    return chunks


# ---------------------------------------------------------------- parse: articles

def heading_stack_for(art_div):
    """Chapter and section titles from ancestor cpt_* divs."""
    chapter = section = None
    for anc in art_div.parents:
        aid = anc.get("id", "") if hasattr(anc, "get") else ""
        if re.fullmatch(r"cpt_[IVX]+\.sct_\d+", aid) and section is None:
            ps = anc.find_all("p", class_=["oj-ti-section-1", "oj-ti-section-2"])
            section = norm(" — ".join(norm(p.get_text(" ")) for p in ps[:2]))
        elif re.fullmatch(r"cpt_[IVX]+", aid) and chapter is None:
            ps = anc.find_all("p", class_=["oj-ti-section-1", "oj-ti-section-2"])
            chapter = norm(" — ".join(norm(p.get_text(" ")) for p in ps[:2]))
    return chapter, section


def parse_articles(soup, cov):
    from bs4 import Tag
    chunks = []
    seen = []
    enc = soup.find("div", id="enc_1")
    if enc is None:
        die("enacting-terms container enc_1 not found")
    # consume chapter/section heading paragraphs
    for p in enc.find_all("p", class_=["oj-ti-section-1", "oj-ti-section-2"]):
        if p.find_parent("div", id=re.compile(r"^(cpt_|art_)")) is not None and \
           p.find_parent("div", id=re.compile(r"^art_")) is None:
            cov.take(p, "heading")

    for art_div in enc.find_all("div", id=re.compile(r"^art_\d+$")):
        art_no = int(art_div["id"].split("_")[1])
        seen.append(art_no)
        chapter, section = heading_stack_for(art_div)

        ti = art_div.find("p", class_="oj-ti-art")
        cov.take(ti, "heading")
        title_div = art_div.find("div", class_="eli-title")
        title = cov.take(title_div, "heading") if title_div else ""

        is_definitions = (art_no == 3)
        para_divs = art_div.find_all("div", id=re.compile(r"^\d{3}\.\d{3}$"), recursive=False)

        intro = Chunk("article", str(art_no), f"Article {art_no} — {title}", 3,
                      chapter, section, anchor=f"art_{art_no}")

        for child in art_div.children:
            if not isinstance(child, Tag):
                if norm(str(child)):
                    die(f"art {art_no}: stray text at article level")
                continue
            cid, cls = child.get("id", ""), child.get("class", []) or []
            if child is ti or "eli-title" in cls or "oj-ti-art" in cls:
                continue
            if re.fullmatch(r"\d{3}\.\d{3}", cid) and int(cid.split(".")[0]) == art_no:
                # numbered paragraph (guard: quoted amendment text in Arts 102-110
                # nests foreign NNN.MMM divs — those are content, not structure)
                pnum = int(cid.split(".")[1])
                c = Chunk("article", f"{art_no}({pnum})",
                          f"Article {art_no} — {title}", 4, chapter, section,
                          anchor=cid)
                for sub in child.children:
                    if not isinstance(sub, Tag):
                        if norm(str(sub)):
                            die(f"art {art_no}({pnum}): stray text")
                        continue
                    if sub.name == "table":
                        m, t = table_unit_text(sub, cov)
                        c.add(f"({m.strip('().')}) {t}" if m else t)
                    else:
                        c.add(cov.take(sub))
                chunks.extend(c.finalize())
            elif child.name == "table":
                m, t = table_unit_text(child, cov)
                if is_definitions and m:
                    d = Chunk("definition", f"3({m.strip('().')})",
                              f"Article 3 — Definitions", 4, chapter, section,
                              anchor="art_3")
                    d.add(t)
                    chunks.extend(d.finalize())
                else:
                    intro.add(f"({m.strip('().')}) {t}" if m else t)
            else:
                intro.add(cov.take(child))

        if intro.text.strip():
            chunks.extend(intro.finalize())
        elif not para_divs and not is_definitions:
            die(f"article {art_no}: no content found")

        leftovers = cov.unconsumed_in(art_div)
        if leftovers:
            die(f"article {art_no}: unconsumed text: {leftovers[:3]}")
    return chunks, seen


# ---------------------------------------------------------------- parse: annexes

def parse_one_annex(rn, div, cov):
    """Parse one annex into an ordered list of Chunk units, finalized at the end."""
    from bs4 import Tag, NavigableString
    tis = div.find_all("p", class_="oj-doc-ti")
    if not tis:
        die(f"Annex {rn}: no title")
    for p in tis:
        cov.take(p, "heading")
    title = norm(tis[1].get_text(" ")) if len(tis) > 1 else ""
    anx_label = f"Annex {rn}"
    heading = f"{anx_label} — {title}"

    state = {"section": None, "group": None, "prev_was_section": False}
    intro = Chunk("annex", anx_label, heading, 3, chapter=anx_label, anchor=f"anx_{rn}")
    units = [intro]

    def new_unit(num, level=4):
        art_num = f"{anx_label}({num})" if num.isalpha() else f"{anx_label}.{num}"
        c = Chunk("annex", art_num, heading, level, chapter=anx_label,
                  section=state["section"], anchor=f"anx_{rn}")
        units.append(c)
        return c

    def split_table(table):
        """-> (marker, prose_text, subunits[(marker,text)]) consuming all nodes.
        Subunits are returned separately only for Annex III; otherwise inlined."""
        tds = table.find_all("td", recursive=True)
        # only direct rows: use first tbody's direct trs' direct tds
        rows = table.find("tbody") or table
        tds = []
        for tr in rows.find_all("tr", recursive=False):
            tds.extend(tr.find_all("td", recursive=False))
        marker, body_tds = None, []
        for td in tds:
            t = norm(td.get_text(" "))
            if marker is None and not body_tds:
                if not t:
                    cov.take(td, "chunk")
                    continue
                m = cell_marker(t)
                if m is not None:
                    marker = m
                    cov.take(td, "chunk")
                    continue
            body_tds.append(td)
        prose, subunits = [], []
        for td in body_tds:
            for sub in td.children:
                if isinstance(sub, NavigableString):
                    cov._mark(sub, "chunk")
                    prose.append(str(sub))
                elif sub.name == "table":
                    sm, st = table_unit_text(sub, cov)
                    if rn == "III":
                        subunits.append((sm or "", st))
                    else:
                        prose.append(f"({marker_num(sm)}) {st}" if sm else st)
                else:
                    prose.append(walk_inline(sub, cov))
        return marker, norm(" ".join(p for p in prose if p and p.strip())), subunits

    def walk(container, depth=0):
        last = intro
        for child in container.children:
            if isinstance(child, NavigableString):
                if norm(str(child)):
                    die(f"Annex {rn}: stray top-level text: {norm(str(child))[:80]!r}")
                continue
            if not isinstance(child, Tag):
                continue
            cls = child.get("class", []) or []
            if "oj-doc-ti" in cls or child.name == "hr":
                continue
            if "oj-ti-grseq-1" in cls:
                txt = cov.take(child, "heading")
                m = re.match(r"^(\d+(\.\d+)*)\.?\s+(.*)", txt)
                if m:
                    # numbered group heading (Annex VII/X style) is itself a unit
                    state["group"] = m.group(1)
                    state["prev_was_section"] = False
                    last = new_unit(m.group(1))
                    last.add(txt)
                else:
                    state["section"] = (state["section"] + " — " + txt
                                        if state["prev_was_section"] else txt)
                    state["group"] = None
                    state["prev_was_section"] = True
                    last = intro
                continue
            state["prev_was_section"] = False
            if child.name == "table":
                marker, text, subunits = split_table(child)
                if marker is not None:
                    num = marker_num(marker)
                    if state["group"] and "." not in num:
                        num = f"{state['group']}({num})" if num.isalpha() else f"{state['group']}.{num}"
                    last = new_unit(num)
                    last.add(text)
                    for sm, st in subunits:
                        s = new_unit(f"{num}({marker_num(sm)})" if sm else num, level=5)
                        s.add(st)
                        last = s
                else:
                    last.add(text)
            elif "oj-enumeration-spacing" in cls:
                txt = cov.take(child)
                m = re.match(r"^(\d+(\.\d+)*)\.\s", txt)
                if m:
                    num = m.group(1)
                    if state["group"] and "." not in num:
                        num = f"{state['group']}.{num}"
                    last = new_unit(num)
                    last.add(txt)
                else:
                    last.add(txt)
            elif child.name == "div":
                last = walk(child, depth + 1)
            elif child.name in ("p", "span"):
                last.add(cov.take(child))
            else:
                die(f"Annex {rn}: unhandled element <{child.name} class={cls}>")
        return last

    walk(div)
    chunks = []
    for u in units:
        if u.text.strip():
            chunks.extend(u.finalize())
        elif u is not intro:
            die(f"Annex {rn}: empty unit {u.article_num}")
    return chunks


def parse_annexes(soup, cov):
    chunks = []
    for rn in ANNEXES:
        div = soup.find("div", id=f"anx_{rn}")
        if div is None:
            die(f"Annex {rn} not found")
        anx_chunks = parse_one_annex(rn, div, cov)
        if rn == "III":
            got = len([c for c in anx_chunks
                       if re.fullmatch(r"Annex III\.\d+", c["article_num"])])
            if got != ANNEX_III_TOP_POINTS:
                die(f"Annex III: expected {ANNEX_III_TOP_POINTS} top-level points, parsed {got}")
        leftovers = cov.unconsumed_in(div)
        if leftovers:
            die(f"Annex {rn}: {len(leftovers)} unconsumed text nodes, "
                f"first: {leftovers[0][:120]!r}")
        chunks.extend(anx_chunks)
    return chunks


# ---------------------------------------------------------------- verify

def verify(soup, cov, art_chunks, seen_articles, rec_chunks, anx_chunks):
    errs = []
    # 1. every article 1..113 exactly once
    from collections import Counter
    counts = Counter(seen_articles)
    missing = [n for n in range(1, N_ARTICLES + 1) if counts[n] != 1]
    if missing:
        errs.append(f"articles not appearing exactly once: {missing}")
    if set(counts) - set(range(1, N_ARTICLES + 1)):
        errs.append(f"unexpected article numbers: {sorted(set(counts) - set(range(1, N_ARTICLES + 1)))}")
    # independent cross-check against raw HTML
    raw_ti = len(soup.find_all("p", class_="oj-ti-art"))
    if raw_ti != N_ARTICLES:
        errs.append(f"raw HTML has {raw_ti} oj-ti-art headings, expected {N_ARTICLES}")

    # 2. no empty chunks
    all_chunks = rec_chunks + art_chunks + anx_chunks
    empties = [c["article_num"] for c in all_chunks if not c["chunk_text"].strip()]
    if empties:
        errs.append(f"empty chunks: {empties}")

    # 3. Annex III point count: independent regex count of lettered cells
    anx3 = soup.find("div", id="anx_III")
    raw_letters = len([p for p in anx3.find_all("p", class_="oj-normal")
                       if re.fullmatch(r"\([a-z]\)", norm(p.get_text()))])
    parsed_letters = len([c for c in anx_chunks
                          if re.match(r"Annex III\.\d+\([a-z]\)", c["article_num"])])
    if raw_letters != parsed_letters:
        errs.append(f"Annex III lettered points: raw={raw_letters} parsed={parsed_letters}")

    # 4. full-document coverage of normative text
    scope_ids = ([f"rct_{i}" for i in range(1, N_RECITALS + 1)] +
                 ["enc_1"] + [f"anx_{r}" for r in ANNEXES])
    for scope_id in scope_ids:
        el = soup.find("div", id=scope_id)
        left = cov.unconsumed_in(el)
        if left:
            errs.append(f"{scope_id}: {len(left)} unconsumed text nodes, first: {left[0][:120]!r}")

    # 5. zero dropped chars: every text node in scope must survive, post-norm,
    #    into an emitted field (chunk_text / heading / article_num / chapter /
    #    section). Assertion 4 proves each node was *consumed*; this proves
    #    consumption actually landed in the output. Explicit exclusions, each
    #    a documented relocation rather than a drop: "note-ref" (footnote
    #    markers, removed by rule at parse start) and bare enumeration marker
    #    cells (re-emitted as inline "(n)" prefixes or unit ids).
    from bs4 import NavigableString
    hay = "\n".join(
        [c["chunk_text"] for c in all_chunks] +
        [c["heading"] or "" for c in all_chunks] +
        [c["article_num"] for c in all_chunks] +
        sorted({c["chapter"] for c in all_chunks if c.get("chapter")}) +
        sorted({c["section"] for c in all_chunks if c.get("section")}))
    dropped = []
    for scope_id in scope_ids:
        el = soup.find("div", id=scope_id)
        for node in el.descendants:
            if not isinstance(node, NavigableString):
                continue
            t = norm(str(node))
            if not t or cell_marker(t):
                continue
            if cov.consumed.get(id(node)) == "note-ref":
                continue
            m = re.fullmatch(r"ANNEX ([IVXL]+)", t)
            if m and f"Annex {m.group(1)}" in hay:
                continue  # annex label survives as title-case unit id/chapter
            if t not in hay:
                dropped.append(f"{scope_id}: {t[:120]!r}")
    if dropped:
        errs.append(f"{len(dropped)} text nodes missing from emitted text, "
                    f"first: {dropped[0]}")

    # 6. Annex III fixture: unit ids must match the consolidated text's
    #    structure exactly (8 areas; lettered points per area). Catches
    #    parser drift that a bare count (assertion 3) would miss.
    expected = {"Annex III"}
    for n, letters in ANNEX_III_FIXTURE.items():
        expected.add(f"Annex III.{n}")
        expected.update(f"Annex III.{n}({l})" for l in letters)
    got = {c["article_num"] for c in anx_chunks
           if c["article_num"].startswith("Annex III")}
    if got != expected:
        errs.append(f"Annex III units drifted: missing={sorted(expected - got)} "
                    f"unexpected={sorted(got - expected)}")

    if errs:
        for e in errs:
            print("ASSERTION FAILED:", e, file=sys.stderr)
        die(f"{len(errs)} verification failure(s)")
    return len(all_chunks)


# ---------------------------------------------------------------- stage: parse

def stage_parse(force=False):
    if CHUNKS_JSON.exists() and not force:
        print(f"[parse] cached: {CHUNKS_JSON}")
        return json.loads(CHUNKS_JSON.read_text(encoding="utf-8"))
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(SOURCE_HTML.read_text(encoding="utf-8"), "lxml")
    cov = Coverage(soup)

    # Footnote reference superscripts are citation apparatus, not normative
    # text: remove them from chunk text by explicit rule (never silently).
    ntags = soup.find_all("span", class_="oj-note-tag")
    for span in ntags:
        cov.take(span, "note-ref")
        span.decompose()
    print(f"[parse] removed {len(ntags)} footnote reference markers (oj-note-tag)")

    rec = parse_recitals(soup, cov)
    print(f"[parse] recitals: {len(rec)} chunks")
    art, seen = parse_articles(soup, cov)
    print(f"[parse] articles: {len(art)} chunks ({len(seen)} articles)")
    anx = parse_annexes(soup, cov)
    print(f"[parse] annexes: {len(anx)} chunks")

    total = verify(soup, cov, art, seen, rec, anx)
    print(f"[parse] VERIFY OK — {total} chunks, all assertions passed")

    chunks = rec + art + anx
    for i, c in enumerate(chunks):
        c["chunk_id"] = i + 1
        c["celex_id"] = CELEX_CONSOLIDATED
        c["eli_url"] = f"{ELI_BASE}#{c.pop('anchor')}"
    CHUNKS_JSON.write_text(json.dumps(chunks, ensure_ascii=False, indent=1),
                           encoding="utf-8")
    print(f"[parse] wrote {CHUNKS_JSON}")
    return chunks


# ---------------------------------------------------------------- stage: report

def stage_report():
    chunks = json.loads(CHUNKS_JSON.read_text(encoding="utf-8"))
    from collections import Counter
    by_type = Counter(c["content_type"] for c in chunks)
    print("\n=== STRUCTURE REPORT ===")
    print(f"total chunks: {len(chunks)}  by type: {dict(by_type)}")
    lens = sorted(len(c["chunk_text"]) for c in chunks)
    print(f"chunk chars: min={lens[0]} median={lens[len(lens)//2]} p95={lens[int(len(lens)*.95)]} max={lens[-1]}")
    conts = [c["article_num"] for c in chunks if c.get("continued")]
    print(f"continuation chunks (split >{MAX_CHARS} chars): {len(conts)}: {sorted(set(conts))}")

    print("\n--- chapters/sections ---")
    seen = set()
    for c in chunks:
        if c["content_type"] in ("article", "definition"):
            key = (c["chapter"], c["section"])
            if key not in seen:
                seen.add(key)
                print(f"  {c['chapter'] or '?'}  |  {c['section'] or ''}   [from Article {c['article_num']}]")

    print("\n--- per-article paragraph counts ---")
    from collections import defaultdict
    per = defaultdict(list)
    for c in chunks:
        if c["content_type"] in ("article", "definition"):
            art = re.match(r"(\d+)", c["article_num"]).group(1)
            per[int(art)].append(c["article_num"])
    line = []
    for n in sorted(per):
        line.append(f"art{n}:{len(per[n])}")
    print("  " + " ".join(line))

    print("\n--- annex point counts ---")
    per = defaultdict(int)
    for c in chunks:
        if c["content_type"] == "annex":
            per[c["article_num"].split(".")[0].replace("Annex ", "")] += 1
    for r in ANNEXES:
        print(f"  Annex {r}: {per[r]} chunks")

    print("\n--- ANNEX III headings (please review) ---")
    lines = ["# Annex III units — every parsed unit, leading text (200 chars);",
             "# eyeball against the consolidated text: 8 areas + lettered points.", ""]
    for c in chunks:
        if c["content_type"] == "annex" and c["article_num"].startswith("Annex III"):
            t = c["chunk_text"]
            lines.append(f"{c['article_num']:<22} {t[:200]}{'…' if len(t) > 200 else ''}")
    out = "\n".join(lines)
    print(out)
    dst = Path(__file__).parent / "docs" / "annex_iii_headings.txt"
    dst.write_text(out + "\n", encoding="utf-8")
    print(f"\n[report] wrote {dst}")


# ---------------------------------------------------------------- derive

# risk_tier: derived ONLY where the text is unambiguous; NULL rather than guess.
# Every rule below is documented with its provision in docs/derivation.md and
# the audit rationale in docs/label-audit.md.
CH3_ARTICLES = set(range(6, 50))          # Chapter III "HIGH-RISK AI SYSTEMS"
HIGH_ANNEXES = {"I", "III", "IV", "V", "VI", "VII", "VIII", "IX"}
GPAI_ARTICLES = set(range(51, 57))        # Chapter V "GENERAL-PURPOSE AI MODELS"
GPAI_ANNEXES = {"XI", "XII", "XIII"}

# Application dates, Article 113(1)-(3)
DATE_DEFAULT = "2026-08-02"               # Art 113, second sentence
DATE_CH_I_II = "2025-02-02"               # Art 113(a): Chapters I and II
DATE_2025 = "2025-08-02"                  # Art 113(b): Ch III s.4, Ch V, Ch VII, Ch XII, Art 78 (except Art 101)
DATE_ART_6_1 = "2027-08-02"               # Art 113(c): Article 6(1)
ARTS_2025 = set(range(28, 40)) | set(range(51, 57)) | set(range(64, 71)) | {78, 99, 100}
ARTS_CH_I_II = set(range(1, 6))

ANNEX_DATES = {  # an annex applies when its governing article applies
    "II": DATE_CH_I_II,   # governs Art 5(1)(h)(iii) - Chapter II
    "XI": DATE_2025, "XII": DATE_2025, "XIII": DATE_2025,  # govern Ch V (Arts 51-56)
}

# obligation_on: chunk-level operative-subject detection (docs/label-audit.md
# Part 3). A sentence assigns a role iff exactly one distinct role noun occurs
# before the sentence's first operative modal (shall/may) AND at least one
# occurrence is in subject position (sentence start or after a comma, with an
# optional determiner) — so leading temporal/conditional clauses are stepped
# over, while object mentions ("shall inform the provider") never match
# because they follow the modal, and multi-role subjects ("Providers and
# deployers shall") yield no label.
OBL_MODAL = re.compile(r"\b(?:shall|may)\b")
OBL_ROLE = re.compile(r"\b(provider|deployer|importer|distributor)s?\b", re.I)
# A candidate subject head: sentence start or after a comma, skipping a
# coordinating and/or, a determiner, and at most one adjective ("That initial
# provider shall…"). Heads are how we locate the operative subject.
OBL_SUBJ_HEAD = re.compile(
    r"(?:^|,\s+)(?:(?:and|or)\s+)?(?:(?:the|a|any|such|that|those)\s+)?"
    r"(\w+)(?:\s+(\w+))?", re.I)
OBL_SENT_SPLIT = re.compile(r"(?<=[.;:])\s+(?=[A-Z(‘'\"])")
OBL_ROLE_WORD = re.compile(r"(?:provider|deployer|importer|distributor)s?", re.I)
OBL_OVERRIDES = {
    # 27(4)'s grammatical subject is "the fundamental rights impact
    # assessment", but the provision exclusively modulates how the deployer's
    # Art 27(1) obligation is discharged; the deployer is the only candidate
    # legal subject.
    "27(4)": "deployer",
    # 57(7) is competent-authority-bound (guidance, written proof, exit
    # report); the single trailing "Providers may use…" permission does not
    # make the provider the chunk's obligated subject.
    "57(7)": None,
}


# "For providers…, the aspects may…" — a prepositional scoping phrase is not
# a subject; its role token must not satisfy the sentence-initial rule.
OBL_PREP = re.compile(
    r"(?:for|where|upon|in|on|by|of|to|under|after|before|following|prior|"
    r"without|pursuant|notwithstanding|regarding|when|if|during)", re.I)
# passive beneficiary ("providers shall be directed…"): the role is acted
# upon, not obligated. Predicative adjectives (liable, responsible, subject)
# don't end in -ed/-en and still pass.
OBL_PASSIVE = re.compile(r"^\s*(?:not\s+)?be\s+\w+(?:ed|en)\b", re.I)


def _head_is_role(m):
    first, second = m.group(1), m.group(2)
    if OBL_ROLE_WORD.fullmatch(first):
        return True
    return bool(second and OBL_ROLE_WORD.fullmatch(second)
                and not OBL_PREP.fullmatch(first))


def obligated_role(text):
    """Enum role that is the operative subject of a sentence's first
    shall/may. Accept iff exactly one distinct role noun occurs before the
    modal AND the role is either the sentence-initial subject head (commas
    inside its descriptor — "…that are public authorities, or Union
    institutions, bodies, offices or agencies shall…" — don't disqualify it)
    or the LAST comma-anchored head before the modal (leading clauses:
    "Prior to …, providers … shall"). This rejects sentences where a later
    head supersedes the role as subject: "Where … the provider …, the
    Commission may…" / "…, it may require…"."""
    body = re.sub(r"^\d{1,3}\.\s*", "", text)
    roles = set()
    for sent in OBL_SENT_SPLIT.split(body):
        m = OBL_MODAL.search(sent)
        if not m:
            continue
        pre = sent[:m.start()]
        found = {w.group(1).lower() for w in OBL_ROLE.finditer(pre)}
        if len(found) != 1:
            continue                        # no role, or multi-role subject
        if OBL_PASSIVE.match(sent[m.end():]):
            continue                        # role is acted upon, not obligated
        heads = list(OBL_SUBJ_HEAD.finditer(pre))
        if not heads:
            continue
        first_is = heads[0].start() == 0 and _head_is_role(heads[0])
        last_is = _head_is_role(heads[-1])
        # plural anaphor: "Where providers do not comply …, they shall …".
        # Only when the role itself heads a clause (so "…used directly by
        # deployers…, they shall…" — antecedent: the authorities — is out).
        they_is = (heads[-1].group(1).lower() == "they"
                   and any(t and OBL_ROLE_WORD.fullmatch(t) and t.endswith("s")
                           for h in heads for t in h.groups()))
        if first_is or last_is or they_is:
            roles |= found
    return roles.pop() if len(roles) == 1 else None


def art_no_of(chunk):
    m = re.match(r"(\d+)", chunk["article_num"])
    return int(m.group(1)) if m else None


def derive(chunks):
    for c in chunks:
        ct, num = c["content_type"], c["article_num"]
        art = art_no_of(c) if ct in ("article", "definition") else None
        anx = num.split(".")[0].replace("Annex ", "").split("(")[0] if ct == "annex" else None

        # ---- risk_tier: direct textual classification ONLY (label-audit Part 2)
        tier = None
        if ct == "article":
            if num.startswith("5(1)"):
                tier = "prohibited"        # 5(1): "shall be prohibited"
            elif num in ("6(1)", "6(2)"):
                tier = "high"              # "shall be considered to be high-risk"
        elif ct == "annex" and anx == "III":
            tier = "high"                  # the list Art 6(2) incorporates;
                                           # rebuttable via Art 6(3)
        c["risk_tier"] = tier
        # `limited` / `minimal` are reserved, never assigned: the operative
        # text never classifies a system into those tiers (Commission
        # taxonomy only). Art 6(3) is NULL: it states when a system is NOT
        # high-risk.

        # ---- regime_bucket: structural/conventional regime association
        bucket = None
        if ct == "article" and art is not None:
            if art == 5:
                bucket = "prohibited-practices"
            elif art in CH3_ARTICLES:
                bucket = "high-risk"
            elif art == 50:
                bucket = "transparency"    # conventionally "limited risk"
            elif art in GPAI_ARTICLES:
                bucket = "gpai"
            elif art == 95:
                bucket = "voluntary-codes"  # conventionally "minimal risk"
        elif ct == "annex":
            if anx == "II":
                bucket = "prohibited-practices"
            elif anx in HIGH_ANNEXES:
                bucket = "high-risk"
            elif anx in GPAI_ANNEXES:
                bucket = "gpai"
        c["regime_bucket"] = bucket

        # ---- obligation_on (chunk-level operative subject)
        role = None
        if ct == "article":
            if num in OBL_OVERRIDES:
                role = OBL_OVERRIDES[num]
            else:
                role = obligated_role(c["chunk_text"])
        c["obligation_on"] = role

        # ---- date_in_force (EARLIEST date the provision applies, per Art 113;
        #      obligations attaching via the Art 6(1) route apply later,
        #      2027-08-02 — see docs/label-audit.md Part 5)
        date = None
        if ct in ("article", "definition"):
            if num.startswith("6(1)"):
                date = DATE_ART_6_1
            elif art in ARTS_CH_I_II:
                date = DATE_CH_I_II
            elif art in ARTS_2025:
                date = DATE_2025
            else:
                date = DATE_DEFAULT
        elif ct == "annex":
            if anx == "I":
                date = None                # sole operative route is Art 6(1)
                                           # (applies 2027-08-02) but Art
                                           # 113(c)'s "corresponding
                                           # obligations" scope is
                                           # interpretive → NULL over guess
            else:
                date = ANNEX_DATES.get(anx, DATE_DEFAULT)
        c["date_in_force"] = date          # recitals: NULL (not operative text)
    return chunks


# ---------------------------------------------------------------- embed

EMB_NPY = DATA / "embeddings.npy"
EMB_DONE = DATA / "embeddings.done.json"
EMB_MODEL = "BAAI/bge-m3"
EMB_DIM = 1024
EMB_BATCH = 16


def stage_embed(force=False):
    import numpy as np
    chunks = json.loads(CHUNKS_JSON.read_text(encoding="utf-8"))
    n = len(chunks)
    done = set()
    if EMB_NPY.exists() and EMB_DONE.exists() and not force:
        done = set(json.loads(EMB_DONE.read_text()))
        if len(done) == n:
            print(f"[embed] cached: {EMB_NPY} ({n} vectors)")
            return
    emb = (np.lib.format.open_memmap(EMB_NPY, mode="r+")
           if EMB_NPY.exists() and not force else
           np.lib.format.open_memmap(EMB_NPY, mode="w+", dtype=np.float32,
                                     shape=(n, EMB_DIM)))
    from sentence_transformers import SentenceTransformer
    model = SentenceTransformer(EMB_MODEL)
    todo = [i for i in range(n) if i not in done]
    print(f"[embed] {len(todo)} of {n} chunks to embed (resumable)")
    for start in range(0, len(todo), EMB_BATCH):
        idx = todo[start:start + EMB_BATCH]
        texts = [chunks[i]["chunk_text"] for i in idx]
        vecs = model.encode(texts, batch_size=EMB_BATCH,
                            normalize_embeddings=True)
        emb[idx] = np.asarray(vecs, dtype=np.float32)
        done.update(idx)
        EMB_DONE.write_text(json.dumps(sorted(done)))
        print(f"[embed] {len(done)}/{n}", flush=True)
    emb.flush()
    print(f"[embed] wrote {EMB_NPY}")


# ---------------------------------------------------------------- db

DB_PATH = Path(__file__).parent / "aiact_openrag.db"


def stage_db(force=False):
    import sqlite3
    import numpy as np
    chunks = json.loads(CHUNKS_JSON.read_text(encoding="utf-8"))
    derive(chunks)
    emb = np.load(EMB_NPY, mmap_mode="r")
    if emb.shape != (len(chunks), EMB_DIM):
        die(f"db: embeddings shape {emb.shape} != ({len(chunks)}, {EMB_DIM})")
    done = set(json.loads(EMB_DONE.read_text()))
    if len(done) != len(chunks):
        die(f"db: only {len(done)}/{len(chunks)} embeddings computed — run embed stage")
    if DB_PATH.exists():
        if not force:
            print(f"[db] exists: {DB_PATH} (use --force to rebuild)")
            return
        DB_PATH.unlink()
    con = sqlite3.connect(DB_PATH)
    con.executescript("""
        CREATE TABLE EmbeddingContent (
            chunk_id      INTEGER PRIMARY KEY,
            celex_id      TEXT,
            content_type  TEXT,
            chapter       TEXT,
            section       TEXT,
            article_num   TEXT,
            heading       TEXT,
            heading_level INTEGER,
            chunk_text    TEXT,
            risk_tier     TEXT,
            obligation_on TEXT,
            eli_url       TEXT,
            date_in_force TEXT,
            embedding     BLOB,
            continued     INTEGER DEFAULT 0,
            regime_bucket TEXT
        );
        CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT);
        CREATE INDEX idx_article ON EmbeddingContent(article_num);
        CREATE INDEX idx_type ON EmbeddingContent(content_type);
        CREATE INDEX idx_tier ON EmbeddingContent(risk_tier);
        CREATE INDEX idx_bucket ON EmbeddingContent(regime_bucket);
    """)
    rows = []
    for i, c in enumerate(chunks):
        vec = np.asarray(emb[i], dtype=np.float32).tobytes()
        rows.append((c["chunk_id"], c["celex_id"], c["content_type"],
                     c["chapter"], c["section"], c["article_num"], c["heading"],
                     c["heading_level"], c["chunk_text"], c["risk_tier"],
                     c["obligation_on"], c["eli_url"], c["date_in_force"],
                     vec, c.get("continued", 0), c["regime_bucket"]))
    con.executemany("INSERT INTO EmbeddingContent VALUES "
                    "(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
    con.executemany("INSERT INTO meta VALUES (?,?)", [
        ("celex_consolidated", CELEX_CONSOLIDATED),
        ("celex_oj", CELEX_OJ),
        ("source_url", SOURCE_URL),
        ("embedding_model", EMB_MODEL),
        ("embedding_dim", str(EMB_DIM)),
        ("license", "EUR-Lex text (c) European Union, reuse permitted under "
                    "Commission Decision 2011/833/EU"),
        ("numbering_note", "English consolidated text 02024R1689-20240712 is "
                           "identical to OJ 32024R1689; article numbering unchanged"),
        ("schema_version", "2"),
        ("risk_tier_semantics",
         "Direct textual classification only: 5(1)=prohibited; 6(1)/6(2) and "
         "Annex III=high (rebuttable per Art 6(3)). 'limited'/'minimal' are "
         "reserved, never assigned — the Act's operative text never "
         "classifies into those tiers. See docs/label-audit.md."),
        ("regime_bucket_semantics",
         "Structural/conventional regime association: prohibited-practices "
         "(Art 5, Annex II), high-risk (Arts 6-49, Annexes I, III-IX), "
         "transparency (Art 50), gpai (Arts 51-56, Annexes XI-XIII), "
         "voluntary-codes (Art 95). Pre-v2 risk_tier population maps onto "
         "these buckets."),
        ("obligation_on_semantics",
         "Chunk-level operative subject: the enum role in subject position "
         "of a sentence's first shall/may. Two documented overrides: 27(4)="
         "deployer, 57(7)=NULL. NULL for authority/Commission/AI-Office/"
         "authorised-representative-bound, multi-role, or descriptive chunks."),
        ("date_in_force_semantics",
         "EARLIEST application date per Art 113 (not entry into force; not "
         "universal application — Art 6(1)-route obligations attach from "
         "2027-08-02). Annex I is NULL: its single-date assignment would be "
         "interpretive."),
    ])
    con.commit()
    n = con.execute("SELECT COUNT(*) FROM EmbeddingContent").fetchone()[0]
    con.close()
    print(f"[db] wrote {DB_PATH} ({n} rows)")


# ---------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", choices=["fetch", "parse", "report", "embed", "db"])
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()

    try:
        if args.stage in (None, "fetch", "parse", "report", "embed", "db"):
            stage_fetch(args.force and args.stage == "fetch")
        if args.stage in (None, "parse", "report", "embed", "db"):
            stage_parse(args.force and args.stage in (None, "parse"))
        if args.stage in (None, "report"):
            stage_report()
        if args.stage in (None, "embed", "db"):
            stage_embed(args.force and args.stage == "embed")
        if args.stage in (None, "db"):
            stage_db(args.force and args.stage in (None, "db"))
    except ParseError as e:
        print(f"\nBUILD FAILED: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
