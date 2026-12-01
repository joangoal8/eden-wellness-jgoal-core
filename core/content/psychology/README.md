# EDEN: psychological knowledge and context engineering

Version 1.0.0, November 30, 2026. English edition.

A design package for building and reviewing a psychological well-being agent integrated with journaling and planning. It is not a deployed agent, validated therapy, trained model, certification, or emergency service.

## Contents

- `prompts/01_system_prompt.md`: the support agent's persistent instructions.
- `prompts/02_knowledge_updater.md`: autonomous research with staging-only write access.
- `prompts/03_clinical_review_support.md`: support for a human reviewer, without approval authority.
- `knowledge/competency_map.md`: 30 domains and operating boundaries.
- `knowledge/source_manifest.json`: 34 selected references and access limitations.
- `schemas/`: five contracts covering evidence, context, memory, activities, and responses.
- `evaluation/scenarios.jsonl`: synthetic scenarios and review criteria; not clinical test results.
- `config.json`: proposed permissions, updates, and publication gates.
- `IMPLEMENTATION.md`: architecture and evaluation decisions.

## How to use this package

1. Appoint a clinical lead and define purpose, markets, languages, and the initial adult population.
2. Review original sources, licenses, and claims. The included register is not an approved clinical knowledge base; its entries are candidate references.
3. Turn specific activities into approved cards. Do not enable an entire therapeutic school simply by naming it in the prompt.
4. Integrate storage, permissions, retrieval, validators, and actual tools. Capability names in `config.json` are proposed contracts.
5. Run and expand the evaluation scenarios with independent review, including repeated responses and cultural variations.
6. Publish only a release with documented scope and review. Revalidate when the model, prompt, retrieval, tools, or content change.

The proposed autonomous update process discovers and prepares changes; promoting clinical content into production requires human review. These files do not activate scheduled tasks or connections to journals.

## English-edition notes

Technical keys, identifiers, source URLs, version dates, and proposed locale codes are preserved. The Catalan-language evaluation fixture is intentionally retained, with an English translation added, so the test can still assess language adaptation. The report's schema count is corrected to five, matching the five schema files present in the original package. The original research cutoff and access limitations remain unchanged; this translation is not a new evidence update.
