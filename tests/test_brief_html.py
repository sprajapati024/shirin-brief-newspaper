from pathlib import Path

import pytest

from brief_html import extract_content

FIXTURES = Path(__file__).parent / "fixtures"


def read_fixture(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_title_comes_from_title_tag():
    result = extract_content(read_fixture("2026-07-22.html"))
    assert result.title == "Morning Brief — Wednesday July 22 2026"


def test_falls_back_to_body_when_no_main_or_article():
    result = extract_content(read_fixture("body_fallback.html"))
    assert result.source == "body"
    assert "Only A Body Tag Here" in result.body_html
    assert "No main or article wrapper exists" in result.body_html


def test_prefers_article_over_body():
    result = extract_content(read_fixture("article_wrapper.html"))
    assert result.source == "article"
    assert "Article Title" in result.body_html
    assert "Site nav, must be dropped" not in result.body_html
    assert "Footer, must be dropped" not in result.body_html


def test_prefers_main_over_article_and_body():
    html = """
    <html><head><title>T</title></head><body>
      <article><h1>Wrong container</h1></article>
      <main><h1>Right container</h1></main>
    </body></html>
    """
    result = extract_content(html)
    assert result.source == "main"
    assert "Right container" in result.body_html
    assert "Wrong container" not in result.body_html


def test_strips_script_style_nav_footer_form_button_everywhere():
    result = extract_content(read_fixture("edge_cases.html"))
    assert "should be removed" not in result.body_html
    assert "should also be removed" not in result.body_html
    assert "color: red" not in result.body_html
    assert "Nav link should be gone" not in result.body_html
    assert "Footer chrome should be removed entirely" not in result.body_html
    assert "Subscribe" not in result.body_html
    assert "A stray button" not in result.body_html
    assert "<form" not in result.body_html
    assert "<button" not in result.body_html
    assert "<script" not in result.body_html
    assert "<style" not in result.body_html
    assert "<nav" not in result.body_html
    assert "<footer" not in result.body_html


def test_strips_unsafe_attributes():
    result = extract_content(read_fixture("edge_cases.html"))
    assert "onclick" not in result.body_html
    assert "style=" not in result.body_html
    assert "<h1>Main Title</h1>" in result.body_html


def test_keeps_only_http_https_link_schemes():
    result = extract_content(read_fixture("edge_cases.html"))
    assert 'href="https://example.com/article"' in result.body_html
    assert 'href="http://example.com/plain-http"' in result.body_html
    # unsafe/non-http schemes: href attribute must be gone, but link text stays
    assert "javascript:" not in result.body_html
    assert "mailto:" not in result.body_html
    assert "javascript link" in result.body_html
    assert "mailto link" in result.body_html


def test_preserves_headings_paragraphs_lists_blockquotes():
    result = extract_content(read_fixture("edge_cases.html"))
    assert "<h1>" in result.body_html
    assert "<h2>" in result.body_html
    assert "<p" in result.body_html
    assert "<blockquote>" in result.body_html
    assert "A quoted remark worth preserving verbatim." in result.body_html
    assert "<ul>" in result.body_html and "<li>First bullet</li>" in result.body_html
    assert "<ol>" in result.body_html and "<li>Step one</li>" in result.body_html


def test_real_brief_preserves_section_links_and_takes():
    result = extract_content(read_fixture("2026-07-22.html"))
    assert result.source == "body"
    assert "Reliability Is Becoming the Real AI Product" in result.body_html
    assert 'href="https://arxiv.org/abs/2607.19345"' in result.body_html
    assert "Copy Less, Ground More" in result.body_html
    assert "My take" not in result.body_html  # not injected; original text only
    assert "Take:" in result.body_html


def test_missing_title_tag_falls_back_to_first_heading():
    html = "<html><body><main><h1>Fallback Heading</h1><p>x</p></main></body></html>"
    result = extract_content(html)
    assert result.title == "Fallback Heading"


def test_no_title_or_heading_falls_back_to_default():
    html = "<html><body><main><p>just text</p></main></body></html>"
    result = extract_content(html)
    assert result.title == "Morning Brief"
