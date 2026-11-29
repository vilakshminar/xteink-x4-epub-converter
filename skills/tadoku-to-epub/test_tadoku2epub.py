"""Regression checks for tadoku2epub.  Run: python -I test_tadoku2epub.py"""
import os, sys
import pymupdf

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tadoku2epub as t


def page_html(base, ruby, ruby_x):
    """One page: `base` at 14pt, `ruby` at 7pt starting at ruby_x, right above it."""
    doc = pymupdf.open()
    page = doc.new_page(width=300, height=200)
    page.insert_text((50, 100), base, fontname="japan", fontsize=14)
    page.insert_text((ruby_x, 84), ruby, fontname="japan", fontsize=7)
    pages, _ = t.extract_pages(doc)
    return "".join(p["html"] for p in pages[0][1])


def test_wave_dash_inside_katakana_word():
    # ruby ふぁ～あ centred over ファ～ア must become one ruby, not split at ～
    html = page_html("ファ～ア", "ふぁ～あ", 50 + (56 - 28) / 2)
    assert html == "<ruby>ファ～ア<rt>ふぁ～あ</rt></ruby>", html


def test_wave_dash_after_kanji_stays_outside_ruby():
    # a 5-kana reading centred over one kanji is wide enough to reach the ～ after it
    html = page_html("承～", "うけたまわ", 57 - 35 / 2)
    assert html == "<ruby>承<rt>うけたまわ</rt></ruby>～", html


if __name__ == "__main__":
    test_wave_dash_inside_katakana_word()
    test_wave_dash_after_kanji_stays_outside_ruby()
    print("ok")
