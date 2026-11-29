#!/usr/bin/env python3
"""tadoku2epub: turn a folder of Tadoku graded-reader PDFs into text-only EPUB3 books
with real furigana (<ruby>), no pictures, big gothic text and reflowable layout.

USAGE
    python3 -I tadoku2epub.py INPUT_DIR OUTPUT_DIR [--fixes fixes.json] [--transcripts DIR]

    INPUT_DIR    folder of Tadoku PDFs (any file names; the book slug such as "akai" is
                 taken from the usual Tadoku name, e.g. f0080e-akai-v5.pdf)
    OUTPUT_DIR   where "<slug> <title>.epub" files go, plus report.txt and _needs-reading/

REQUIREMENTS
    Python 3.9+, pymupdf.  fontTools is strongly recommended: some Tadoku PDFs embed fonts
    with an empty ToUnicode table, and fontTools decodes those through the font's own cmap.
    Without it those books come out empty and are flagged instead.
        python3 -m pip install pymupdf fonttools

WHAT IT DOES AUTOMATICALLY (books whose words are real PDF text)
    * reads every glyph with PyMuPDF, decodes glyph IDs through the embedded font cmap
      when ToUnicode is empty, and drops glyphs drawn twice (outline/shadow effects)
    * finds furigana by geometry: a small all-kana line sitting just above a larger line
      becomes <ruby> on the kanji (or katakana / Latin / digit word) it sits over
    * keeps the title, byline and story pages, moves the colophon to a credits block,
      skips the "how to read Tadoku" and licence pages, and keeps the CC licence line

WHAT IT CANNOT DO (reported in report.txt, never guessed)
    * books whose story text is drawn as pictures: page renders are written to
      OUTPUT_DIR/_needs-reading/<slug>/ with a transcript template. Type the text there
      (format below), save it as <slug>.txt in a transcripts folder, rerun with
      --transcripts that folder, and the book is built from your transcript.
      A book counts as picture-text when under 60% of its story pages carry PDF text.
    * words drawn as pictures inside an otherwise normal book (a title, a sound effect):
      story pages that yield no text are listed as warnings. Add them with --fixes.

TRANSCRIPT FORMAT (UTF-8 text)
    title: 小[ちい]さい　猫[ねこ]    reading in [] goes on the run of kanji just before it
    subtitle: ...               optional line under the title
    ---                         starts a new page
    猫[ねこ]が　いる。            one line per printed line
    {バス|ばす}に乗[の]る          {base|reading} for katakana, Latin or digits
    credits:                    everything after this line is the colophon
    # note                      lines starting with # are ignored

FIXES FILE (JSON, optional), keyed by slug:
    {"somebook": {"title": "小[ちい]さい　猫[ねこ]",
                  "append": {"7": ["大[おお]きい！"]},
                  "drop": ["見本"]}}
    title   replaces the detected title (transcript markup)
    append  adds lines (markup) at the end of that PDF page (0-based page number)
    drop    removes paragraphs whose plain text is exactly one of these

The output is a personal reading copy. Tadoku books are CC BY-NC-ND 4.0: do not share
the converted files.
"""
import sys, os, re, io, html, zipfile, uuid, unicodedata, argparse, json, glob, datetime
import pymupdf
try:
    from fontTools.ttLib import TTFont
except ImportError:  # optional, see REQUIREMENTS
    TTFont = None

LICENSE = ("この作品はクリエイティブ・コモンズ表示‒非営利‒改変禁止4.0国際ライセンスの下に提供されています。"
           "（CC BY-NC-ND 4.0）NPO多言語多読　tadoku.org")
DEFAULT_DROP = {"見本"}          # "sample" stamp some PDFs carry
MIN_STORY_CHARS = 15            # below this the book is treated as picture-text
MIN_TEXT_PAGES = 0.6            # ...or when fewer than this share of story pages have text
CREDIT_START = re.compile(r"発行|制作年月日|作者|作　：|作：")

