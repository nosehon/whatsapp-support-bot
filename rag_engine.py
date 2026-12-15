import logging
import os
import shutil

import nltk
from pypdf import PdfReader

from langchain_chroma import Chroma
from langchain_core.documents import Document
from langchain_core.messages import SystemMessage
from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate, HumanMessagePromptTemplate
from langchain_core.runnables import RunnablePassthrough
from langchain_google_genai import ChatGoogleGenerativeAI, GoogleGenerativeAIEmbeddings
from langchain_text_splitters import NLTKTextSplitter, RecursiveCharacterTextSplitter


logger = logging.getLogger("rag_system")
NLTK_DATA_PATH = os.path.join(
    os.path.expanduser("~"), ".cache", "rag-system", "nltk_data"
)


def ensure_nltk_data():
    os.makedirs(NLTK_DATA_PATH, mode=0o700, exist_ok=True)
    os.chmod(NLTK_DATA_PATH, 0o700)

    if NLTK_DATA_PATH not in nltk.data.path:
        nltk.data.path.insert(0, NLTK_DATA_PATH)

    for resource in ("punkt", "punkt_tab"):
        try:
            nltk.data.find(f"tokenizers/{resource}", paths=[NLTK_DATA_PATH])
        except LookupError:
            logger.info("Downloading NLTK resource: %s", resource)
            if not nltk.download(
                resource,
                download_dir=NLTK_DATA_PATH,
                quiet=True,
                force=True,
            ):
                raise RuntimeError(f"Could not download NLTK resource: {resource}")
            nltk.data.find(f"tokenizers/{resource}", paths=[NLTK_DATA_PATH])


def create_ai_models(api_key):
    chat_model = ChatGoogleGenerativeAI(
        google_api_key=api_key,
        model="gemini-3.5-flash-lite",
    )
    embedding_model = GoogleGenerativeAIEmbeddings(
        google_api_key=api_key,
        model="gemini-embedding-001",
    )
    return chat_model, embedding_model


def create_retriever(pdf_path, embedding_model, db_path):
    if os.path.exists(db_path):
        logger.info("Removing previous vector store.")
        shutil.rmtree(db_path)
    os.makedirs(db_path, mode=0o700, exist_ok=True)

    reader = PdfReader(pdf_path)
    logger.info("Read PDF pages: %d", len(reader.pages))
    pages = [
        Document(
            page_content=page.extract_text() or "",
            metadata={"source": pdf_path, "page": page_number},
        )
        for page_number, page in enumerate(reader.pages)
    ]
    pages = RecursiveCharacterTextSplitter().split_documents(pages)
    if not pages:
        raise ValueError("No readable text was found in the PDF.")

    chunks = NLTKTextSplitter(chunk_size=1000, chunk_overlap=100).split_documents(
        pages
    )
    if not chunks:
        raise ValueError("No text chunks could be created from the PDF.")

    logger.info("Created PDF text chunks: %d", len(chunks))
    Chroma.from_documents(
        chunks,
        embedding_model,
        persist_directory=db_path,
    )
    db = Chroma(persist_directory=db_path, embedding_function=embedding_model)
    return db.as_retriever(search_kwargs={"k": 5})


def load_retriever(embedding_model, db_path):
    if not os.path.isdir(db_path):
        return None
    db = Chroma(persist_directory=db_path, embedding_function=embedding_model)
    return db.as_retriever(search_kwargs={"k": 5})


def format_docs(docs):
    return "\n\n".join(doc.page_content for doc in docs)


def create_rag_chain(chat_model, retriever):
    chat_template = ChatPromptTemplate.from_messages([
        SystemMessage(content="""You answer questions about the uploaded document.
                    Use only the supplied context. If it does not contain enough
                    information to answer, say that the document does not provide
                    the answer. Do not guess or use outside knowledge. Respond in
                    the same language as the question."""),
        HumanMessagePromptTemplate.from_template("""Answer using the context below.
        Context: {context}
        Question: {question}""")
    ])
    return (
        {"context": retriever | format_docs, "question": RunnablePassthrough()}
        | chat_template
        | chat_model
        | StrOutputParser()
    )
