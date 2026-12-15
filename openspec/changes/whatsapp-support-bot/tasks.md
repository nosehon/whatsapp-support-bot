# Tasks

## 1. Local platform

- [x] 1.1 Scaffold `rails-backend/`, `rag-service/`, and `waha/` and define their private Compose network with MySQL 8, pinned WAHA NOWEB, and persistent Chroma/session volumes; verify `docker compose config` succeeds, host ports are loopback-only, and MySQL has no published port.
- [ ] 1.2 Create the Rails 8 app with MySQL and Solid Queue on the same MySQL service, using a separate queue database with `READ COMMITTED`; verify database preparation succeeds and the Rails health endpoint responds from localhost.
- [x] 1.3 Add `.env.example`, secret/session/index ignores, and the local startup and recovery runbook; verify the documented start order and health URLs match the Compose services and no credential or runtime data is tracked.
- [ ] 1.4 Verify WAHA image environment names and session storage against the pinned release, connect a secondary test number, and save redacted text/group/media payload fixtures; verify fixtures contain no real numbers, names, or secrets.

## 2. WhatsApp conversation lifecycle

- [ ] 2.1 Add Rails models and migrations for conversations, inbound/outbound messages, bot settings, FAQs, and business facts with unique provider-event and reply-to constraints; verify migrations and model tests cover duplicate IDs and allowed state transitions.
- [ ] 2.2 Implement the authenticated WAHA webhook and event normalizer using the captured fixtures; verify request tests cover wrong/missing secrets, malformed payloads, eligible text, own messages, groups, status, media, and ignored event types.
- [ ] 2.3 Implement transactional inbound persistence, one-job enqueueing, per-conversation serialization, and the configured rate limit; verify request/job tests prove duplicate events enqueue once, concurrent messages preserve order, and excess messages never reach answering.
- [ ] 2.4 Implement bot enablement, manual and automatic handoff state changes, and the configurable message retention task; verify tests cover bot-off and handoff suppression, return to bot handling, fallback-triggered handoff, and deletion cutoff behavior.
- [ ] 2.5 Implement the WAHA send client and delivery job with persisted-before-send replies, bounded connection retries, `delivery_unknown` for uncertain sends, and failed status for client errors; verify stubbed HTTP tests cover every outcome and no uncertain send is repeated.
- [ ] 2.6 Document the conversation states, operator handoff controls, delivery recovery, and retention command in the runbook; verify each command and recovery step matches the Rails implementation.

## 3. Grounded support answers and indexing

- [ ] 3.1 Add FastAPI health and authenticated typed answer/indexing contracts with bounded request fields; verify Python tests cover valid requests, invalid schemas, missing/wrong secrets, and health without authentication.
- [ ] 3.2 Extract document ingestion into the RAG service and implement stable chunk IDs, source/page metadata, unchanged-file reuse, changed/removed-file replacement, and atomic active-index publication; verify tests cover persistence, repeat indexing, failed-build rollback, and old-index retention during consumer reload.
- [ ] 3.3 Route Telegram's existing admin PDF upload through the authenticated index publisher while preserving its current access check and single-PDF replacement behavior; verify Telegram and RAG-service tests both query a newly published index through the established Chroma format and pointer.
- [ ] 3.4 Implement grounded retrieval, evidence threshold abstention, source references, bounded history, and prompt-injection handling; verify Python tests cover supported/unsupported questions, follow-ups, misleading instructions in documents, and source/page output.
- [ ] 3.5 Implement Rails FAQ/fact matching, answer precedence, the authenticated RAG client, strict response validation, timeouts, fallback counts, source persistence, and handoff thresholds; verify Rails tests cover FAQ/fact/RAG selection, AI disabled, timeout/invalid/insufficient responses, counter reset, and handoff.
- [ ] 3.6 Document the RAG contract, supported document inputs, local indexing command, evidence fallback, and shared Telegram index behavior; verify a fresh local index can be built and queried by both bots using only the documented steps.

## 4. End-to-end verification

- [ ] 4.1 Run the fixture-driven local stack flow from authenticated WAHA webhook through database persistence, answer selection, outgoing persistence, and delivery; verify duplicate events, unsupported events, delivery uncertainty, rate limit, bot-off, and handoff produce the specified outcomes.
- [ ] 4.2 Follow the runbook with the secondary test number and verify one reply for a supported FAQ/document question, a safe fallback or handoff for an unsupported question, and continued Telegram access to the active index.
- [ ] 4.3 Make the Rails/WAHA stack the supported local WhatsApp startup path and mark the direct Meta Cloud API process as legacy; verify a clean setup requires only the new stack's credentials and cannot start both transports on the same number.
