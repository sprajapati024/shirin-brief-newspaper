import pytest

from newspaper_fixtures import sample_issue_dict
from newspaper_schema import NewspaperSchemaError, parse_issue


def test_sample_issue_parses_cleanly():
    issue = parse_issue(sample_issue_dict())
    assert issue.metadata.date == "2026-07-22"
    assert issue.metadata.title == "Shirin’s Brief"
    assert len(issue.research_desk.papers) == 2
    assert len(issue.briefing.stories) == 1
    assert len(issue.source_ledger) == 7


@pytest.mark.parametrize(
    "top_level_key",
    [
        "metadata",
        "cover_image",
        "page_one",
        "briefing",
        "research_desk",
        "wildcard_desk",
        "signals",
        "for_shirin",
        "from_hermys_desk",
        "source_ledger",
    ],
)
def test_missing_required_top_level_section_is_rejected(top_level_key):
    data = sample_issue_dict()
    del data[top_level_key]
    with pytest.raises(NewspaperSchemaError) as exc_info:
        parse_issue(data)
    assert top_level_key in str(exc_info.value)


def test_non_dict_issue_is_rejected():
    with pytest.raises(NewspaperSchemaError):
        parse_issue(["not", "a", "dict"])


def test_bad_date_format_is_rejected():
    data = sample_issue_dict()
    data["metadata"]["date"] = "07-22-2026"
    with pytest.raises(NewspaperSchemaError, match="YYYY-MM-DD"):
        parse_issue(data)


def test_cover_image_must_be_jpeg_filename():
    data = sample_issue_dict()
    data["cover_image"] = "2026-07-22.cover.png"
    with pytest.raises(NewspaperSchemaError, match="jpg"):
        parse_issue(data)


@pytest.mark.parametrize("traversal", ["../secrets.jpg", "/etc/passwd.jpg", "sub/dir.jpg"])
def test_cover_image_rejects_path_traversal_and_subdirs(traversal):
    data = sample_issue_dict()
    data["cover_image"] = traversal
    with pytest.raises(NewspaperSchemaError, match="bare filename"):
        parse_issue(data)


def test_research_desk_requires_exactly_two_papers():
    data = sample_issue_dict()
    data["research_desk"]["papers"].append(dict(data["research_desk"]["papers"][0]))
    with pytest.raises(NewspaperSchemaError, match="exactly 2"):
        parse_issue(data)

    data = sample_issue_dict()
    data["research_desk"]["papers"] = data["research_desk"]["papers"][:1]
    with pytest.raises(NewspaperSchemaError, match="exactly 2"):
        parse_issue(data)


def test_research_paper_status_must_be_preprint_or_peer_reviewed():
    data = sample_issue_dict()
    data["research_desk"]["papers"][0]["status"] = "vibes-based"
    with pytest.raises(NewspaperSchemaError, match="preprint"):
        parse_issue(data)


@pytest.mark.parametrize("field", ["methods", "result", "limitation", "title", "byline", "field"])
def test_research_paper_missing_required_field_is_rejected(field):
    data = sample_issue_dict()
    del data["research_desk"]["papers"][0][field]
    with pytest.raises(NewspaperSchemaError):
        parse_issue(data)


def test_research_paper_requires_at_least_one_link():
    data = sample_issue_dict()
    data["research_desk"]["papers"][0]["links"] = []
    with pytest.raises(NewspaperSchemaError):
        parse_issue(data)


def test_research_paper_link_must_be_http_or_https():
    data = sample_issue_dict()
    data["research_desk"]["papers"][0]["links"][0]["url"] = "ftp://arxiv.org/abs/2607.19321"
    with pytest.raises(NewspaperSchemaError, match="http"):
        parse_issue(data)


def test_javascript_scheme_link_is_rejected():
    data = sample_issue_dict()
    data["page_one"]["source"]["url"] = "javascript:alert(1)"
    with pytest.raises(NewspaperSchemaError, match="http"):
        parse_issue(data)


def test_source_ledger_must_include_every_cited_url():
    data = sample_issue_dict()
    data["source_ledger"].pop()
    with pytest.raises(NewspaperSchemaError, match="ledger"):
        parse_issue(data)


def test_source_ledger_requires_at_least_one_entry():
    data = sample_issue_dict()
    data["source_ledger"] = []
    with pytest.raises(NewspaperSchemaError):
        parse_issue(data)


def test_page_one_requires_at_least_one_index_entry():
    data = sample_issue_dict()
    data["page_one"]["index"] = []
    with pytest.raises(NewspaperSchemaError):
        parse_issue(data)


def test_briefing_requires_at_least_one_story():
    data = sample_issue_dict()
    data["briefing"]["stories"] = []
    with pytest.raises(NewspaperSchemaError):
        parse_issue(data)


def test_signals_requires_at_least_one_item():
    data = sample_issue_dict()
    data["signals"]["items"] = []
    with pytest.raises(NewspaperSchemaError):
        parse_issue(data)


def test_wildcard_desk_name_defaults_when_absent():
    data = sample_issue_dict()
    del data["wildcard_desk"]["desk_name"]
    issue = parse_issue(data)
    assert issue.wildcard_desk.desk_name == "The Wildcard Desk"


def test_optional_take_may_be_absent():
    data = sample_issue_dict()
    del data["page_one"]["take"]
    issue = parse_issue(data)
    assert issue.page_one.take is None


def test_wrong_type_for_paragraphs_is_rejected():
    data = sample_issue_dict()
    data["for_shirin"]["paragraphs"] = "not a list"
    with pytest.raises(NewspaperSchemaError, match="array"):
        parse_issue(data)
