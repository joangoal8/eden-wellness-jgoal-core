"""
EDEN's psychology context package in core/content/psychology, and the coach's tools that read it.
"""
import hashlib
import json

import pytest

from core.coach.agent import run_tool
from core.coach.psychology import NOT_ENABLED, build_psychology_tools
from core.content import knowledge


def test_the_package_is_the_delivered_release():
    """Edited only by replacing the whole release: its own checksums cover every file."""
    checksums = json.loads((knowledge.PSYCHOLOGY_DIR / "checksums.json").read_text())
    files = {
        path.relative_to(knowledge.PSYCHOLOGY_DIR).as_posix()
        for path in knowledge.PSYCHOLOGY_DIR.rglob("*")
        if path.is_file()
    }
    assert files == set(checksums) | {"checksums.json"}
    for name, digest in checksums.items():
        assert hashlib.sha256((knowledge.PSYCHOLOGY_DIR / name).read_bytes()).hexdigest() == digest, name


def test_reads_every_domain_and_source():
    domains, sources = knowledge.domains(), knowledge.sources()
    assert list(domains) == [f"K{n:02d}" for n in range(1, 31)]
    assert list(sources) == [f"S{n:02d}" for n in range(1, 35)]
    assert all(set(domain["use"]) <= set("FWH/ limited") for domain in domains.values())
    assert {source_id for domain in domains.values() for source_id in domain["sourceIds"]} <= set(sources)


def test_parses_the_use_column():
    domains = knowledge.domains()
    assert domains["K04"]["domain"].startswith("Motivation and habits:")
    assert (domains["K04"]["use"], domains["K04"]["sourceIds"]) == ("W", ["S33", "S34"])
    assert domains["K04"]["note"] == "Design models, not evidence of EDEN's efficacy."
    assert (domains["K23"]["use"], domains["K23"]["note"]) == ("H/limited W", "")
    assert domains["K12"]["sourceIds"] == []


def test_nothing_in_the_release_is_approved():
    assert knowledge.release() == {
        "version": "1.0.0",
        "status": "design_pending_clinical_review",
        "knowledgeRelease": None,
        "clinicalTreatmentEnabled": False,
        "approvedActivities": [],
    }
    assert {source["production_status"] for source in knowledge.sources().values()} == {"reference_only"}


@pytest.fixture
def tools():
    return {tool.name: tool for tool in build_psychology_tools()}


def test_lists_the_domains_with_the_release_status(tools):
    content, is_error = run_tool(tools["list_psychology_domains"], "list_psychology_domains", {})
    result = json.loads(content)
    assert not is_error
    assert result["release"]["status"] == "design_pending_clinical_review"
    assert len(result["domains"]) == 30
    assert result["domains"][24] == {"id": "K25", "domain": knowledge.domains()["K25"]["domain"], "use": "H"}


def test_reads_one_domain_with_its_sources_and_limits(tools):
    content, is_error = run_tool(tools["get_psychology_domain"], "get_psychology_domain", {"domain_id": "K23"})
    result = json.loads(content)
    assert not is_error
    assert "do not force details" in result["competency"]
    assert [source["id"] for source in result["sources"]] == ["S10"]
    assert result["sources"][0]["production_status"] == "reference_only"
    assert result["activation"] == NOT_ENABLED


def test_rejects_an_unknown_domain(tools):
    content, is_error = run_tool(tools["get_psychology_domain"], "get_psychology_domain", {"domain_id": "K99"})
    assert is_error and content.startswith("Invalid input")