# Big-text default (about 13 characters per line on a 4-inch screen).
# Everything is relative, so the reader's own font-size setting still works.
CSS = """@charset "utf-8";
html { -epub-writing-mode: horizontal-tb; writing-mode: horizontal-tb; }
body { font-family: "Noto Sans CJK JP", "Hiragino Kaku Gothic ProN", "Hiragino Sans", "Yu Gothic", "Meiryo", sans-serif; font-size: 150%; font-weight: 500; line-height: 2.1; margin: 0 0.4em; }
h1 { font-size: 1.15em; font-weight: bold; text-align: center; margin: 0.8em 0 0.8em; line-height: 2.1; }
p { margin: 0 0 0.6em; text-indent: 0; }
ruby { ruby-position: over; }
rt { font-size: 0.5em; font-weight: normal; }
hr.pg { border: none; border-top: 1px dotted #999; margin: 1em 30%; }
.byline { text-align: center; font-size: 0.75em; margin-bottom: 1.2em; }
.credits { font-size: 0.6em; line-height: 1.6; margin-top: 2em; }
"""


# ================================================================ text extraction
def is_kanji(c):
    o = ord(c)
    return (0x4E00 <= o <= 0x9FFF) or (0x3400 <= o <= 0x4DBF) or c in "々〆ヶ"


def is_kana(c):
    o = ord(c)
    return (0x3040 <= o <= 0x30FF) or c in "ー〜～"


def is_katakana(c):
    o = ord(c)
    return 0x30A0 <= o <= 0x30FF and c != "・"


def sane(c):
    o = ord(c)
    if o < 0x80:
        return True
    if 0x3000 <= o <= 0x30FF or 0x4E00 <= o <= 0x9FFF or 0xFF00 <= o <= 0xFFEF or 0x3400 <= o <= 0x4DBF:
        return True
    return c in "…・―—‘’“”※★☆○●◎→♪🎵〇①②③④⑤⑥❶❷❸❹❺➊➋➌➍➎‒–─"


# ---------------------------------------------------------------- fonts
def build_gid_maps(doc):
    """basefont-name (no subset prefix) -> list of {gid: char} from embedded TrueType cmaps
    for Identity-H fonts whose ToUnicode is missing or empty."""
    maps = {}
    if TTFont is None:
        return maps
    seen = set()
    for p in doc:
        for f in p.get_fonts(full=True):
            xref, ext, typ, name, ref, enc = f[:6]
            if xref in seen:
                continue
            seen.add(xref)
            if enc != "Identity-H" or ext not in ("ttf", "otf"):
                continue
            obj = doc.xref_object(xref)
            m = re.search(r"/ToUnicode (\d+) 0 R", obj)
            if m:
                s = doc.xref_stream(int(m.group(1))).decode("latin1")
                if "bfchar" in s or "bfrange" in s:
                    continue
            try:
                _, _, _, buf = doc.extract_font(xref)
                tt = TTFont(io.BytesIO(buf))
                cm = tt.getBestCmap() or {}
                rev = {}
                for u, g in sorted(cm.items()):
                    rev.setdefault(tt.getGlyphID(g), chr(u))
            except Exception:
                continue
            base = name.split("+", 1)[-1]
            maps.setdefault(base, []).append(rev)
    return maps


def page_chars(page, gidmaps):
    """Return list of dict(c, x0,y0,x1,y1, size) with decoded chars."""
    out = []
    for sp in page.get_texttrace():
        if sp.get("type", 0) == 3:  # invisible text
            continue
        if sp["opacity"] == 0:
            continue
        chars = sp["chars"]
        raw = "".join(chr(u) if u > 0 else "�" for u, g, o, b in chars)
        cand = gidmaps.get(sp["font"], [])
        text = raw
        if cand and not all(sane(c) for c in raw):
            best = None
            for rev in cand:
                dec = "".join(rev.get(g, "�") for u, g, o, b in chars)
                score = sum(1 for c in dec if c != "�" and sane(c))
                if best is None or score > best[0]:
                    best = (score, dec)
            text = best[1]
        wm = sp.get("wmode", 0)
        for ch, (u, g, o, b) in zip(text, chars):
            if ch.isspace() or ch == "�":
                continue
            out.append(dict(c=unicodedata.normalize("NFKC", ch) if ch in "０１２３４５６７８９" else ch,
                            x0=b[0], y0=b[1], x1=b[2], y1=b[3], size=sp["size"], wmode=wm))
    # drop duplicates (text drawn twice for outline / shadow effects)
    keep = []
    for c in out:
        dup = False
        for k in keep:
            if k["c"] == c["c"]:
                ix = max(0, min(k["x1"], c["x1"]) - max(k["x0"], c["x0"]))
                iy = max(0, min(k["y1"], c["y1"]) - max(k["y0"], c["y0"]))
                a1 = (c["x1"] - c["x0"]) * (c["y1"] - c["y0"]) or 1
                if ix * iy > 0.5 * a1:
                    dup = True; break
        if not dup:
            keep.append(c)
    return keep


