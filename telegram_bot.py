import asyncio
import logging
import os
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory

from dotenv import load_dotenv
import httpx
from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes, MessageHandler, filters

from rag_engine import (
    create_ai_models,
    create_rag_chain,
    ensure_nltk_data,
    load_retriever,
)


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("rag_system.telegram")
PROJECT_ROOT = Path(__file__).resolve().parent
CHROMA_DB_ROOT = PROJECT_ROOT / "chroma_db_telegram"
INDEX_ROOT = CHROMA_DB_ROOT / "customer_knowledge"
ACTIVE_INDEX_FILE = INDEX_ROOT / "active_index"
MAX_TELEGRAM_FILE_SIZE = 20 * 1024 * 1024
TELEGRAM_MESSAGE_LIMIT = 4000


def parse_admin_ids(value):
    if not value:
        raise ValueError("TELEGRAM_ADMIN_IDS must contain at least one Telegram user ID.")

    try:
        admin_ids = {int(item.strip()) for item in value.split(",")}
    except ValueError as error:
        raise ValueError(
            "TELEGRAM_ADMIN_IDS must be a comma-separated list of numeric IDs."
        ) from error

    if not admin_ids or any(admin_id <= 0 for admin_id in admin_ids):
        raise ValueError("Telegram admin IDs must be positive integers.")
    return admin_ids


def is_admin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    return user is not None and user.id in context.application.bot_data["admin_ids"]


def get_active_index_path():
    try:
        index_name = ACTIVE_INDEX_FILE.read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        return None

    if not index_name.startswith("index-") or Path(index_name).name != index_name:
        raise ValueError("The active Telegram knowledge base pointer is invalid.")
    return INDEX_ROOT / index_name


def load_customer_retriever(embedding_model):
    index_path = get_active_index_path()
    if index_path is None:
        return None
    if not index_path.is_dir():
        raise FileNotFoundError("The active Telegram knowledge base index is missing.")

    retriever = load_retriever(embedding_model, str(index_path))
    if retriever is None:
        raise RuntimeError("The active Telegram knowledge base could not be loaded.")
    return retriever


async def refresh_customer_retriever(context):
    """Reload the retriever when another process publishes a shared index."""
    bot_data = context.application.bot_data
    index_lock = bot_data.get("index_lock")
    if index_lock is None:
        index_lock = asyncio.Lock()
        bot_data["index_lock"] = index_lock

    async with index_lock:
        while True:
            try:
                active_path = get_active_index_path()
            except Exception as error:
                bot_data["retriever"] = None
                logger.error(
                    "Could not read the shared customer index pointer (%s).",
                    type(error).__name__,
                )
                return None

            active_name = active_path.name if active_path is not None else None
            if active_name == bot_data.get("active_index_name"):
                return bot_data.get("retriever")
            if active_path is None:
                bot_data["active_index_name"] = None
                bot_data["retriever"] = None
                return None
            if not active_path.is_dir():
                bot_data["retriever"] = None
                logger.error("The active shared customer index is unavailable.")
                return None

            try:
                retriever = await asyncio.to_thread(
                    load_retriever,
                    bot_data["embedding_model"],
                    str(active_path),
                )
            except Exception as error:
                bot_data["retriever"] = None
                logger.error(
                    "Could not load the shared customer index (%s).",
                    type(error).__name__,
                )
                return None
            if retriever is None:
                bot_data["retriever"] = None
                logger.error("The active shared customer index could not be loaded.")
                return None

            try:
                current_path = get_active_index_path()
            except Exception as error:
                bot_data["retriever"] = None
                logger.error(
                    "Could not recheck the shared customer index pointer (%s).",
                    type(error).__name__,
                )
                return None
            if current_path != active_path:
                continue

            bot_data["active_index_name"] = active_name
            bot_data["retriever"] = retriever
            logger.info("Reloaded the shared customer knowledge base.")
            return retriever


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = update.effective_message
    if message is None:
        return

    if is_admin(update, context):
        await message.reply_text(
            "¡Hola! Envíame el PDF de la empresa para cargarlo o reemplazarlo. "
            "Los clientes podrán hacer preguntas sobre ese documento."
        )
    else:
        await message.reply_text(
            "¡Hola! Soy el asistente de atención al cliente. "
            "Envíame tu pregunta y responderé con la información disponible."
        )


async def show_user_id(update: Update, _context: ContextTypes.DEFAULT_TYPE):
    message = update.effective_message
    user = update.effective_user
    if message is not None and user is not None:
        admin_status = "Sí" if is_admin(update, _context) else "No"
        await message.reply_text(
            f"Tu ID de Telegram es: {user.id}\n"
            f"¿Puede cargar documentos?: {admin_status}"
        )


