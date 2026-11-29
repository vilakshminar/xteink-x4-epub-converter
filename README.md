# xteink-x4-epub-converter

Tools for turning books into EPUBs that read well on the Xteink X4 Pro.

## Tadoku PDFs → furigana EPUBs, with Claude Code

Converts a folder of Tadoku graded-reader PDFs into reflowable, text-only EPUB3 books
that keep the furigana as real ruby, in big gothic text.

Clone this repo, open Claude Code in it, and ask:

    convert my Tadoku folder ~/Downloads/tadoku

The [`tadoku-to-epub`](skills/tadoku-to-epub/SKILL.md) skill sets up Python packages on
the first run, converts every book it can, types up the books whose text is drawn as
pictures from the page images, fixes words drawn as pictures, and tells you what it
built and what needs a human look. The EPUBs go to `~/Downloads/tadoku-epub` unless you
name another folder. You can also call it directly: `/tadoku-to-epub PDF_FOLDER OUTPUT_FOLDER`.

To use it from any folder instead of only inside this repo, install it as a plugin:

    /plugin install xteink-x4-epub-converter --marketplace vilakshminar/xteink-x4-epub-converter

or, on older Claude Code, `/plugin marketplace add vilakshminar/xteink-x4-epub-converter`
then `/plugin install xteink-x4-epub-converter@xteink-x4-epub-converter`.

The converter also runs on its own; see
[skills/tadoku-to-epub/README.md](skills/tadoku-to-epub/README.md).

Converted books are for personal use only. Tadoku books are CC BY-NC-ND 4.0
(NPO多言語多読, tadoku.org); don't share the EPUBs or commit book files here.