# ---------------------------------------------------------------- layout
def group_lines(chars):
    """Cluster chars into horizontal lines by size and vertical centre."""
    chars = sorted(chars, key=lambda c: (round((c["y0"] + c["y1"]) / 2), c["x0"]))
    lines = []
    for c in chars:
        cy = (c["y0"] + c["y1"]) / 2
        placed = False
        for L in lines:
            if abs(L["size"] - c["size"]) / max(L["size"], c["size"]) < 0.2 and abs(L["cy"] - cy) < 0.35 * L["size"]:
                L["chars"].append(c)
                placed = True
                break
        if not placed:
            lines.append(dict(size=c["size"], cy=cy, chars=[c]))
    for L in lines:
        L["chars"].sort(key=lambda c: c["x0"])
        L["x0"] = min(c["x0"] for c in L["chars"]); L["x1"] = max(c["x1"] for c in L["chars"])
        L["y0"] = min(c["y0"] for c in L["chars"]); L["y1"] = max(c["y1"] for c in L["chars"])
        L["text"] = "".join(c["c"] for c in L["chars"])
    return lines


def split_runs(chars, gapfac):
    runs = [[chars[0]]]
    for a, b in zip(chars, chars[1:]):
        if b["x0"] - a["x1"] > gapfac * a["size"]:
            runs.append([b])
        else:
            runs[-1].append(b)
    return runs


PAGENUM = re.compile(r"^[\s\-─ー－‒–—]*[0-9]+[\s\-─ー－‒–—]*$")


