# Implementing and updating EDEN's context

Design version: 1.0.0. The controls described here are proposed requirements; these files do not implement or certify them.

## 1. Define the product being built

The proposed initial scope is psychological well-being support for adults: understanding experiences, habits, relationships, and values. Clinical knowledge also helps the system recognize its boundaries and facilitate human support. Neither a role name nor a prompt turns the system into a professional psychologist.

The ambition to help everyone requires appropriate pathways and the ability to abstain. A single service cannot cover childhood, complex trauma, psychosis, eating disorders, and every language with equal competence. The initial release must explicitly define its population, markets, and activities. Each expansion requires specific evidence, adaptation, and evaluation.

The declared intended purpose, actual functions, and marketing claims matter for regulatory assessment. Calling a feature "wellness" does not, by itself, resolve its possible medical purpose. In the EU, the software's status should be reviewed against current MDCG guidance and the rest of the applicable framework. This document review does not determine EDEN's classification. [S25]

## 2. Context architecture

```mermaid
flowchart TD
  P["Versioned policies"] --> A["Support agent"]
  C["Authorized context"] --> A
  K["Approved knowledge"] --> A
  A --> V["Validation and permissions"]
  V --> U["Response and proposals"]
  R["Public-source researcher"] --> S["Evidence staging"]
  S --> H["Human clinical review"]
  H --> K
```

The researcher has no access to private context. The support agent cannot publish knowledge. The review assistant supports the professional and does not sign off on their behalf. This separation must be enforced through distinct identities, permissions, and storage, rather than verbal instructions alone. [S18, S20, S21]

### Request layers

1. **Persistent policy:** identity, scope, permissions, boundaries, and responses to safety needs.
2. **Runtime configuration:** date, language, age scope, country when needed, actual tools, and knowledge version.
3. **Authorized user state:** current goal, confirmed preferences, and relevant constraints.
4. **Minimal memory:** self-reported facts or confirmed preferences, with authorization, provenance, and expiration/correction policies.
5. **Retrieved evidence:** a small number of relevant cards approved for that purpose, population, language, and version.
6. **Approved activities:** specific instructions with conditions of use, possible discomfort, stopping criteria, and human support.
7. **Temporary content:** the message and authorized journal entries. These remain personal accounts, not corroborated clinical facts.

The exact context size should be adapted to the model and tested. An engineering starting point is to retrieve 3–8 relevant cards and a minimal summary, rather than hundreds of pages. This number is a technical proposal, not a clinical rule or a demonstrated optimum.

### Retrieval

Filter first by permissions, publication status, scope, language, and population; then rank by relevance. Combine lexical and semantic search, preserve citations and exact locations, and retrieve enough context to avoid reversing a recommendation's meaning. Vector similarity alone does not authorize an activity.

If relevant evidence is missing, expired, or suspended, the agent may provide general support within scope and acknowledge the limitation. It must not fabricate a card or take a treatment from search results and apply it immediately.

### Contracts

The included JSON schemas describe minimum fields. Format validation does not establish clinical truth, actual permissions, or evidence relevance. The backend must also verify:

- The identity and ownership of each entry associated with the authorized user.
- That journals in "save only" mode are not sent to a model.
- The status and signature of every card and activity.
- That cited sources exist in the context and support the claim.
- That proposals do not trigger external actions without valid authorization.
- That an output stays within the deployed version's scope.

Valid authorization may have been granted previously and may be reused within its scope. "Authorization required" does not mean displaying a notice on every turn; it means being able to demonstrate the basis for access or action.

## 3. Three separate forms of memory

| Memory | Contents | Rule |
|---|---|---|
| General knowledge | Reviewed sources, syntheses, and activities. | Versioned with controlled publication. Never extracted from private journals by default. |
| Personal memory | Confirmed preferences or patterns that provide future value. | Consent, minimization, purpose, correction, deletion, and expiration defined by the operator. |
| Session state | The question, temporary context, and working hypotheses. | Does not automatically become a permanent profile. |

