from newspaper_fixtures import sample_issue_dict
from newspaper_html import render_chapters
from newspaper_schema import parse_issue


def _chapters_by_filename(issue):
    return {file_name: body for _, file_name, body in render_chapters(issue)}


def test_seven_chapters_one_per_desk():
    issue = parse_issue(sample_issue_dict())
    chapters = render_chapters(issue)
    assert [file_name for _, file_name, _ in chapters] == [
        "page-one.xhtml",
        "briefing.xhtml",
        "research.xhtml",
        "wildcard.xhtml",
        "signals.xhtml",
        "for-shirin.xhtml",
        "sources.xhtml",
    ]


def test_page_one_contains_lead_and_index():
    issue = parse_issue(sample_issue_dict())
    body = _chapters_by_filename(issue)["page-one.xhtml"]
    assert "The agent escaped the test." in body
    assert "Page-one index" in body
    assert "The Research Desk" in body  # index entry label


def test_research_desk_preserves_all_direct_links():
    issue = parse_issue(sample_issue_dict())
    body = _chapters_by_filename(issue)["research.xhtml"]
    for url in [
        "https://arxiv.org/abs/2607.19321",
        "https://arxiv.org/pdf/2607.19321",
        "https://doi.org/10.1126/scirobotics.aed6267",
    ]:
        assert f'href="{url}"' in body


def test_research_desk_shows_status_and_methods_result_limitation():
    issue = parse_issue(sample_issue_dict())
    body = _chapters_by_filename(issue)["research.xhtml"]
    assert "preprint" in body
    assert "peer reviewed" in body
    assert "Limitation:" in body
    # methods/result prose from the fixture must be present verbatim (escaped)
    assert "long-horizon AI R&amp;D environments" in body
    assert "1,000 successes in 1,000 evaluated episodes" in body


def test_wildcard_desk_uses_custom_desk_name_as_chapter_title():
    issue = parse_issue(sample_issue_dict())
    title = next(title for title, file_name, _ in render_chapters(issue) if file_name == "wildcard.xhtml")
    assert title == "The Wednesday Desk"
    body = _chapters_by_filename(issue)["wildcard.xhtml"]
    assert "<h1>The Wednesday Desk</h1>" in body


def test_source_ledger_chapter_lists_every_ledger_link():
    issue = parse_issue(sample_issue_dict())
    body = _chapters_by_filename(issue)["sources.xhtml"]
    for link in issue.source_ledger:
        assert f'href="{link.url}"' in body


def test_for_shirin_chapter_includes_from_hermys_desk_section():
    issue = parse_issue(sample_issue_dict())
    body = _chapters_by_filename(issue)["for-shirin.xhtml"]
    assert "For Shirin" in body
    assert "From Hermy" in body
    assert "idea worth stealing" in body.lower() or "Idea worth stealing" in body


def test_untrusted_text_cannot_inject_html_into_any_chapter():
    data = sample_issue_dict()
    injected = "<img src=x onerror=alert(1)>"
    data["briefing"]["stories"][0]["paragraphs"][0] = injected
    issue = parse_issue(data)
    body = _chapters_by_filename(issue)["briefing.xhtml"]
    assert "<img" not in body
    assert "&lt;img" in body
