from pathlib import Path

import chromadb
import pytest

from app.knowledge import build_snapshot, publish_snapshot


class FakeEmbeddings:
    def __init__(self):
        self.calls = []

    def embed_documents(self, texts):
        self.calls.append(list(texts))
        return [[float((len(text) % 7) + 1), 1.0, 1.0] for text in texts]


def count_chunks(index_path: Path) -> int:
    client = chromadb.PersistentClient(path=str(index_path))
    return client.get_collection("langchain").count()


def test_unchanged_file_reuses_existing_vectors_and_persists(tmp_path):
    index_root = tmp_path / "indexes"
    source = tmp_path / "hours.txt"
    source.write_text("Open Monday through Friday from nine until five.", encoding="utf-8")
    embeddings = FakeEmbeddings()

    first_name, document_count, first_chunks = build_snapshot(
        [(source, "hours.txt")], index_root, embeddings
    )
    publish_snapshot(index_root, first_name)
    first_calls = len(embeddings.calls)
    assert document_count == 1
    assert first_chunks > 0

    second_name, _, second_chunks = build_snapshot(
        [(source, "hours.txt")], index_root, embeddings
    )
    assert len(embeddings.calls) == first_calls
    assert count_chunks(index_root / second_name) == first_chunks
    publish_snapshot(index_root, second_name)
    assert (index_root / "active_index").read_text(encoding="utf-8").strip() == second_name


def test_failed_build_preserves_active_pointer(tmp_path):
    index_root = tmp_path / "indexes"
    source = tmp_path / "hours.txt"
    source.write_text("Open weekdays.", encoding="utf-8")
    name, _, _ = build_snapshot([(source, "hours.txt")], index_root, FakeEmbeddings())
    publish_snapshot(index_root, name)
    invalid_pdf = tmp_path / "broken.pdf"
    invalid_pdf.write_text("not a pdf", encoding="utf-8")

    with pytest.raises(Exception):
        build_snapshot([(invalid_pdf, "broken.pdf")], index_root, FakeEmbeddings())

    assert (index_root / "active_index").read_text(encoding="utf-8").strip() == name