def build_page(lines, report, pno):
    # 1. classify ruby lines
    ruby_lines, base_lines = [], []
    for L in lines:
        if PAGENUM.match(L["text"]):
            continue
        is_r = False
        if all(is_kana(c["c"]) for c in L["chars"]):
            for B in lines:
                if B is L or B["size"] < 1.15 * L["size"] or not any(is_kanji(c["c"]) or is_katakana(c["c"]) for c in B["chars"]):
                    continue
                gap = B["y0"] - L["y1"]
                if not (-0.4 * L["size"] <= gap <= 1.2 * L["size"] and B["x0"] - L["size"] < L["x1"] and L["x0"] < B["x1"] + L["size"]):
                    continue
                if B["size"] >= 1.6 * L["size"]:
                    is_r = True; break
                # big ruby: every group must sit over a kanji/katakana
                ok = True
                for grp in split_runs(L["chars"], 0.9):
                    gx0, gx1 = grp[0]["x0"], grp[-1]["x1"]
                    if not any((is_kanji(c["c"]) or is_katakana(c["c"])) and c["x1"] > gx0 and c["x0"] < gx1 for c in B["chars"]):
                        ok = False; break
                if ok:
                    is_r = True; break
        (ruby_lines if is_r else base_lines).append(L)
    # 2. attach ruby groups to base chars
    for B in base_lines:
        for c in B["chars"]:
            c["rt"] = None; c["grp"] = None
    gid = 0
    for R in ruby_lines:
        # base line right below
        cands = [B for B in base_lines if B["size"] >= 1.15 * R["size"] and -0.4 * R["size"] <= B["y0"] - R["y1"] <= 1.2 * R["size"]]
        if not cands:
            report["orphan_ruby"].append((pno, R["text"])); continue
        for grp in split_runs(R["chars"], 0.9):
            gx0 = grp[0]["x0"]; gx1 = grp[-1]["x1"]; gc = (gx0 + gx1) / 2
            rs = grp[0]["size"]
            B = min(cands, key=lambda B: 0 if B["x0"] - rs <= gc <= B["x1"] + rs else min(abs(gc - B["x0"]), abs(gc - B["x1"])))
            under = [i for i, c in enumerate(B["chars"]) if gx0 - 0.3 * rs <= (c["x0"] + c["x1"]) / 2 <= gx1 + 0.3 * rs]
            if not under:
                i = min(range(len(B["chars"])), key=lambda i: abs((B["chars"][i]["x0"] + B["chars"][i]["x1"]) / 2 - gc))
                under = [i]
            reading = "".join(c["c"] for c in grp)
            def cls(ch):
                if is_kanji(ch): return "k"
                if is_katakana(ch): return "t"
                if ch.isascii() and ch.isalpha(): return "l"
                if ch.isdigit(): return "n"
                if ch in "～〜": return "w"  # wave dash inside a word (ファ～ア): neutral, never extends a word
                return "o"
            eligible = lambda ch: cls(ch) != "o"
            uc = {cls(B["chars"][i]["c"]) for i in under} - {"w"}
            if uc == {"k"}:  # a long reading over a kanji must not swallow a ～ beside it (承～)
                under = [i for i in under if cls(B["chars"][i]["c"]) != "w"]
            assignments = []  # list of (base index list, reading)
            if uc in ({"k"}, {"t"}, {"l"}, {"n"}):
                assignments.append((under, reading))
            else:
                # assign each ruby char to the nearest eligible base char
                elig = [i for i, c in enumerate(B["chars"]) if eligible(c["c"])]
                if not elig:
                    report["orphan_ruby"].append((pno, reading)); continue
                per = {}
                for rc in grp:
                    rcx = (rc["x0"] + rc["x1"]) / 2
                    i = min(elig, key=lambda i: abs((B["chars"][i]["x0"] + B["chars"][i]["x1"]) / 2 - rcx))
                    per.setdefault(i, []).append(rc["c"])
                idx = sorted(per)
                cur = [idx[0]]
                for i in idx[1:]:
                    k0 = cls(B["chars"][cur[-1]]["c"])
                    if all(cls(B["chars"][j]["c"]) == k0 for j in range(cur[-1] + 1, i + 1)):
                        cur.extend(range(cur[-1] + 1, i + 1))
                    else:
                        assignments.append((cur, "".join(x for j in cur for x in per.get(j, [])))); cur = [i]
                assignments.append((cur, "".join(x for j in cur for x in per.get(j, []))))
            for pick, rd in assignments:
                # katakana / Latin / digits: ruby always covers the whole word
                k0 = cls(B["chars"][pick[0]]["c"])
                if k0 in ("t", "l", "n"):
                    pick = list(pick)
                    while pick[0] > 0 and cls(B["chars"][pick[0] - 1]["c"]) == k0 and B["chars"][pick[0]]["x0"] - B["chars"][pick[0] - 1]["x1"] < 0.3 * B["chars"][pick[0]]["size"]:
                        pick.insert(0, pick[0] - 1)
                    while pick[-1] + 1 < len(B["chars"]) and cls(B["chars"][pick[-1] + 1]["c"]) == k0 and B["chars"][pick[-1] + 1]["x0"] - B["chars"][pick[-1]]["x1"] < 0.3 * B["chars"][pick[-1]]["size"]:
                        pick.append(pick[-1] + 1)
                existing = {B["chars"][i]["grp"] for i in pick if B["chars"][i]["grp"] is not None}
                if existing:
                    g = existing.pop()
                    members = [c for c in B["chars"] if c["grp"] == g]
                    rt0 = members[0]["rt"]
                    newrt = rd + rt0 if B["chars"][pick[0]]["x0"] < members[0]["x0"] else rt0 + rd
                    for i in pick:
                        B["chars"][i]["grp"] = g
                    for c in B["chars"]:
                        if c["grp"] == g:
                            c["rt"] = newrt
                else:
                    gid += 1
                    for i in pick:
                        B["chars"][i]["grp"] = gid; B["chars"][i]["rt"] = rd
    # 2b. merge adjacent katakana ruby groups into one word-level ruby
    for B in base_lines:
        ch = B["chars"]
        for i in range(1, len(ch)):
            a, b = ch[i - 1], ch[i]
            if a["grp"] is not None and b["grp"] is not None and a["grp"] != b["grp"] \
               and (is_katakana(a["c"]) and is_katakana(b["c"])) and b["x0"] - a["x1"] < 0.3 * b["size"]:
                ga, gb = a["grp"], b["grp"]
                newrt = a["rt"] + b["rt"]
                for c in ch:
                    if c["grp"] in (ga, gb):
                        c["grp"] = ga; c["rt"] = newrt
    # 3. serialise base lines into rows / paragraphs
    base_lines.sort(key=lambda L: (L["y0"], L["x0"]))
    rows = []
    for L in base_lines:
        if rows and abs(rows[-1][0]["cy"] - L["cy"]) < 0.4 * max(rows[-1][0]["size"], L["size"]):
            rows[-1].append(L)
        else:
            rows.append([L])
    paras = []
    prev = None
    for row in rows:
        row.sort(key=lambda L: L["x0"])
        segs = []
        for L in row:
            for run in split_runs(L["chars"], 0.5):
                segs.append(run)
        htmlparts, plain, bare = [], [], []
        for k, run in enumerate(segs):
            if k:
                htmlparts.append("　"); plain.append("　"); bare.append("　")
            i = 0
            noruby = all(x["grp"] is None for x in run)
            while i < len(run):
                c = run[i]
                if i and ord(c["c"]) < 0x80 and ord(run[i-1]["c"]) < 0x80 and c["x0"] - run[i-1]["x1"] > 0.18 * c["size"]:
                    htmlparts.append(" "); plain.append(" "); bare.append(" ")
                elif i and noruby and c["x0"] - run[i-1]["x1"] > 0.25 * c["size"] and not (ord(c["c"]) < 0x80 and ord(run[i-1]["c"]) < 0x80):
                    htmlparts.append("　"); plain.append("　"); bare.append("　")
                if c["grp"] is not None:
                    j = i
                    while j < len(run) and run[j]["grp"] == c["grp"]:
                        j += 1
                    base = "".join(x["c"] for x in run[i:j])
                    htmlparts.append(f"<ruby>{html.escape(base)}<rt>{html.escape(c['rt'])}</rt></ruby>")
                    plain.append(f"{base}[{c['rt']}]"); bare.append(base)
                    i = j
                else:
                    htmlparts.append(html.escape(c["c"])); plain.append(c["c"]); bare.append(c["c"])
                    i += 1
        size = max(L["size"] for L in row)
        y0 = min(L["y0"] for L in row); y1 = max(L["y1"] for L in row)
        text = "".join(plain)
        join = False
        if prev and paras:
            psize, py1, ptext = prev
            if abs(psize - size) / size < 0.15 and y0 - py1 < 0.9 * size and not re.search(r"[。！？!?」』…・)）]$", ptext) and len(row) == 1:
                join = True
        if join:
            paras[-1]["html"] += "<br/>" + "".join(htmlparts); paras[-1]["plain"] += " / " + text; paras[-1]["bare"] += "\n" + "".join(bare)
            paras[-1].setdefault("rows", [paras[-1]["bare"].split("\n")[0]]).append("".join(bare))
        else:
            paras.append(dict(html="".join(htmlparts), plain=text, size=size, bare="".join(bare), y0=y0))
        prev = (size, y1, text)
    for B in base_lines:
        for c in B["chars"]:
            if is_kanji(c["c"]) and c["rt"] is None:
                report["kanji_no_ruby"].append((pno, c["c"]))
    return paras


