import hmac
import os
from pathlib import Path
import shutil
import tempfile

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, File, Header, HTTPException, UploadFile
from fastapi.responses import JSONResponse
from langchain_google_genai import ChatGoogleGenerativeAI, GoogleGenerativeAIEmbeddings

from app.answering import answer_question
from app.knowledge import build_snapshot, publish_snapshot, active_index_name
from app.schemas import IndexResponse, QueryRequest, QueryResponse


PROJECT_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(PROJECT_ROOT.parent / ".env", override=False)
INDEX_ROOT = Path(os.environ.get("KNOWLEDGE_INDEX_ROOT", PROJECT_ROOT / "data/customer_knowledge"))
SOURCE_DIR = Path(os.environ.get("KNOWLEDGE_SOURCE_DIR", PROJECT_ROOT / "data/sources"))
MAX_UPLOAD_BYTES = 20 * 1024 * 1024
app = FastAPI(title="Local Support RAG", docs_url=None, redoc_url=None)


def require_shared_secret(x_rag_shared_secret: str | None = Header(default=None)):
    expected = os.environ.get("RAG_SHARED_SECRET", "")
    if not expected or not x_rag_shared_secret or not hmac.compare_digest(
        x_rag_shared_secret.encode("utf-8"), expected.encode("utf-8")
    ):
        raise HTTPException(status_code=401, detail="Unauthorized")


def _models():
    api_key = os.environ.get("GOOGLE_API_KEY")
    if not api_key:
        raise HTTPException(status_code=503, detail="Answer service is not configured")
    chat = ChatGoogleGenerativeAI(
        google_api_key=api_key,
        model=os.environ.get("RAG_CHAT_MODEL", "gemini-3.5-flash-lite"),
    )
    embeddings = GoogleGenerativeAIEmbeddings(
        google_api_key=api_key,
        model=os.environ.get("RAG_EMBEDDING_MODEL", "gemini-embedding-001"),
    )
    return chat, embeddings


@app.get("/health")
def health():
    return {"status": "ok", "configured": bool(os.environ.get("RAG_SHARED_SECRET"))}


@app.post("/query", response_model=QueryResponse, dependencies=[Depends(require_shared_secret)])
def query(request: QueryRequest):
    try:
        chat, embeddings = _models()
        result = answer_question(request, chat, embeddings, INDEX_ROOT)
        return QueryResponse.model_validate(result)
    except HTTPException:
        raise
    except Exception as error:
        # Do not return vendor messages, customer content, or credentials.
        raise HTTPException(status_code=503, detail="Answer service temporarily unavailable") from error


@app.post("/index", response_model=IndexResponse, dependencies=[Depends(require_shared_secret)])
async def index_document(file: UploadFile = File(...)):
    filename = Path(file.filename or "document").name
    suffix = Path(filename).suffix.lower()
    if suffix not in {".pdf", ".txt"} or filename in {".", ".."} or len(filename) > 255:
        raise HTTPException(status_code=415, detail="Only PDF and UTF-8 text files are supported")
    contents = await file.read(MAX_UPLOAD_BYTES + 1)
    if not contents or len(contents) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Document must be between 1 byte and 20 MB")

    SOURCE_DIR.mkdir(parents=True, exist_ok=True)
    INDEX_ROOT.mkdir(parents=True, exist_ok=True)
    staged_path = None
    candidate_name = None
    published = False
    telegram_dir = SOURCE_DIR / "telegram"
    telegram_dir.mkdir(parents=True, exist_ok=True)
    installed_path = telegram_dir / filename
    backup_path = telegram_dir / f".previous-{filename}.backup"
    had_previous = installed_path.exists()
    if had_previous:
        shutil.copy2(installed_path, backup_path)

    try:
        with tempfile.NamedTemporaryFile(dir=SOURCE_DIR, prefix=".upload-", suffix=suffix, delete=False) as staged:
            staged.write(contents)
            staged_path = Path(staged.name)
        _, embedding_model = _models()
        inputs = [
            (path, path.relative_to(SOURCE_DIR).as_posix())
            for path in sorted(SOURCE_DIR.rglob("*"))
            if path.is_file()
            and path.suffix.lower() in {".pdf", ".txt"}
            and telegram_dir not in path.parents
        ]
        inputs.append((staged_path, f"telegram/{filename}"))
        candidate_name, document_count, chunk_count = build_snapshot(
            inputs, INDEX_ROOT, embedding_model
        )
        response = IndexResponse(
            status="indexed",
            index=candidate_name,
            documents=document_count,
            chunks=chunk_count,
        )
        # Keep the source file available for the local indexing CLI, then atomically publish.
        os.replace(staged_path, installed_path)
        staged_path = None
        publish_snapshot(INDEX_ROOT, candidate_name)
        published = True
        try:
            for path in telegram_dir.iterdir():
                if path != installed_path and path.is_file():
                    path.unlink()
        except OSError:
            pass
        try:
            backup_path.unlink(missing_ok=True)
        except OSError:
            pass
        return response
    except HTTPException:
        raise
    except Exception as error:
        if not published:
            if candidate_name:
                shutil.rmtree(INDEX_ROOT / candidate_name, ignore_errors=True)
            if had_previous and backup_path.exists():
                os.replace(backup_path, installed_path)
            elif installed_path.exists() and not had_previous:
                installed_path.unlink()
        raise HTTPException(status_code=422, detail="Document could not be indexed") from error
    finally:
        if staged_path is not None:
            staged_path.unlink(missing_ok=True)
        if published and backup_path.exists():
            try:
                backup_path.unlink(missing_ok=True)
            except OSError:
                pass
