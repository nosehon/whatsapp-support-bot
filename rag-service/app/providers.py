import os
from pathlib import Path
from urllib.parse import quote

import httpx

from langchain_google_genai import ChatGoogleGenerativeAI, GoogleGenerativeAIEmbeddings


def local():
    return os.getenv("BOT_MODE", "rails_gemini") == "n8n_ollama"


def index_directory(root):
    if local():
        model = os.getenv("OLLAMA_EMBEDDING_MODEL", "embeddinggemma")
        return Path(root) / ("ollama-" + quote(model, safe=""))
    model = os.getenv("RAG_EMBEDDING_MODEL", "gemini-embedding-001")
    if model == "gemini-embedding-001":
        return Path(root)
    return Path(root) / ("gemini-" + quote(model, safe=""))


def embeddings():
    if local():
        from langchain_ollama import OllamaEmbeddings
        return OllamaEmbeddings(base_url=os.environ["OLLAMA_HOST"],
                                model=os.getenv("OLLAMA_EMBEDDING_MODEL", "embeddinggemma"))
    return GoogleGenerativeAIEmbeddings(google_api_key=os.environ["GOOGLE_API_KEY"],
                                        model=os.getenv("RAG_EMBEDDING_MODEL", "gemini-embedding-001"))


def missing_local_models():
    response = httpx.get(os.environ["OLLAMA_HOST"].rstrip("/") + "/api/tags", timeout=4)
    response.raise_for_status()
    installed = {item["name"] for item in response.json()["models"]}
    required = [os.getenv("OLLAMA_CHAT_MODEL", "qwen3.5:4b"),
                os.getenv("OLLAMA_EMBEDDING_MODEL", "embeddinggemma")]
    return [name for name in required if name not in installed and name + ":latest" not in installed]


def models():
    if local():
        from langchain_ollama import ChatOllama
        chat = ChatOllama(base_url=os.environ["OLLAMA_HOST"],
                          model=os.getenv("OLLAMA_CHAT_MODEL", "qwen3.5:4b"), temperature=0)
    else:
        chat = ChatGoogleGenerativeAI(google_api_key=os.environ["GOOGLE_API_KEY"],
                                      model=os.getenv("RAG_CHAT_MODEL", "gemini-3.5-flash-lite"))
    return chat, embeddings()
