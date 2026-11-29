# tadoku2epub

Turns a folder of [Tadoku](https://tadoku.org) graded-reader PDFs into text-only EPUB3
books with real furigana (`<ruby>`), no pictures, big gothic text and a reflowable
layout, so the e-reader's own font-size setting still works. Made for the Xteink X4 Pro
(sideloaded through Calibre), but the EPUBs are plain EPUB3 and open anywhere.

The Claude Code skill in this folder (`SKILL.md`) runs the whole loop for you. To run the
converter by hand:

## Setup (once)

    python3 -m venv ~/.cache/tadoku2epub/venv
    ~/.cache/tadoku2epub/venv/bin/python -m pip install -r skills/tadoku-to-epub/requirements.txt

`pymupdf` reads the PDFs. `fonttools` is needed for some books whose embedded fonts
have an empty Unicode table; without it those books come out empty and are flagged.

## Run

    ~/.cache/tadoku2epub/venv/bin/python -I skills/tadoku-to-epub/tadoku2epub.py ~/Tadoku/pdfs ~/Tadoku/epub

Options:

* `--fixes FILE.json` per-book corrections (format: `examples/fixes.example.json`).
* `--transcripts DIR` hand-typed text for picture-text books, one `<slug>.txt` per book
  (format: `examples/transcript.example.txt`).

The slug is taken from the usual Tadoku file name (`f0080e-akai-v5.pdf` → `akai`).
Rerunning is safe: it overwrites the EPUBs and the report.

Or, in Claude Code inside this repo, ask "convert my Tadoku folder ~/Tadoku/pdfs" and the
skill does the whole loop below for you.

## What it does

* Reads every glyph with PyMuPDF, decodes fonts with empty ToUnicode through the
  font's own cmap, and drops glyphs drawn twice (outline and shadow effects).
* Finds furigana by geometry: a small all-kana line just above a larger line becomes
  `<ruby>` on the kanji (or katakana, Latin or digit word) it sits over.
* Keeps the title, byline and story pages, moves the colophon to a credits block,
  skips the "how to read Tadoku" and licence pages, and keeps the CC licence line.
* Styling: sans-serif, body 150%, weight 500, line height 2.1, furigana at 0.5em,
  about 13 characters per line on the X4 Pro. Edit `CSS` at the top of the script.

## Read report.txt after every run

* `OK` built from the PDF's own text. Compare with the PDF once.
* `check:` furigana with no text under it, kanji the PDF printed without furigana, or
  story pages with no text (often a word drawn as a picture). Add missing words with
  `--fixes`.
* `NEEDS READING BY EYE` the story is drawn as pictures (under 60% of story pages carry
  PDF text). Page images and a transcript template are in
  `OUTPUT/_needs-reading/<slug>/`. Type the text with the readings exactly as printed,
  save it as `<slug>.txt` in a transcripts folder, and rerun with `--transcripts`.
* `FAILED` the error says why.

Some Tadoku books are wordless picture books; they have nothing to convert.

## Licence and personal use

The script is Apache 2.0 like the rest of this repo. Tadoku books are
CC BY-NC-ND 4.0 (NPO多言語多読). The EPUBs you make are personal reading copies: don't
share or publish them, and don't commit PDFs, EPUBs, transcripts or fixes that contain
story text to this repo. `.gitignore` keeps the usual folders out.
