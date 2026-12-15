# Proposal

## Why

The current WhatsApp path in `whatsapp_bot.py` receives Meta Cloud API webhooks, calls the RAG chain inline, and sends replies directly; it does not persist a message lifecycle or support controlled handoff. The supplied implementation plan adds durable conversation handling and a local-first WAHA transport while retaining document-grounded support, which also needs to coexist with the repository's Telegram knowledge workflow.

## What Changes

- **BREAKING**: Replace the WhatsApp Meta Cloud API transport with WAHA Core using the NOWEB engine, a secondary test number, and a loopback-only Docker endpoint.
- Add a Rails 8 and MySQL control plane for authenticated webhook intake, durable inbound/outbound messages, FAQ and business facts, bot settings, queue processing, and handoff state.
- Move WhatsApp answers behind an authenticated Python FastAPI RAG service using the existing LangChain, Chroma, and Gemini stack; retain abstention when retrieved evidence is insufficient.
- Add one-to-one text filtering, database-backed event/reply deduplication, per-conversation serialization, bounded rate limits, safe delivery retry states, human handoff, and message retention.
- Make document indexing repeatable with stable chunk identities and preserve compatibility with the existing Telegram bot's published customer knowledge base.
- Add local setup, recovery, and verification guidance for Rails, MySQL, WAHA, and the RAG service. Production deployment, campaigns, groups, media, voice, and the Meta Cloud API remain out of scope.

## Capabilities

### New Capabilities

- `whatsapp-conversation-lifecycle`: Authenticated inbound text handling, persistence, deduplication, ordered processing, delivery tracking, rate limits, and human handoff.
- `support-answering`: FAQ and authoritative business facts before document RAG, grounded answers, abstention, and safe fallback behavior.
- `knowledge-indexing`: Repeatable local document ingestion and persistent retrieval data that remains usable by the existing Telegram workflow.

### Modified Capabilities

None. The project has no existing OpenSpec capabilities.

## Impact

The change replaces the WhatsApp transport and inline response flow in `whatsapp_bot.py`, refactors the RAG boundary around `rag_engine.py`, and adds Rails/MySQL, WAHA Compose configuration, and a Python RAG service. It affects dependency and environment configuration, tests, and the root README/runbook. `telegram_bot.py` and its customer knowledge publication flow remain supported; shared Chroma data and the active-index pointer must remain compatible through the transition.
