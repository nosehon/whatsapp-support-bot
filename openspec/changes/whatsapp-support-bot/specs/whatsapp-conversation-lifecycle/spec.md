# Spec Delta

## Purpose

Defines how the local support system accepts, records, routes, and delivers WhatsApp messages while preventing duplicate replies and preserving a human handoff path.

## ADDED Requirements

### Requirement: Webhook requests are authenticated before processing
The system SHALL authenticate WAHA webhook requests using the configured webhook secret before reading or persisting message data.

#### Scenario: Authenticated webhook is accepted
- **WHEN** WAHA submits a structurally valid event with the configured secret
- **THEN** the system acknowledges the request and may process eligible messages

#### Scenario: Missing or invalid secret is rejected
- **WHEN** a webhook request has no secret or has an invalid secret
- **THEN** the system returns an unauthorized response and makes no message or job changes

#### Scenario: Malformed payload is rejected
- **WHEN** an authenticated webhook contains malformed JSON or an invalid event structure
- **THEN** the system returns an unprocessable response and creates no message or job

### Requirement: Only eligible private inbound text is processed
The system SHALL process only inbound, one-to-one text messages and SHALL acknowledge valid events that do not qualify without replying.

#### Scenario: Eligible inbound text arrives
- **WHEN** a valid event contains a customer-authored text message in a one-to-one conversation
- **THEN** the system accepts it for conversation processing

#### Scenario: Event is not eligible for a reply
- **WHEN** a valid event contains an own message, group chat, status event, media message, or non-message event
- **THEN** the system returns success and creates neither a customer message nor a reply job

### Requirement: Accepted inbound events are persisted and deduplicated
The system SHALL identify each accepted inbound message by its provider event ID and SHALL enqueue processing only for the first persisted occurrence.

#### Scenario: First delivery of an inbound event
- **WHEN** the system receives a new eligible provider event ID
- **THEN** it persists one inbound message and enqueues one processing job

#### Scenario: Provider redelivers an event
- **WHEN** the system receives an already persisted provider event ID
- **THEN** it acknowledges the event without creating another message or job

### Requirement: Conversation work is serialized and rate limited
The system SHALL process messages for the same conversation in arrival order and SHALL enforce a configurable per-conversation message limit.

#### Scenario: Multiple messages arrive for one conversation
- **WHEN** two or more eligible messages arrive before earlier work completes
- **THEN** their processing and replies follow their arrival order without concurrent handling for that conversation

#### Scenario: Conversation exceeds its configured limit
- **WHEN** a conversation exceeds its configured inbound message limit within the configured interval
- **THEN** the excess message is not sent to the answer service and does not receive an automatic reply

### Requirement: Bot and handoff state gate automated replies
The system SHALL suppress automated replies while the bot is disabled or a conversation is assigned to human support.

#### Scenario: Bot is disabled
- **WHEN** an eligible inbound message arrives while the bot is disabled
- **THEN** the message may be recorded but no answer or delivery job is created

#### Scenario: Conversation is in human support
- **WHEN** an eligible inbound message arrives while its conversation is in human-support state
- **THEN** the system records the message and does not generate or send an automated answer

#### Scenario: Human support is cleared
- **WHEN** an operator returns a conversation to bot handling while the bot is enabled
- **THEN** later eligible messages may resume automated processing

### Requirement: Replies are persisted and linked to one inbound event
The system SHALL persist each outgoing reply before delivery and SHALL allow at most one reply for each inbound message.

#### Scenario: Reply is queued for delivery
- **WHEN** the answer flow produces a reply for an inbound message
- **THEN** the system records the outgoing message linked to that inbound message before contacting WAHA

#### Scenario: Reply processing is retried
- **WHEN** the same inbound message is processed again after a job retry
- **THEN** the system does not create or deliver a second outgoing reply for that inbound message

### Requirement: Delivery outcomes distinguish safe retry from uncertain delivery
The system SHALL record delivery state and SHALL automatically retry only failures known to occur before a request can have been sent.

#### Scenario: Connection failure occurs before sending
- **WHEN** delivery fails because the WAHA connection cannot be established
- **THEN** the system retries with bounded backoff and records the final outcome after the retry limit

#### Scenario: Delivery outcome is uncertain
- **WHEN** a read timeout or server error occurs after the send request may have reached WAHA
- **THEN** the system records delivery as unknown and does not automatically send the reply again

#### Scenario: WAHA rejects a reply
- **WHEN** WAHA returns a client error for a send request
- **THEN** the system records the reply as failed without automatic retry

### Requirement: Conversation messages follow a configurable retention period
The system SHALL provide an operator-invoked retention operation that removes messages older than the configured retention period.

#### Scenario: Retention operation runs
- **WHEN** an operator runs the retention operation
- **THEN** messages older than the configured cutoff are deleted and newer messages remain available
