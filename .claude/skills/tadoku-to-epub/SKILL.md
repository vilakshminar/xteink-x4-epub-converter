---
name: tadoku-to-epub
description: Convert a folder of Tadoku graded-reader PDFs (tadoku.org, NPO多言語多読) into reflowable EPUB3 books that keep the furigana as ruby, sized for the Xteink X4 Pro. Use when the user says things like "convert my Tadoku folder ~/Downloads/tadoku", "turn these Tadoku PDFs into EPUBs", "make furigana EPUBs from these Japanese graded readers", or asks to rerun or fix that conversion. Handles setup (Python venv with pymupdf and fonttools) on macOS and Linux.
argument-hint: PDF_FOLDER [OUTPUT_FOLDER]
---

# Tadoku PDFs to furigana EPUBs (in-repo entry point)

This repo keeps the skill at `skills/tadoku-to-epub/` so it also works as a plugin.
Read `skills/tadoku-to-epub/SKILL.md` at the root of this repo and follow it exactly,
with `SKILL_DIR` set to that `skills/tadoku-to-epub` folder (absolute path) and the same
arguments: `$ARGUMENTS`.
