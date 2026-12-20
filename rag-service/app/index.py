import os
from pathlib import Path

from dotenv import load_dotenv
from app.providers import embeddings, index_directory

from app.knowledge import index_sources


def main():
    project_root = Path(__file__).resolve().parents[1]
    load_dotenv(project_root.parent / ".env", override=False)
    source_dir = Path(os.environ.get("KNOWLEDGE_SOURCE_DIR", project_root / "data/sources"))
    index_root = Path(os.environ.get("KNOWLEDGE_INDEX_ROOT", project_root / "data/customer_knowledge"))
    name, documents, chunks = index_sources(source_dir, index_directory(index_root), embeddings())
    print(f"Published {name}: {documents} document(s), {chunks} chunk(s)")


if __name__ == "__main__":
    main()
