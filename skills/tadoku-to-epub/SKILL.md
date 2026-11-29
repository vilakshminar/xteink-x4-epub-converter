---
name: tadoku-to-epub
description: Convert a folder of Tadoku graded-reader PDFs (tadoku.org, NPO多言語多読) into reflowable EPUB3 books that keep the furigana as ruby, sized for the Xteink X4 Pro. Use when the user says things like "convert my Tadoku folder ~/Downloads/tadoku", "turn these Tadoku PDFs into EPUBs", "make furigana EPUBs from these Japanese graded readers", or asks to rerun or fix that conversion. Handles setup (Python venv with pymupdf and fonttools) on macOS and Linux.
argument-hint: PDF_FOLDER [OUTPUT_FOLDER]
---

# Tadoku PDFs to furigana EPUBs

Arguments: `$ARGUMENTS`. The first is the folder of PDFs (it may also be given in the
user's words, such as "my Tadoku folder ~/Downloads/tadoku"). The second is the output
folder; if it is missing, use `<PDF_FOLDER>-epub` next to the PDF folder. Ask only if no
PDF folder was given at all. Expand `~` yourself and quote paths: folder names may have
spaces or Japanese characters.

`SKILL_DIR` is the directory this SKILL.md is in (Claude Code shows it as the skill's base
directory). The converter is `SKILL_DIR/tadoku2epub.py`; its docstring documents the
transcript and fixes formats, so read it before writing either.

Folders for one run, never inside the skill or this repo:

* `OUT` the output folder.
* `WORK` = `OUT/_work`, holding `transcripts/` and `fixes.json` for this collection.
  If they exist from an earlier run, reuse and extend them; never overwrite a transcript
  without reading it first.

## 1. Set up (first run only)

1. Find Python 3.9 or newer: `python3 --version`. On a Mac without it, stop and tell the
   user to run `xcode-select --install` (or `brew install python`) themselves, then try
   again. Don't install system software for them.
2. Make a private virtual environment once, at `~/.cache/tadoku2epub/venv`:

       python3 -m venv ~/.cache/tadoku2epub/venv
       ~/.cache/tadoku2epub/venv/bin/python -m pip install -r "SKILL_DIR/requirements.txt"

   Skip this if `~/.cache/tadoku2epub/venv/bin/python -c "import pymupdf, fontTools"`
   already works. These two packages are the only installs this skill makes; don't
   install anything else without asking.
3. From here on `PY` means `~/.cache/tadoku2epub/venv/bin/python -I`.

## 2. First pass

    PY "SKILL_DIR/tadoku2epub.py" "PDF_FOLDER" "OUT" \
        [--fixes "WORK/fixes.json"] [--transcripts "WORK/transcripts"]

Pass the options only when that file or folder exists. Then read `OUT/report.txt`. Each
book is `OK`, `OK` with `check:` lines, `NEEDS READING BY EYE`, or `FAILED`.

## 3. Picture-text books (NEEDS READING BY EYE)

For each, `OUT/_needs-reading/<slug>/` has `pNN.png` page renders and a template
`<slug>.txt`.

1. Open each page image with the Read tool and look closely. If the furigana is too small
   to read, render that page larger with PyMuPDF (`page.get_pixmap(dpi=300, clip=...)`)
   into the same folder and read that.
2. Fill the template: one `---` block per page, one line per printed line,
   `漢字[よみ]` for furigana on kanji and `{base|reading}` for katakana, Latin or digits.
3. Type the text and the readings **exactly as printed**. Never invent, guess or "fix" a
   reading. If the book prints a kanji without furigana, leave it without. If a reading
   is printed only once (for example in parentheses on first use), you may repeat that
   printed reading on later uses of the same word; say so in the report. If you can't
   read something, write `# UNREADABLE p05: ...` on that page and tell the user.
4. Skip the "how to read Tadoku" and licence pages. Put the colophon (作, 絵, 発行…) after
   `credits:`.
5. A wordless picture book (only names or a sign) has no story text: don't build it,
   just report it.
6. Save as `WORK/transcripts/<slug>.txt`.

## 4. Books with check lines

For each `check:` warning, render the PDF page it names to PNG with PyMuPDF, Read it, and
compare with the built book's text (`OEBPS/text.xhtml` inside the EPUB, which is a zip).

* A word, title or sound effect drawn as a picture: add it to `WORK/fixes.json`
  (`append` for a page, `title` for the title), with readings exactly as printed.
* A stray stamp or junk paragraph: add its exact text to `drop`.
* "kanji printed without furigana" is usually right; confirm on the page and leave it.

Also skim every `OK` book once against its pages for missing or doubled lines.

## 5. Rebuild and validate

Rerun step 2 with `--fixes "WORK/fixes.json" --transcripts "WORK/transcripts"`. Then, if
`epubcheck` is on PATH, run it on every EPUB and fix anything it reports. If it isn't
installed, say so and that `brew install epubcheck` adds it; don't install it yourself.

## 6. Report to the user

One line per book: built from PDF text, built from your transcript, built with fixes,
skipped (wordless), or failed, plus anything a human should look at (unreadable lines,
readings repeated from a single printed one, epubcheck problems). Say where the EPUBs
are and remind them:

* Add them to Calibre and send them to the X4 Pro, then check on the device that the
  furigana sits above the kanji. If it shows inline instead, the reader doesn't support
  ruby for that book.
* Tadoku books are CC BY-NC-ND 4.0. The EPUBs, transcripts and fixes are personal copies:
  don't share them or commit them to any repo.