def classify_page(paras_plain):
    t = "".join(paras_plain)
    if "多読の読み方" in t or "How to do Tadoku" in t:
        return "rules"
    if "クリエイティブ" in t and "tadoku.org" in t:
        return "license"
    return "story"


# ================================================================ markup (transcripts, fixes)
def mk(markup):
    """Transcript markup -> HTML.  漢字[よみ] puts the reading on the run of kanji just
    before it; {base|reading} gives explicit ruby for any base."""
    out, i = [], 0
    while i < len(markup):
        ch = markup[i]
        if ch == "{":
            j = markup.index("}", i)
            base, rd = markup[i + 1:j].split("|", 1)
            out.append(f"<ruby>{html.escape(base)}<rt>{html.escape(rd)}</rt></ruby>")
            i = j + 1
        elif ch == "[":
            j = markup.index("]", i)
            rd = markup[i + 1:j]
            k = len(out)
            while k > 0 and len(out[k - 1]) == 1 and is_kanji(out[k - 1]):
                k -= 1
            base = "".join(out[k:])
            if not base:
                raise ValueError(f"reading [{rd}] has no kanji before it: {markup}")
            del out[k:]
            out.append(f"<ruby>{base}<rt>{html.escape(rd)}</rt></ruby>")
            i = j + 1
        else:
            out.append(html.escape(ch))
            i += 1
    return "".join(out)