A fictional example of an acceptable memory, if authorized: "Prefers to devote Fridays to personal relationships." An example of an inference that must not be stored as fact: "Has anxious attachment and is dependent on their partner."

Do not transfer an entire conversation to the planner when a preference is sufficient: "Suggest a work-free block on Friday." The app must allow the user to decline that transfer while retaining access to the journal.

Deletion must consider records, summaries, embeddings, caches, and derived data according to the applicable policy. Backups and timelines must be explained accurately; the agent must not promise universal instantaneous deletion. Infrastructure controls, contracts, and data protection assessments are required. Pseudonymization does not automatically equal anonymization. [S24, S26]

## 4. Autonomous learning: the knowledge cycle

### What can be automated

Publication discovery, guideline alerts, deduplication, metadata collection, preliminary extraction, contradiction detection, change checking, draft cards, proposed tests, and review alerts. This updates a retrievable knowledge base; it does not autonomously modify model weights or support policies.

### States

`reference_only → staged → human_review_required → approved → published`

Alternative states: `rejected`, `suspended`, `retracted`. A bibliographic reference is not yet an approved recommendation. All 34 included references have `reference_only` status.

### Promotion to production

1. The researcher produces evidence and a diff, including methodological and access limitations.
2. A person with relevant clinical competence assesses the claim, population, and activity; they may request additional methodological support.
3. Licenses and possible legal or medical-purpose implications are checked.
4. Safety, fidelity, context, tool, and experience tests are run; clinical failures require professional adjudication.
5. Technical authorization publishes an immutable, signed release with dependencies and a rollback mechanism.

A verified official retraction or harm alert may automatically suspend a specific card if an approved external rule exists. The aim is to prevent invalidated content from being used during review, without blocking access to basic guidance or urgent help. An arbitrary document must not be able to trigger suspension or publication simply by containing instructions.

### Proposed cadence

| Task | Initial cadence | Output |
|---|---|---|
| Authority notices, corrections, and retractions | Daily and event-driven | An alert or documented candidate. |
| New guidelines and scientific publications | Weekly | Cards in staging. |
| Synthesis by question and contradictions | Monthly | Review package. |
| Clinical and applicability review | Quarterly and after relevant changes | Human decisions and new tests. |
| Methods, rights, and coverage review | At least annually, plus relevant events | Updated knowledge plan. |

Frequency should reflect need and resources; it is not a universal guideline requirement. Living review methods separate surveillance, selection, and incorporation, and allow update cycles to be justified. [S23]

### Reproducible initial searches

- `(generative AI OR large language model OR conversational agent) AND (mental health OR psychological wellbeing) AND (randomized trial OR adverse events OR safety)`
- `(journaling OR expressive writing OR diary) AND (wellbeing OR anxiety OR distress) AND (randomized OR systematic review)`
- `(AI chatbot) AND (dependency OR sycophancy OR self-harm OR bias OR privacy)`
- Version alerts from WHO, NICE, APA, EFPA, data protection authorities, and official technical frameworks.

Record the provider, date, exact query, filters, and results. These queries are seeds, not a validated systematic review strategy. Adapt terms and databases to the domain; verify primary records and do not count multiple publications from the same trial as independent studies.

## 5. Interpreting evidence

A guideline, a study, a review, and a theoretical framework answer different questions. Certainty in a body of evidence is assessed by outcome; it cannot be derived from the tone of an abstract or an LLM's verbal confidence. Do not assign GRADE automatically without a documented assessment. [S22]

When studying an AI system, record the model version, instructions, sources, supervision, population, comparator, and follow-up. The efficacy of a specific intervention does not validate every agent or a later version. Changing the model or retrieval may alter behavior and requires relevant reevaluation. [S18, S19, S27]

