import pytest

from newspaper_markup import UnsafeUrlError, render_inline, render_link, render_paragraphs, validate_url


def test_plain_text_is_escaped():
    assert render_inline("<script>alert(1)</script>") == "&lt;script&gt;alert(1)&lt;/script&gt;"


def test_ampersand_is_escaped():
    assert render_inline("AI R&D") == "AI R&amp;D"


def test_bold_emphasis_is_rendered():
    assert render_inline("**bold**") == "<b>bold</b>"


def test_star_italic_emphasis_is_rendered():
    assert render_inline("*italic*") == "<i>italic</i>"


def test_underscore_italic_emphasis_is_rendered():
    assert render_inline("_italic_") == "<i>italic</i>"


def test_emphasis_markers_do_not_reopen_escaped_html_tags():
    # An attacker can't smuggle a real tag through by hiding it between
    # emphasis markers -- escaping runs first, so '<' is already '&lt;'.
    out = render_inline("**<img src=x onerror=alert(1)>**")
    assert "<img" not in out
    assert out == "<b>&lt;img src=x onerror=alert(1)&gt;</b>"


def test_raw_html_tag_without_emphasis_markers_is_inert():
    out = render_inline("<b onclick=alert(1)>click me</b>")
    assert "onclick" in out  # present, but...
    assert "<b onclick" not in out  # ...never as a live tag
    assert out.startswith("&lt;b")


def test_quotes_are_escaped_for_attribute_safety():
    out = render_inline('He said "hello"')
    assert "&quot;" in out
    assert '"hello"' not in out


def test_render_paragraphs_wraps_each_item_and_escapes():
    html = render_paragraphs(["one", "<b>two</b>"])
    assert html == "<p>one</p>\n<p>&lt;b&gt;two&lt;/b&gt;</p>"


def test_render_paragraphs_with_css_class():
    html = render_paragraphs(["one"], css_class="lead")
    assert html == '<p class="lead">one</p>'


@pytest.mark.parametrize("scheme", ["javascript:alert(1)", "data:text/html,<script>1</script>", "ftp://x", "file:///etc/passwd"])
def test_validate_url_rejects_non_http_schemes(scheme):
    with pytest.raises(UnsafeUrlError):
        validate_url(scheme)


@pytest.mark.parametrize("url", ["https://arxiv.org/abs/2607.19321", "http://example.com/x"])
def test_validate_url_accepts_http_and_https(url):
    assert validate_url(url) == url


def test_render_link_preserves_url_verbatim_in_href():
    html = render_link("READ THE PAPER", "https://arxiv.org/abs/2607.19321?x=1&y=2")
    assert 'href="https://arxiv.org/abs/2607.19321?x=1&amp;y=2"' in html
    assert ">READ THE PAPER<" in html


def test_render_link_escapes_label():
    html = render_link("<script>x</script>", "https://example.com")
    assert "<script>" not in html
    assert "&lt;script&gt;" in html
