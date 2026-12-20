import logging
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from dotenv import load_dotenv
import httpx
from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes, MessageHandler, filters

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("rag_system.telegram")
PROJECT_ROOT = Path(__file__).resolve().parent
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

    try:
        service_url = os.environ.get("RAG_BASE_URL", "http://127.0.0.1:8000").rstrip("/")
        async with httpx.AsyncClient(timeout=180) as client:
            response = await client.post(f"{service_url}/query",
                headers={"X-RAG-Shared-Secret": os.environ["RAG_SHARED_SECRET"]},
                json={"request_id": str(update.update_id), "question": message.text[:3000]})
        response.raise_for_status()
        result = response.json()
        answer = result["answer"] if result["status"] == "answered" else "No encontré esa información en los documentos."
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
    admin_ids_value = os.environ.get("TELEGRAM_ADMIN_IDS")
    missing = [
        name
        for name, value in (
            ("TELEGRAM_BOT_TOKEN", telegram_token),
            ("RAG_SHARED_SECRET", os.environ.get("RAG_SHARED_SECRET")),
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

    application = Application.builder().token(telegram_token).build()
    application.bot_data["admin_ids"] = admin_ids
    if not admin_ids:
        logger.warning(
            "No Telegram admins configured; PDF uploads are disabled. "
            "Send /id to the bot to find your user ID."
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