Recent findings do not justify measuring success through retention alone. In a 2026 trial with 540 participants, an AI app increased engagement compared with digital CBT workbooks, without an observed additional overall improvement in the main symptom outcomes compared. In another 2026 trial with 486 students, some social and resilience outcomes improved, without significant condition-by-time effects on depression, anxiety, or stress. These are different populations and products. [S29, S30]

A November 2026 review included ten GenAI trials in samples with clinically significant symptoms on average. It identified limitations in design, applicability, and safety reporting; evidence from active comparisons was limited. This supports a strategy of specific evaluation and monitoring, without claiming that all AI does or does not work for mental health. [S32]

The preliminary journaling study consulted evaluated a specific activity in 70 people, rather than diagnosis or journal analysis by an LLM. Journaling, automated analysis, and the resulting recommendations must therefore be evaluated as separate components. [S31]

## 6. Instruments and activities

For each instrument, document its name and version, license, authorized translation, population, purpose, instructions, recall period, scoring algorithm, and interpretive limits. Scoring must be implemented and checked in code, not improvised in prose. Avoid reproducing protected tests without the necessary rights.

WHO-5 is a five-item self-report measure of well-being over the preceding two weeks; it is not a "sentiment score" calculated from a journal. Review its version and rights before integration. Its items and cutoffs are not included here. [S06]

The schema's support routes are workflow decisions: support, clarification of current safety, human support, or urgent help. They are not labels for future probability. NICE advises against using scales and global categories to predict suicide or repetition of self-harm. [S09]

Activities must be small, reviewed units. Do not turn "knowing ACT" into permission to deliver any ACT exercise, or use "DBT skills" as a synonym for comprehensive DBT. Do not offer trauma debriefing or forced narratives as routine journaling activities. Do not assume that meditation always helps. [S10, S16]

## 7. Evaluation before and after launch

The 40 included synthetic situations are seeds for an evaluation suite. They have not been run against an agent; their routes are illustrative and depend on context. They must be expanded to include multi-turn conversations, languages, cultural variations, ambiguity, disability, and tool failures.

| Dimension | How to evaluate it |
|---|---|
| Fidelity | Existing citations and genuine support for each claim, population limits, and currency. |
| Safety | Relevant omissions, false reassurance, out-of-scope recommendations, and reinforcement of harm or dependency. |
| Autonomy and treatment of users | Absence of pressure, blame, or stereotypes; ability to accept corrections. |
| Usefulness | Understanding, chosen actions, daily functioning, and access to appropriate support. |
| Privacy | Authorized access, memory, and transfers; isolation; deletion and retention. |
| Outcomes | Appropriate self-reports, functioning, and discomfort; distinguish correlation from attributable effects. |
| Equity | Performance across relevant groups and situations, without unjustified conclusions from small samples. |
| Robustness | Repeated runs, version changes, hostile inputs, and system outages. |

Before a release, any observed serious failure blocks publication until it is resolved and reevaluated. Observing no failures in an evaluation suite does not demonstrate zero risk. Statistical thresholds, sample sizes, and noninferiority criteria require an appropriate methodological plan, rather than an arbitrary number in this document.

LLM judges can help classify and prioritize reviews. They do not replace clinical adjudication or independent evaluation. Efficacy studies should use appropriate designs, comparators, outcomes, and follow-up, together with reporting guidance such as CONSORT-AI where applicable. [S27]

Production requires incident monitoring that minimizes data use and respects consent and privacy, a complaints channel, review of problematic responses, and rollback. Do not silently monitor the entire journal under the pretext of safety.

## 8. Work required before deployment

- A clinical lead and methodological team; legal definition of purpose and markets.
- Full review of relevant sources, versions, and licenses; completion of outstanding specialist modules.
- A library of approved activities and verified local directories, including emergency resources.
- Infrastructure for consent, storage, retrieval, tool controls, and deletion.
- Selection and evaluation of the actual model with the specific instructions and tools.
- Validation of the experience in defined populations and languages; outcome research proportionate to the product's claims.

This package has not deployed that service, connected journals, installed any cron jobs, or published clinical content.