def bare_of(markup):
    s = re.sub(r"\{([^|]*)\|[^}]*\}", r"\1", markup)
    return re.sub(r"\[[^\]]*\]", "", s)


def read_transcript(path):
    title = sub = None
    pages, credits, mode, cur = [], [], None, None
    for line in open(path, encoding="utf-8").read().splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        if line.startswith("title:"):
            title = line[6:].strip(); continue
        if line.startswith("subtitle:"):
            sub = line[9:].strip(); continue
        if line.strip() == "---":
            cur = []; pages.append(cur); mode = "page"; continue
        if line.strip() == "credits:":
            mode = "credits"; continue
        if mode == "credits":
            credits.append(html.escape(line))
        elif cur is not None:
            cur.append(mk(line))
    if not title:
        raise ValueError(f"{path}: missing 'title:' line")
    return dict(title_html=mk(title), title=bare_of(title), byline=[mk(sub)] if sub else [],
                pages=[p for p in pages if p], credits=credits, warnings=[])


# ================================================================ book assembly from a PDF
def extract_pages(doc):
    gm = build_gid_maps(doc)
    report = dict(orphan_ruby=[], kanji_no_ruby=[])
    pages = []
    for pno, page in enumerate(doc):
        chars = page_chars(page, gm)
        if not chars:
            pages.append(("empty", []))
            continue
        paras = build_page(group_lines(chars), report, pno)
        pages.append((classify_page([p["bare"] for p in paras]), paras))
    return pages, report


