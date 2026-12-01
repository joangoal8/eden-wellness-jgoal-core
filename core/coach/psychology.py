"""
The coach's psychology knowledge tools: the competency map and source register of EDEN's psychology context
package (core.content.knowledge). The package's prompt asks the agent to retrieve the modules it needs rather
than load the whole corpus, so it reads them through these tools instead of the system prompt.

They read no personal data, so they are the same for every person and turn.
"""
from core.coach.tools import CoachTool, NoInput, _enum_input, _object
from core.content import knowledge

SOURCE_FIELDS = ("organization_or_citation", "title", "publication_year", "source_type", "url", "review_note", "production_status")

# The package's "Module activation criterion", for every domain while no module is approved
NOT_ENABLED = (
    "No module of this package is enabled: there are no approved activity cards and every source is reference_only. "
    "Use this domain to interpret and to recognize when human care is needed, not to deliver an exercise or treatment."
)


def build_psychology_tools() -> list[CoachTool]:
    domains, sources = knowledge.domains(), knowledge.sources()

    list_psychology_domains = CoachTool(
        name="list_psychology_domains",
        description=(
            "Lists the 30 domains of Eden's psychology competency map (K01-K30): what each covers and how it may be used "
            "(F foundations for interpretation, W well-being support, H recognizing boundaries and facilitating human care). "
            "Call it when a conversation turns to feelings, relationships, habits, meaning, safety or mental health, to "
            "choose the domains worth reading with get_psychology_domain. It also reports the knowledge release status."
        ),
        input_schema=_object({}),
        input_model=NoInput,
        execute=lambda args: {
            "release": knowledge.release(),
            "uses": knowledge.USES,
            "domains": [{"id": d["id"], "domain": d["domain"], "use": d["use"]} for d in domains.values()],
        },
    )

    def read_domain(args: dict) -> dict:
        domain = domains[args["domain_id"]]
        return {
            **domain,
            "sources": [
                {"id": source_id, **{field: sources[source_id][field] for field in SOURCE_FIELDS}}
                for source_id in domain["sourceIds"]
            ],
            "activation": NOT_ENABLED,
        }

    get_psychology_domain = CoachTool(
        name="get_psychology_domain",
        description=(
            "Returns one domain of Eden's psychology competency map: the knowledge it covers, the competency expected of "
            "Eden and its limits, how it may be used, and its candidate references with their review status. Read the "
            "domain before relying on it in a conversation, and stay within its competency and limits. The references "
            "are candidates pending clinical review: name them as background, never as approved recommendations."
        ),
        input_schema=_object({"domain_id": {"type": "string", "enum": list(domains)}}),
        input_model=_enum_input("domain_id", tuple(domains)),
        execute=read_domain,
    )

    return [list_psychology_domains, get_psychology_domain]
