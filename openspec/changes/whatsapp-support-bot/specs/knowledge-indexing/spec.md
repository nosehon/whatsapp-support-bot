# Spec Delta

## Purpose

Defines how local PDF and text documents become a persistent, repeatable knowledge index that supports grounded WhatsApp answers without breaking the existing Telegram knowledge workflow.

## ADDED Requirements

### Requirement: Supported documents are indexed with source metadata
The system SHALL index readable PDF and text documents into retrievable chunks that preserve the source name and, for PDFs, the page number.

#### Scenario: Readable PDF is indexed
- **WHEN** an operator indexes a readable PDF
- **THEN** the index contains retrievable chunks with the document name and originating page metadata

#### Scenario: Readable text file is indexed
- **WHEN** an operator indexes a readable text file
- **THEN** the index contains retrievable chunks with the document name as source metadata

#### Scenario: Document has no readable text
- **WHEN** an operator indexes an empty or unreadable document
- **THEN** the operation reports that no usable content was indexed and does not publish an empty replacement index

### Requirement: Re-indexing is deterministic and replaces stale chunks
The system SHALL assign stable identities to document chunks so unchanged files are skipped, changed files replace their previous chunks, and removed files do not remain retrievable.

#### Scenario: Unchanged file is indexed again
- **WHEN** an operator indexes a file whose content has not changed
- **THEN** the operation creates no duplicate chunks and reports that the file was unchanged

#### Scenario: File content changes
- **WHEN** an operator indexes a file whose content differs from its previously indexed version
- **THEN** its current chunks replace the old chunks without leaving stale content retrievable

#### Scenario: Previously indexed file is removed
- **WHEN** an operator publishes an index after removing a previously indexed file
- **THEN** chunks belonging only to that file are absent from the active index

### Requirement: A new index is published only after successful indexing
The system SHALL preserve the current active index until a replacement index has been built and validated successfully.

#### Scenario: Replacement index builds successfully
- **WHEN** all requested documents are indexed and the replacement index validates
- **THEN** the system atomically makes the replacement index active

#### Scenario: Replacement indexing fails
- **WHEN** document loading, chunking, embedding, or validation fails
- **THEN** the previous active index remains available for queries

### Requirement: Index data persists across service restarts
The system SHALL retain the active index and its metadata across a normal restart of the answer service.

#### Scenario: Answer service restarts
- **WHEN** the answer service restarts with the same local index storage
- **THEN** it can load and query the previously active index without requiring documents to be uploaded again

### Requirement: Published knowledge remains compatible with Telegram
The system SHALL keep the existing Telegram bot able to query the active customer knowledge index after new documents are published.

#### Scenario: New customer documents are published
- **WHEN** a newly built index is activated
- **THEN** both the WhatsApp answer service and the existing Telegram bot can query the active customer knowledge through the established index format and pointer

#### Scenario: Index publication fails
- **WHEN** a new index cannot be activated
- **THEN** Telegram continues to query the previously active index