def book_from_pdf(doc, fix):
    pages, report = extract_pages(doc)
    drop = DEFAULT_DROP | set(fix.get("drop", []))
    warnings = []
    p0 = pages[0][1] if pages else []
    if p0:
        title_para = max(p0, key=lambda p: p["size"])
        title_html, title = title_para["html"], title_para["bare"]
        byline = [p["html"] for p in p0 if p is not title_para and p["bare"].strip() not in drop]
    else:
        title_html = title = ""
        byline = []
    if "title" in fix:
        title_html, title = mk(fix["title"]), bare_of(fix["title"])
    story, credits, story_chars, in_credits = [], [], 0, False
    story_pnos, text_pnos = [], []
    last_text = max((i for i, (k, p) in enumerate(pages) if p), default=0)
    for pno, (kind, paras) in enumerate(pages):
        if pno == 0 or kind in ("rules", "license"):
            continue
        story_pnos.append(pno)
        if paras:
            text_pnos.append(pno)
        if kind == "empty" and pno < last_text and not in_credits:
            warnings.append(f"page {pno}: no text (a picture-only page, or words drawn as pictures)")
        paras = [p for p in paras if p["bare"].strip() not in drop]
        if not in_credits:
            cut = None
            for i, p in enumerate(paras):
                if CREDIT_START.search(p["bare"]):
                    cut = i
                    # the book title is often repeated just above the colophon
                    if i > 0 and len(paras[i - 1]["bare"]) <= 14 and paras[i - 1]["size"] > p["size"]:
                        cut = i - 1
                    break
            if cut is not None:
                in_credits = True
                rest = paras[cut:]
                if rest and len(rest) > 1 and rest[0]["size"] > rest[1]["size"] and len(rest[0]["bare"]) <= 14:
                    rest = rest[1:]
                for p in rest:
                    credits += [html.escape(r) for r in p["bare"].split("\n") if r.strip()]
                paras = paras[:cut]
            story_chars += sum(len(p["bare"]) for p in paras)
            htmls = [p["html"] for p in paras]
        else:
            credits += [html.escape(r) for p in paras for r in p["bare"].split("\n") if r.strip()]
            htmls = []
        for extra in fix.get("append", {}).get(str(pno), []):
            htmls.append(mk(extra))
        if htmls:
            story.append(htmls)
    orphans = [(p, t) for p, t in report["orphan_ruby"] if p in story_pnos]
    if orphans:
        warnings.append("furigana with no text under it: " + ", ".join(f"p{p} {t}" for p, t in orphans))
    plain = re.sub(r"<ruby>.*?</ruby>", "", "".join(h for pg in story for h in pg))
    nr = sorted({c for c in plain if is_kanji(c)})
    if nr:
        warnings.append(f"kanji printed without furigana in the PDF (left as is): {''.join(nr)}")
    title = title.replace("\n", "").strip()
    return dict(title_html=title_html, title=title, byline=byline, pages=story,
                credits=credits, warnings=warnings, story_chars=story_chars,
                text_share=len(text_pnos) / max(1, len(story_pnos)))


