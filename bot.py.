
import os
import logging
from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    ContextTypes,
    filters,
)

logging.basicConfig(level=logging.INFO)

TOKEN = os.getenv("BOT_TOKEN")


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "🎬 Добро пожаловать в AI VIDEO EDITOR!\n\n"
        "Отправь мне видео, и мы подготовим его к монтажу.\n\n"
        "Возможности проекта:\n"
        "✂️ Удаление пауз\n"
        "📝 Автоматические субтитры\n"
        "🎵 Музыка\n"
        "🎨 Цветокоррекция\n"
        "🎙️ ИИ-озвучка\n"
        "⚡ Эффекты и переходы"
    )


async def video_received(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "🎥 Видео получено!\n"
        "Скоро здесь появится автоматический монтаж."
    )


def main():
    if not TOKEN:
        raise RuntimeError("Не задан BOT_TOKEN в настройках Railway")

    app = Application.builder().token(TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(MessageHandler(filters.VIDEO, video_received))
    app.run_polling()


if __name__ == "__main__":
    main()
