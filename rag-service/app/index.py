import os
from pathlib import Path

from dotenv import load_dotenv
from langchain_google_genai import GoogleGenerativeAIEmbeddings

from app.knowledge import index_sources


def main():
    project_root = Path(__file__).resolve().parents[1]
    load_dotenv(project_root.parent / ".env", override=False)
    api_key = os.environ.get("GOOGLE_API_KEY")
    if not api_key:
        raise SystemExit("GOOGLE_API_KEY must be set")
    source_dir = Path(os.environ.get("KNOWLEDGE_SOURCE_DIR", project_root / "data/sources"))
    index_root = Path(os.environ.get("KNOWLEDGE_INDEX_ROOT", project_root / "data/customer_knowledge"))
    embeddings = GoogleGenerativeAIEmbeddings(
        google_api_key=api_key,
        model=os.environ.get("RAG_EMBEDDING_MODEL", "gemini-embedding-001"),
    )
    name, documents, chunks = index_sources(source_dir, index_root, embeddings)
    print(f"Published {name}: {documents} document(s), {chunks} chunk(s)")


if __name__ == "__main__":
    main()