# ================================================================ EPUB writer
def xhtml(title, body):
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE html>
<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" xml:lang="ja" lang="ja">
<head><meta charset="UTF-8"/><title>{html.escape(title)}</title><link rel="stylesheet" type="text/css" href="style.css"/></head>
<body>
{body}
</body>
</html>
"""


def write_epub(path, book):
    title = book["title"] or os.path.basename(path)
    uid = "urn:uuid:" + str(uuid.uuid5(uuid.NAMESPACE_URL, "tadoku-personal:" + title))
    body = [f"<h1>{book['title_html']}</h1>"] + [f'<p class="byline">{b}</p>' for b in book["byline"]]
    for k, paras in enumerate(book["pages"]):
        if k:
            body.append('<hr class="pg"/>')
        body += [f"<p>{p}</p>" for p in paras]
    body.append('<div class="credits">' + "".join(f"<p>{c}</p>" for c in book["credits"] + [html.escape(LICENSE)]) + "</div>")
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    opf = f"""<?xml version="1.0" encoding="UTF-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="bookid" xml:lang="ja">
<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
<dc:identifier id="bookid">{uid}</dc:identifier>
<dc:title>{html.escape(title)}</dc:title>
<dc:language>ja</dc:language>
<dc:creator>NPO多言語多読</dc:creator>
<dc:publisher>NPO多言語多読 (tadoku.org)</dc:publisher>
<dc:rights>CC BY-NC-ND 4.0, NPO多言語多読. Text-only personal reading copy; not for redistribution.</dc:rights>
<meta property="dcterms:modified">{now}</meta>
</metadata>
<manifest>
<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>
<item id="css" href="style.css" media-type="text/css"/>
<item id="text" href="text.xhtml" media-type="application/xhtml+xml"/>
</manifest>
<spine><itemref idref="text"/></spine>
</package>
"""
    nav = xhtml(title, f'<nav epub:type="toc" id="toc"><h1>目次</h1><ol><li><a href="text.xhtml">{html.escape(title)}</a></li></ol></nav>')
    container = ('<?xml version="1.0" encoding="UTF-8"?>\n<container version="1.0" '
                 'xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles>'
                 '<rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>'
                 '</rootfiles></container>\n')
    with zipfile.ZipFile(path, "w") as z:
        z.writestr(zipfile.ZipInfo("mimetype"), "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        for n, d in [("META-INF/container.xml", container), ("OEBPS/content.opf", opf),
                     ("OEBPS/nav.xhtml", nav), ("OEBPS/style.css", CSS),
                     ("OEBPS/text.xhtml", xhtml(title, "\n".join(body)))]:
            z.writestr(n, d, compress_type=zipfile.ZIP_DEFLATED)


# ================================================================ needs-reading output
def write_needs_reading(doc, slug, outdir, title_guess):
    d = os.path.join(outdir, "_needs-reading", slug)
    os.makedirs(d, exist_ok=True)
    n = 0
    for pno, page in enumerate(doc):
        page.get_pixmap(dpi=150).save(os.path.join(d, f"p{pno:02d}.png"))
        n += 1
    tpl = os.path.join(d, f"{slug}.txt")
    if not os.path.exists(tpl):
        with open(tpl, "w", encoding="utf-8") as f:
            f.write(f"title: {title_guess}\n")
            for pno in range(1, n):
                f.write(f"---\n# p{pno:02d}.png: type this page's text below (lines starting with # are ignored)\n")
            f.write("credits:\n")
    return d


# ================================================================ main
def slug_of(path):
    stem = os.path.splitext(os.path.basename(path))[0]
    if re.fullmatch(r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}", stem):
        return stem  # a UUID file name, not a Tadoku name
    m = re.search(r"(?:^|-)[a-z]\d{3,5}[a-z]?-(.+?)(?:-v\d.*)?$", stem)
    return m.group(1) if m else stem


def safe_name(s):
    s = re.sub(r'[\\/:*?"<>|？！!…･・、。\n]+', "", s).replace("　", " ")
    return re.sub(r"\s+", " ", s).strip()


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("input_dir")
    ap.add_argument("output_dir")
    ap.add_argument("--fixes", help="JSON file of per-book fixes (see top of this file)")
    ap.add_argument("--transcripts", help="folder of <slug>.txt transcripts for picture-text books")
    a = ap.parse_args()
    os.makedirs(a.output_dir, exist_ok=True)
    fixes = json.load(open(a.fixes, encoding="utf-8")) if a.fixes else {}
    if TTFont is None:
        print("note: fontTools is not installed; books with undecodable fonts will be flagged", file=sys.stderr)
    pdfs = sorted(glob.glob(os.path.join(a.input_dir, "*.pdf")) + glob.glob(os.path.join(a.input_dir, "*.PDF")))
    lines, built, flagged = [], 0, 0
    for pdf in pdfs:
        slug = slug_of(pdf)
        tr = os.path.join(a.transcripts, slug + ".txt") if a.transcripts else None
        try:
            if tr and os.path.exists(tr):
                book, src = read_transcript(tr), "transcript"
            else:
                doc = pymupdf.open(pdf)
                book, src = book_from_pdf(doc, fixes.get(slug, {})), "PDF text"
                if book["story_chars"] < MIN_STORY_CHARS or book["text_share"] < MIN_TEXT_PAGES:
                    d = write_needs_reading(doc, slug, a.output_dir, book["title"])
                    lines.append(f"NEEDS READING BY EYE  {slug}: the story text is pictures, not PDF text "
                                 f"(text on {book['text_share']:.0%} of story pages). Page images and a template: {d}")
                    flagged += 1
                    continue
            fn = f"{slug} {safe_name(book['title'])}.epub".strip()
            write_epub(os.path.join(a.output_dir, fn), book)
            built += 1
            lines.append(f"OK  {slug} -> {fn}  (from {src}, {sum(len(p) for p in book['pages'])} lines)")
            lines += [f"      check: {w}" for w in book["warnings"]]
        except Exception as e:
            flagged += 1
            lines.append(f"FAILED  {slug}: {type(e).__name__}: {e}")
    summary = f"{built} EPUBs written, {flagged} need attention, from {len(pdfs)} PDFs."
    report = "\n".join(lines + ["", summary]) + "\n"
    open(os.path.join(a.output_dir, "report.txt"), "w", encoding="utf-8").write(report)
    print(report, end="")


if __name__ == "__main__":
    main()
