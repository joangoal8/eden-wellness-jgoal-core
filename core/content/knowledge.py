"""
Psychological knowledge for the coach: EDEN's psychology context package (v1.0.0, English edition), kept as
delivered in core/content/psychology. tests/test_psychology_knowledge.py checks the copy against the
package's own checksums.json, so edit the package by replacing it with a new release, never by hand.

The package is a design pending clinical review: every source is `reference_only` and no activity card is
approved. The coach may use it for literacy and for recognizing its limits, not as approved recommendations.
"""
import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

PSYCHOLOGY_DIR = Path(__file__).parent / "psychology"

# Column 4 of the competency map (knowledge/competency_map.md)
USES = {
    "F": "foundations for interpretation",
    "W": "well-being support using approved activities",
    "H": "recognizing boundaries and facilitating human care",
}
SOURCE_ID = re.compile(r"\bS\d{2}\b")
DOMAIN_ROW = re.compile(r"^\| (K\d{2}) \| (.+?) \| (.+?) \| (.+?) \|$")


def _read(name: str) -> str:
    return (PSYCHOLOGY_DIR / name).read_text(encoding="utf-8")


@lru_cache
def release() -> dict[str, Any]:
    """The package's own status: what it is, and that nothing in it is approved for production."""
    config = json.loads(_read("config.json"))
    return {
        "version": config["version"],
        "status": config["status"],
        "knowledgeRelease": config["knowledge_release"],
        "clinicalTreatmentEnabled": config["scope"]["clinical_treatment_enabled"],
        "approvedActivities": [],
    }


@lru_cache
def sources() -> dict[str, dict[str, Any]]:
    """The 34 candidate references of knowledge/source_manifest.json, by id."""
    return {source["id"]: source for source in json.loads(_read("knowledge/source_manifest.json"))["sources"]}


def _use(cell: str) -> tuple[str, str]:
    """"F/W. S03, S07. Note." -> ("F/W", "Note.")"""
    label, _, rest = cell.partition(". ")
    note = SOURCE_ID.sub("", rest)
    note = re.sub(r"^[\s,.]+", "", note).strip()
    return label.rstrip("."), note


@lru_cache
def domains() -> dict[str, dict[str, Any]]:
    """The 30 domains of knowledge/competency_map.md, by id (K01-K30)."""
    result = {}
    for line in _read("knowledge/competency_map.md").splitlines():
        row = DOMAIN_ROW.match(line)
        if not row:
            continue
        domain_id, domain, competency, use_cell = row.groups()
        use, note = _use(use_cell)
        result[domain_id] = {
            "id": domain_id,
            "domain": domain,
            "competency": competency,
            "use": use,
            "sourceIds": SOURCE_ID.findall(use_cell),
            "note": note,
        }
    return result


@lru_cache
def support_prompt() -> str:
    """The support agent's persistent instructions (prompts/01_system_prompt.md)."""
    return _read("prompts/01_system_prompt.md")
