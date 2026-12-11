# Technical debt

Deferred decisions and known gaps. Remove an entry when it is resolved.

## Profile fields the app's contracts do not have

Added to the backend before aligning with the app, and absent from `@eden/contracts`:

- `other_allergies` and `disliked_ingredients`: free-text exclusions matched against recipe ingredients.
- `timezone` and `locale` on the user profile: "current week" falls back to UTC without them.
- `terms` and `privacy` consents: the app has `health_data_processing` and `ai_coach`, which the
  backend now uses too; `terms` and `privacy` remain backend-only, under `/api/account/consents`.

Decide whether to add them to the app's contracts or drop them from the backend. Until then they
are not part of the synced state.

## Two account APIs

`/v1/me` and `/v1/coach` mirror the app's API (`apps/api`), so the app can switch to this backend; `/api/*`
is the backend's own (onboarding questionnaire, stored plan weeks, content). The app's synced state document
(`eden_user_states`) and the wellness profile with its plan weeks are separate stores of overlapping data.
Decide which one the backend keeps once the app moves here.

They also run different planners. `core/domain` mirrors the app's engine and is checked against it by
`tests/test_app_parity.py` (events, repeating commitments, work tasks, one-day edits, conflict fixes); the coach
uses it. `/api/plans/*` still runs the prototype engine in `core/planning/engine.py` (ENGINE_VERSION 1), so those
endpoints know nothing of commitments, work tasks or day edits. Moving them onto `core/domain` with the week's
`PlanAdjustments` as stored state, or retiring them in favour of `/v1/me/state`, is part of the same decision.

Consent rows recorded as `health_data` (version "1") before the app's purposes were adopted are not migrated:
those users accept `health_data_processing` again, which the new text needs anyway.

## Coach gaps against the app's

- The app falls back to `COACH_FALLBACK_MODEL` when the primary model declines; the Python SDK has no refusal
  fallback middleware, so a refusal ends the turn with `unavailable`.
- No request body limit (the app caps bodies at 512 KB).
- Coach conversations must be deleted after 90 days (the privacy text says so). The app documents a daily job for
  its table (`apps/api/migrations/001_initial.sql`); the backend needs the same for `eden_chat_messages`, and,
  with the Managed Agent, for the conversation's session on Anthropic's platform (`eden_conversations.agent_session_id`).

## The coach's Managed Agent

- With `EDEN_COACH_AGENT_ID` set, each conversation has a Managed Agents session on Anthropic's platform holding its
  full turns, including tool results (plan, recipes, shared diary entries). Account deletion deletes those sessions
  first; withdrawing the `ai_coach` or `journal_ai` consent does not. Decide whether it should.
- The psychology package in `core/content/psychology` (v1.0.0) is a design pending clinical review: no activity card
  is approved and every source is `reference_only`, which `psychology_in_eden.md` tells the agent. Its README lists
  the work before release (clinical lead, source and licence review, approved activity cards). Its 40 evaluation
  scenarios (`evaluation/scenarios.jsonl`) have not been run against the agent.
- The prompt-cache parity with the app does not extend to the Managed Agent: its prompt adds the psychology policy,
  so it is the backend's own, deployed only with `agent_registry --update`.

## The coach's sessions API

- `/ai-agents/v1/coach/sessions` (`core/routers/ai_agents_coach.py`) opens, continues, lists and reads back
  conversations; its bodies, events and responses are the app's contracts, guarded by `tests/test_contracts.py`.
  The app starts a session when the coach screen opens and continues it from the `session` event, but has no
  history screen yet: past conversations are listed and can be read back, and the app does not show them.
- `POST /v1/coach/messages` (deprecated, unchanged) stays for app builds released before the sessions API, and as
  the endpoint of the app's reference `apps/api`. Remove it once no released build calls it.
- A session reads back the text of each turn only: proposals, citations and safety resources are not stored, so a
  conversation read back does not show them.
- Nothing stops two turns on one session at once (Nestra answers 409); the app sends one at a time.
- There is no rename, archive or delete per session (Nestra's Portfolio Analysis has `PATCH /sessions/{id}`).
  Deleting one would also have to delete its Managed Agents session.

## Where the coach's data is processed

The coach calls the Anthropic API directly with a Claude Console key, as the other Goalytics backends do,
instead of Claude on Vertex AI in `europe-west1`. Messages, plan context and shared diary entries are therefore
processed by Anthropic and may leave the EU. The consent text says so; before launch, check the Anthropic DPA
(transfer safeguards, retention, no training on API data) with legal and decide whether EU-only processing is needed.
