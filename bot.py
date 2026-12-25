
import os
import subprocess
import tempfile
import logging

import imageio_ffmpeg
from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    ContextTypes,
    filters,
)

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)

TOKEN = os.getenv("BOT_TOKEN")
FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Привет! Я AI VIDEO EDITOR 🎬\n\n"
        "Отправь мне видео — я попробую убрать длинные паузы."
    )


async def process_video(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = update.message
    status = await message.reply_text("⏳ Получил видео. Начинаю обработку...")

    with tempfile.TemporaryDirectory() as temp_dir:
        input_path = os.path.join(temp_dir, "input.mp4")
        output_path = os.path.join(temp_dir, "edited.mp4")

        try:
            video = message.video or message.document
            if not video:
                await status.edit_text("Не удалось прочитать видео.")
                return

            file = await context.bot.get_file(video.file_id)
            await file.download_to_drive(input_path)

            await status.edit_text("🎬 Удаляю длинные паузы...")

            command = [
                FFMPEG,
                "-y",
                "-i", input_path,
                "-vf", "fps=30",
                "-af", "silenceremove=start_periods=1:start_duration=0.5:start_threshold=-40dB:stop_periods=-1:stop_duration=1.0:stop_threshold=-40dB",
                "-c:v", "libx264",
                "-preset", "veryfast",
                "-crf", "23",
                "-c:a", "aac",
                "-b:a", "128k",
                "-movflags", "+faststart",
                output_path,
            ]

            result = subprocess.run(
                command,
                capture_output=True,
                text=True,
                timeout=600,
            )

            if result.returncode != 0 or not os.path.exists(output_path):
                logging.error("FFmpeg error: %s", result.stderr[-3000:])
                await status.edit_text(
                    "Не получилось обработать это видео. "
                    "Попробуй отправить другой ролик."
                )
                return

            await status.edit_text("📤 Отправляю готовое видео...")

            with open(output_path, "rb") as edited:
                await message.reply_video(
                    video=edited,
                    caption="Готово! 🎬 Первая версия монтажа завершена."
                )

            await status.delete()

        except subprocess.TimeoutExpired:
            await status.edit_text("Видео слишком долго обрабатывается. Попробуй ролик покороче.")
        except Exception:
            logging.exception("Video processing error")
            await status.edit_text("Произошла ошибка при обработке видео.")


def main():
    if not TOKEN:
        raise RuntimeError("BOT_TOKEN is not set")

    app = Application.builder().token(TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(MessageHandler(filters.VIDEO | filters.Document.VIDEO, process_video))
    app.run_polling()


if __name__ == "__main__":
    main()