async def handle_pdf(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = update.effective_message
    document = message.document if message else None
    if message is None or document is None:
        return

    if not is_admin(update, context):
        await message.reply_text(
            "Solo el administrador puede cargar o cambiar los documentos del asistente."
        )
        return

    filename = document.file_name or ""
    if not filename.lower().endswith(".pdf"):
        await message.reply_text("Por favor, envía el documento en formato PDF.")
        return
    if document.file_size and document.file_size > MAX_TELEGRAM_FILE_SIZE:
        await message.reply_text("El PDF supera el límite de descarga de Telegram (20 MB).")
        return

    await message.reply_text("Recibí el PDF. Estoy procesándolo para todos los clientes...")

    try:
        with TemporaryDirectory(prefix="rag-telegram-") as temp_dir:
            pdf_path = Path(temp_dir) / "document.pdf"
            telegram_file = await context.bot.get_file(document.file_id)
            await telegram_file.download_to_drive(custom_path=str(pdf_path))
            shared_secret = os.environ.get("RAG_SHARED_SECRET")
            if not shared_secret:
                raise RuntimeError("RAG_SHARED_SECRET is not configured")
            service_url = os.environ.get("RAG_BASE_URL", "http://127.0.0.1:8000").rstrip("/")
            async with httpx.AsyncClient(timeout=httpx.Timeout(300.0, connect=2.0)) as client:
                response = await client.post(
                    f"{service_url}/index",
                    headers={"X-RAG-Shared-Secret": shared_secret},
                    files={
                        "file": (
                            filename,
                            pdf_path.read_bytes(),
                            "application/pdf",
                        )
                    },
                )
            response.raise_for_status()
            published = response.json()
            await refresh_customer_retriever(context)

        logger.info("Administrator published the shared customer knowledge index.")
        await message.reply_text(
            f"PDF listo ({published.get('chunks', 0)} fragmentos). "
            "Desde ahora todos los clientes pueden preguntarme sobre él."
        )
    except Exception as error:
        logger.error("PDF processing failed (%s).", type(error).__name__)
        await message.reply_text(
            "No pude procesar ese PDF. La versión anterior se conserva; "
            "revisa los logs del proceso del bot."
        )


async def handle_question(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = update.effective_message
    if message is None or not message.text:
        return

    retriever = await refresh_customer_retriever(context)
    if retriever is None:
        await message.reply_text(
            "El asistente todavía no tiene documentos configurados. "
            "Inténtalo de nuevo más tarde."
        )
        return

    try:
        await message.reply_text("Buscando en la información de la empresa...")
        chain = create_rag_chain(
            context.application.bot_data["chat_model"],
            retriever,
        )
        loop = asyncio.get_running_loop()
        answer = await loop.run_in_executor(
            None,
            partial(chain.invoke, message.text),
        )
        for start_index in range(0, len(answer), TELEGRAM_MESSAGE_LIMIT):
            await message.reply_text(
                answer[start_index : start_index + TELEGRAM_MESSAGE_LIMIT]
            )
        logger.info("Answered a customer question using the shared knowledge base.")
    except Exception as error:
        logger.error("Answer generation failed (%s).", type(error).__name__)
        await message.reply_text(
            "No pude generar una respuesta. Inténtalo de nuevo más tarde."
        )


async def handle_unexpected_error(_update: object, context: ContextTypes.DEFAULT_TYPE):
    if context.error:
        logger.error(
            "Unhandled Telegram update error (%s) for update type %s.",
            type(context.error).__name__,
            type(_update).__name__,
        )


def main():
    load_dotenv(PROJECT_ROOT / ".env", override=False)
    telegram_token = os.environ.get("TELEGRAM_BOT_TOKEN")
    google_api_key = os.environ.get("GOOGLE_API_KEY")
    admin_ids_value = os.environ.get("TELEGRAM_ADMIN_IDS")
    missing = [
        name
        for name, value in (
            ("TELEGRAM_BOT_TOKEN", telegram_token),
            ("GOOGLE_API_KEY", google_api_key),
        )
        if not value
    ]
    if missing:
        raise SystemExit(
            "Missing environment variable(s): " + ", ".join(missing)
        )

    try:
        admin_ids = parse_admin_ids(admin_ids_value) if admin_ids_value else set()
    except ValueError as error:
        raise SystemExit(str(error)) from error

    ensure_nltk_data()
    chat_model, embedding_model = create_ai_models(google_api_key)
    application = Application.builder().token(telegram_token).build()
    application.bot_data["admin_ids"] = admin_ids
    application.bot_data["chat_model"] = chat_model
    application.bot_data["embedding_model"] = embedding_model
    application.bot_data["index_lock"] = asyncio.Lock()
    if not admin_ids:
        logger.warning(
            "No Telegram admins configured; PDF uploads are disabled. "
            "Send /id to the bot to find your user ID."
        )

    INDEX_ROOT.mkdir(parents=True, mode=0o700, exist_ok=True)
    os.chmod(INDEX_ROOT, 0o700)
    application.bot_data["active_index_name"] = None
    try:
        retriever = load_customer_retriever(embedding_model)
        application.bot_data["retriever"] = retriever
        if retriever is None:
            logger.info("No shared customer PDF is configured yet.")
        else:
            active_path = get_active_index_path()
            application.bot_data["active_index_name"] = (
                active_path.name if active_path is not None else None
            )
            logger.info("Loaded the shared customer knowledge base.")
    except Exception as error:
        application.bot_data["retriever"] = None
        logger.error(
            "Could not load the customer knowledge base (%s).",
            type(error).__name__,
        )

    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("id", show_user_id))
    application.add_handler(MessageHandler(filters.Document.ALL, handle_pdf))
    application.add_handler(
        MessageHandler(filters.TEXT & ~filters.COMMAND, handle_question)
    )
    application.add_error_handler(handle_unexpected_error)

    logger.info("Telegram customer support bot started with long polling.")
    application.run_polling()


if __name__ == "__main__":
    main()
