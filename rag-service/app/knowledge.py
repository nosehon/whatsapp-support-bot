import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
from uuid import uuid4

import chromadb
from langchain_chroma import Chroma
from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter
from pypdf import PdfReader


COLLECTION_NAME = "langchain"
CHUNK_SIZE = 800
CHUNK_OVERLAP = 100


def active_index_name(index_root: Path) -> str | None:
    pointer = index_root / "active_index"
    try:
        name = pointer.read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        return None
    if not name.startswith("index-") or Path(name).name != name:
        raise ValueError("The active knowledge index pointer is invalid.")
    return name


def active_index_path(index_root: Path) -> Path | None:
    name = active_index_name(index_root)
    if name is None:
        return None
    path = index_root / name
    if not path.is_dir():
        raise FileNotFoundError("The active knowledge index is unavailable.")
    return path


def _load_documents(path: Path, logical_name: str) -> list[Document]:
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        reader = PdfReader(path)
        documents = [
            Document(
                page_content=page.extract_text() or "",
                metadata={"source": logical_name, "page": page_number},
            )
            for page_number, page in enumerate(reader.pages, start=1)
        ]
    elif suffix == ".txt":
        documents = [
            Document(
                page_content=path.read_text(encoding="utf-8"),
                metadata={"source": logical_name},
            )
        ]
    else:
        raise ValueError("Only PDF and UTF-8 text files can be indexed.")

    splitter = RecursiveCharacterTextSplitter(
        chunk_size=CHUNK_SIZE,
        chunk_overlap=CHUNK_OVERLAP,
    )
    chunks = splitter.split_documents(documents)
    return [chunk for chunk in chunks if chunk.page_content.strip()]


def _read_manifest(index_path: Path) -> dict:
    manifest_path = index_path / "manifest.json"
    try:
        value = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {"files": {}}
    return value if isinstance(value, dict) else {"files": {}}


