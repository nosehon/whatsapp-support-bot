# Design

## Context

The repository currently has a Python FastAPI WhatsApp process that verifies Meta Cloud API requests, answers inline through `rag_engine.py`, and sends replies through Graph API. Telegram loads the same customer knowledge base from `chroma_db_telegram/customer_knowledge`, using an atomically replaced `active_index` pointer. There is no Rails app, MySQL database, durable message store, or background job system to reuse. No customer conversation history currently needs migration.

See [proposal.md](proposal.md) for motivation and [specs](specs/) for behavior contracts.

## Goals / Non-Goals

**Goals:**

- Add the supplied local WAHA, Rails/MySQL, and Python RAG architecture within this repository while preserving existing Telegram retrieval.
- Make webhook acknowledgement independent of model response time by persisting and enqueueing before asynchronous answer and delivery work.
- Reuse the current Chroma knowledge data and active-index handoff instead of creating a second customer knowledge base.

**Non-Goals:**

- Deploy a public production service or use a primary WhatsApp number.
- Preserve Meta Cloud API as a supported transport after the local replatforming is accepted.
- Change Telegram commands, user experience, or its document upload policy beyond the shared index interface needed for compatibility.

## Decisions

### Service boundaries and local network

Place the Rails control plane, Python RAG service, and WAHA Compose configuration under `rails-backend/`, `rag-service/`, and `waha/` in the existing repository. Rails owns conversations, messages, FAQs, business facts, bot controls, webhook validation, and delivery decisions. Python owns document ingestion, retrieval, and Gemini answer generation. WAHA only transports inbound and outbound WhatsApp text.

Run Rails, MySQL, RAG, and WAHA on one private Compose network so containers reach one another by service name. Publish only operator-facing ports on loopback: Rails on 3000, WAHA on host port 3001, and RAG health on 8000; do not publish MySQL. WAHA calls Rails over the private network, Rails calls WAHA and RAG over that network, and RAG makes the required outbound Gemini calls. This keeps all host access local and avoids the conflict between a loopback-only Rails listener and a container reaching a host-gateway address. Pin and review the WAHA image before configuring environment names or session paths; use a secondary test number and keep its session volume out of version control.

### Durable Rails work queue

Use Rails Active Job with Solid Queue, explicitly enabled in local development as well as production so message work is not lost when a process exits. Store its queue data in a separate database on the same local MySQL service, using MySQL 8 or newer and `READ COMMITTED` for the queue connection. This avoids adding Redis and avoids the in-memory development adapter. The Rails 8 Active Job guide documents Solid Queue as its database-backed backend, and Solid Queue documents MySQL 8+ and `READ COMMITTED` guidance ([Rails Active Job guide](https://guides.rubyonrails.org/v8.0/active_job_basics.html), [Solid Queue README](https://github.com/rails/solid_queue#database-configuration)).

Webhook handling validates the request, persists an accepted inbound event under a unique provider ID, and enqueues work in the same database transaction. A job locks one conversation while it selects an answer and creates the reply. Unique inbound IDs and unique reply-to links are the final deduplication boundary, not job retry behavior.

### Answer service contract

Extract the reusable document pipeline in `rag_engine.py` behind a FastAPI service. The Rails client sends a request ID, current question, bounded recent history, and retrieval limit with `RAG_SHARED_SECRET`; the service validates the request and returns `answered` or `insufficient`, answer text, and source/page metadata. Keep health checks separate from authenticated answer requests. Apply a 2-second connect timeout and a 20-second read timeout; invalid responses, timeouts, and unavailable service use the configured fallback.

Rails first checks bot and conversation state, then customer handoff intent, exact normalized FAQs, configured business facts, and RAG when enabled. Keep initial facts to address and hours, with an extensible fact record for later product and pricing fields. Store RAG source metadata with the outgoing message. Use the plan's defaults of 20 inbound messages per conversation per minute, handoff after three consecutive fallbacks, and at most five retries for connection failures known to happen before send.

### Shared Chroma index publication

Keep `chroma_db_telegram/customer_knowledge/active_index` as the compatibility boundary for both Telegram and the new RAG service, with the RAG service as the single index publisher. Move PDF processing from the Telegram process behind an authenticated internal indexing request; Telegram keeps its current admin check and single-PDF replacement behavior, while the local CLI can publish the configured PDF/text corpus. This avoids concurrent publishers racing to replace the pointer.

Build an immutable `index-*` snapshot from the current document manifest. Use deterministic chunk IDs from document content hash and position; reuse existing chunks for unchanged files, re-embed changed files, and omit removed files. Validate the completed snapshot, then atomically replace the pointer. Never mutate the currently active directory in place. A failed build leaves the prior pointer untouched.

Do not delete the previous index immediately after pointer replacement: Telegram and the RAG service reload the pointer independently and may still hold an older retriever. Clean old directories only after a grace period or an explicit reload check. This also avoids a reader seeing a pointer whose directory was removed during a query.

### Delivery state and logging

Create an outgoing message row before calling WAHA. Retry only connection failures that occur before the request can leave Rails. Treat a read timeout or post-send server error as `delivery_unknown`; do not blindly send it again. Record client errors as failed. Logs include request and message IDs plus error classes, but exclude secrets, customer message bodies, and document text.

### Operator controls

Start with Rails console tasks or a minimal local-only control route for bot enablement, FAQ/fact updates, and handoff transitions. Do not add a public send endpoint or a public administration interface. Provide a retention task driven by configuration and document clean startup, health checks, session relinking, and recovery.

## Risks / Trade-offs

- **WAHA NOWEB is unofficial and may disconnect or be restricted** → Use only a secondary test number, pin the reviewed image, keep the service on loopback, and leave production use out of scope.
- **The new Rails and Python services increase local setup work** → Keep one runbook with explicit ports, credentials, startup order, and health checks; do not add Redis.
- **Shared Chroma directory access can race during publication** → Build immutable indexes, replace only the active pointer, and defer old-index cleanup until consumers have reloaded.
- **MySQL queue locking can delay work under load** → Use MySQL 8+ and `READ COMMITTED` on the Solid Queue connection; keep the initial worker count bounded.
- **A delivery timeout cannot prove whether WAHA sent a message** → Persist `delivery_unknown` and require an operator check rather than retrying automatically.
- **Gemini receives customer questions and selected document passages** → Keep existing local access boundaries, avoid logging content, and review consent and provider terms before any real-customer use.

## Migration Plan

1. Record the current active Chroma index name and keep the knowledge directory untouched; the current WhatsApp path has no durable conversation rows to migrate.
2. Start the RAG service read-only against the current active index and verify both it and Telegram can query that index; then move Telegram's existing PDF upload path to the authenticated index endpoint.
3. Add Rails and MySQL schemas, including unique inbound and reply constraints, queue storage, FAQs/facts, bot settings, and handoff state. Keep the Rails and WAHA endpoints loopback-only.
4. Configure WAHA with a secondary number and redacted payload fixtures. Verify authentication, ignored-event acknowledgement, deduplication, reply delivery states, and handoff before connecting live test traffic.
5. Run the local end-to-end test through inbound event, persisted message, answer decision, persisted outgoing message, and WAHA delivery. Confirm Telegram still answers from the active shared index.
6. Keep the existing Cloud API configuration available during development as a rollback reference, but do not connect the same number to both transports. The new local test flow does not imply a production cutover.

## Open Questions

None. Business address and hours are the initial fact types; product and pricing facts can be added after their fields are defined without changing this architecture.
