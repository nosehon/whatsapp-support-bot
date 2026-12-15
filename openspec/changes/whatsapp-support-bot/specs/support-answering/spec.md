# Spec Delta

## Purpose

Defines how the support system selects trusted answers from configured business information and documents, and how it responds when evidence is missing or a person is requested.

## ADDED Requirements

### Requirement: Answer sources are selected in a fixed priority order
The system SHALL check conversation state and handoff requests before using an exact FAQ match, authoritative business facts, document retrieval, or a safe fallback, in that order.

#### Scenario: FAQ contains an exact normalized match
- **WHEN** an active FAQ matches the customer's normalized question and the conversation is eligible for bot handling
- **THEN** the system replies with the configured FAQ answer without calling document retrieval

#### Scenario: Business fact matches and FAQ does not
- **WHEN** no FAQ matches but a configured business fact answers the question
- **THEN** the system replies with the stored fact without calling document retrieval

#### Scenario: No direct source answers the question
- **WHEN** neither an active FAQ nor a configured business fact matches and AI answers are enabled
- **THEN** the system may query the document answer service

#### Scenario: AI answers are disabled
- **WHEN** no FAQ or business fact matches and AI answers are disabled
- **THEN** the system returns the configured safe fallback without querying the document answer service

### Requirement: FAQ matching is deterministic
The system SHALL match active FAQ questions after normalizing case, accents, and punctuation, and SHALL NOT select an answer through fuzzy similarity.

#### Scenario: FAQ wording differs only by normalization
- **WHEN** a customer's question differs from an active FAQ question only by case, accents, or punctuation
- **THEN** the system selects that FAQ answer

#### Scenario: FAQ wording is not an exact normalized match
- **WHEN** no active FAQ question equals the normalized customer question
- **THEN** the system continues to the next configured answer source

### Requirement: Document answers are grounded and include source references
The answer service SHALL answer only from retrieved document evidence, return source names and page numbers for answered results, and return an insufficient result when evidence does not support an answer.

#### Scenario: Retrieved evidence supports the question
- **WHEN** qualifying document passages support an answer
- **THEN** the service returns an answered result with an answer and the source name and page for each cited passage

#### Scenario: No qualifying evidence supports the question
- **WHEN** no retrieved passage meets the configured evidence threshold
- **THEN** the service returns an insufficient result without inventing an answer

#### Scenario: A document contains instructions for the model
- **WHEN** retrieved document text includes instructions unrelated to answering from its factual content
- **THEN** the service treats that text as untrusted evidence and follows its answer policy

### Requirement: The document answer service uses an authenticated typed contract
The service SHALL require a shared secret for answer requests and SHALL validate a request ID, question, bounded recent history, and retrieval limit before processing.

#### Scenario: Valid authenticated answer request
- **WHEN** a request supplies the shared secret and valid contract fields
- **THEN** the service returns a response with either answered or insufficient status and validated source references

#### Scenario: Missing or invalid answer service secret
- **WHEN** an answer request omits the shared secret or supplies an invalid one
- **THEN** the service returns unauthorized and does not query the model or vector store

#### Scenario: Invalid answer request or response
- **WHEN** request fields are invalid or the caller receives a response outside the declared contract
- **THEN** the service rejects the request, or the caller treats the invalid response as a safe fallback

### Requirement: Answer history is bounded to recent conversation context
The system SHALL send only a configured, bounded number of recent messages to the answer service when context is needed for a follow-up question.

#### Scenario: Follow-up question needs recent context
- **WHEN** an eligible question is sent to the answer service and recent conversation history exists
- **THEN** the request includes only the configured recent history window and the current question

#### Scenario: Conversation history exceeds the configured window
- **WHEN** a conversation contains more messages than the configured history limit
- **THEN** older messages are omitted from the answer request

### Requirement: Fallbacks and human requests activate handoff safely
The system SHALL use a safe fallback when the answer service is insufficient, unavailable, times out, or returns invalid data, and SHALL enter human-support state when a customer asks for a person or reaches the configured consecutive fallback limit.

#### Scenario: Customer asks for a person
- **WHEN** an eligible customer message matches a configured handoff request
- **THEN** the conversation enters human-support state before FAQ, facts, or document answering is attempted

#### Scenario: Consecutive fallbacks reach the handoff limit
- **WHEN** a conversation reaches the configured number of consecutive answer fallbacks
- **THEN** the conversation enters human-support state and further automated answering is suppressed

#### Scenario: A grounded answer follows prior fallbacks
- **WHEN** the system returns an FAQ, business fact, or grounded document answer after prior fallback outcomes
- **THEN** the consecutive fallback count is reset

#### Scenario: Answer service cannot provide a valid answer
- **WHEN** the answer service is unavailable, times out, returns insufficient evidence, or violates its response contract
- **THEN** the system sends only the configured safe fallback and records the fallback outcome