def build_snapshot(
    inputs: list[tuple[Path, str]],
    index_root: Path,
    embedding_model,
) -> tuple[str, int, int]:
    """Build an immutable Chroma snapshot, reusing vectors for unchanged files."""
    if not inputs:
        raise ValueError("No source documents were supplied.")

    index_root.mkdir(parents=True, exist_ok=True)
    previous_path = active_index_path(index_root)
    previous_manifest = _read_manifest(previous_path) if previous_path else {"files": {}}
    previous_rows: dict[str, tuple[str, dict, list[float]]] = {}

    if previous_path is not None:
        previous_client = chromadb.PersistentClient(path=str(previous_path))
        try:
            previous_collection = previous_client.get_collection(COLLECTION_NAME)
            rows = previous_collection.get(include=["documents", "metadatas", "embeddings"])
            embeddings = rows.get("embeddings")
            if embeddings is not None:
                for index, chunk_id in enumerate(rows["ids"]):
                    metadata = (rows.get("metadatas") or [])[index] or {}
                    document = (rows.get("documents") or [])[index] or ""
                    previous_rows[chunk_id] = (
                        document,
                        metadata,
                        embeddings[index].tolist(),
                    )
        except Exception:
            # Existing indexes without a collection manifest are rebuilt safely.
            previous_rows = {}

    candidate_name = f"index-{uuid4().hex}"
    candidate_path = index_root / candidate_name
    candidate_path.mkdir(mode=0o700)
    client = None

    try:
        client = chromadb.PersistentClient(path=str(candidate_path))
        collection = client.create_collection(
            name=COLLECTION_NAME,
            metadata={"hnsw:space": "cosine"},
        )
        manifest = {"version": 1, "files": {}}
        new_chunks: list[Document] = []
        new_ids: list[str] = []
        reused_rows: list[tuple[str, str, dict, list[float]]] = []
        document_count = 0

        for source_path, logical_name in inputs:
            source_path = Path(source_path)
            raw = source_path.read_bytes()
            file_hash = hashlib.sha256(raw).hexdigest()
            chunks = _load_documents(source_path, Path(logical_name).name)
            if not chunks:
                raise ValueError(f"No readable text found in {logical_name}.")
            document_count += 1
            old_file = previous_manifest.get("files", {}).get(logical_name, {})
            chunk_ids = [
                hashlib.sha256(
                    f"{logical_name}:{file_hash}:{position}:{chunk.page_content}".encode("utf-8")
                ).hexdigest()
                for position, chunk in enumerate(chunks)
            ]

            if old_file.get("sha256") == file_hash and all(
                chunk_id in previous_rows for chunk_id in chunk_ids
            ):
                for chunk_id in chunk_ids:
                    old_document, old_metadata, vector = previous_rows[chunk_id]
                    reused_rows.append((chunk_id, old_document, old_metadata, vector))
            else:
                for position, (chunk_id, chunk) in enumerate(zip(chunk_ids, chunks)):
                    metadata = dict(chunk.metadata)
                    metadata.update(
                        {
                            "source": logical_name,
                            "file_key": logical_name,
                            "file_sha256": file_hash,
                            "chunk_number": position,
                        }
                    )
                    chunk.metadata = metadata
                    new_chunks.append(chunk)
                    new_ids.append(chunk_id)

            manifest["files"][logical_name] = {
                "sha256": file_hash,
                "chunk_ids": chunk_ids,
            }

        for start in range(0, len(reused_rows), 500):
            batch = reused_rows[start : start + 500]
            collection.add(
                ids=[row[0] for row in batch],
                documents=[row[1] for row in batch],
                metadatas=[row[2] for row in batch],
                embeddings=[row[3] for row in batch],
            )

        if new_chunks:
            vectors = embedding_model.embed_documents(
                [chunk.page_content for chunk in new_chunks]
            )
            collection.add(
                ids=new_ids,
                documents=[chunk.page_content for chunk in new_chunks],
                metadatas=[chunk.metadata for chunk in new_chunks],
                embeddings=vectors,
            )

        if collection.count() <= 0:
            raise ValueError("The replacement index contains no chunks.")
        (candidate_path / "manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, sort_keys=True),
            encoding="utf-8",
        )
        return candidate_name, document_count, collection.count()
    except Exception:
        del client
        shutil.rmtree(candidate_path, ignore_errors=True)
        raise


def publish_snapshot(index_root: Path, index_name: str) -> None:
    if not index_name.startswith("index-") or Path(index_name).name != index_name:
        raise ValueError("Invalid index name.")
    candidate_path = index_root / index_name
    if not candidate_path.is_dir() or not (candidate_path / "manifest.json").is_file():
        raise ValueError("The replacement index is not complete.")
    index_root.mkdir(parents=True, exist_ok=True)
    fd, temporary_name = tempfile.mkstemp(prefix="active_index.", dir=index_root)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as pointer:
            pointer.write(index_name + "\n")
            pointer.flush()
            os.fsync(pointer.fileno())
        os.replace(temporary_name, index_root / "active_index")
    finally:
        if os.path.exists(temporary_name):
            os.unlink(temporary_name)


def index_sources(source_dir: Path, index_root: Path, embedding_model):
    inputs = [
        (path, path.relative_to(source_dir).as_posix())
        for path in sorted(source_dir.rglob("*"))
        if path.is_file() and path.suffix.lower() in {".pdf", ".txt"}
    ]
    name, documents, chunks = build_snapshot(inputs, index_root, embedding_model)
    publish_snapshot(index_root, name)
    return name, documents, chunks


def load_retriever(embedding_model, index_path: Path):
    if not index_path.is_dir():
        return None
    store = Chroma(
        collection_name=COLLECTION_NAME,
        embedding_function=embedding_model,
        persist_directory=str(index_path),
    )
    return store.as_retriever(search_kwargs={"k": 5})
