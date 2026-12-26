
import os
import re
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

logging.basicConfig(level=logging.INFO)

TOKEN = os.getenv("BOT_TOKEN")
FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()


def run_ffmpeg(command):
    return subprocess.run(
        command,
        capture_output=True,
        text=True,
        timeout=600
    )


def detect_silence(input_path):
    result = run_ffmpeg([
        FFMPEG, "-i", input_path,
        "-af", "silencedetect=noise=-40dB:d=1.0",
        "-f", "null", "-"
    ])

    log = result.stderr

    match = re.search(
        r"Duration:\s*(\d+):(\d+):([\d.]+)", log
    )

    if not match:
        raise RuntimeError("Не удалось определить длительность видео")

    h, m, s = match.groups()
    duration = int(h) * 3600 + int(m) * 60 + float(s)

    if "Audio:" not in log:
        return duration, []

    silences = []
    silence_start = None

    for item in re.finditer(
        r"silence_start:\s*([\d.]+)|silence_end:\s*([\d.]+)",
        log
    ):
        if item.group(1):
            silence_start = float(item.group(1))
        elif item.group(2) and silence_start is not None:
            silences.append(
                (silence_start, float(item.group(2)))
            )
            silence_start = None

    if silence_start is not None:
        silences.append((silence_start, duration))

    return duration, silences


def make_segments(duration, silences):
    segments = []
    position = 0.0

    for start, end in silences:
        start = max(0.0, min(start, duration))
        end = max(start, min(end, duration))

        if start > position + 0.05:
            segments.append((position, start))

        position = max(position, end)

    if duration > position + 0.05:
        segments.append((position, duration))

    if not silences:
        segments = [(0.0, duration)]

    return segments


def edit_video(input_path, output_path):
    duration, silences = detect_silence(input_path)
    segments = make_segments(duration, silences)

    if not segments:
        raise RuntimeError("Нет подходящих участков видео")

    filters_list = []

    for i, (start, end) in enumerate(segments):
        filters_list.append(
            f"[0:v:0]trim=start={start}:end={end},"
            f"setpts=PTS-STARTPTS,fps=30,split=2[bgraw{i}][fgraw{i}]"
        )

        filters_list.append(
            f"[bgraw{i}]"
            f"scale=1080:1920:force_original_aspect_ratio=increase,"
            f"crop=1080:1920,boxblur=20:10[bg{i}]"
        )

        filters_list.append(
            f"[fgraw{i}]"
            f"scale=1080:1920:force_original_aspect_ratio=decrease[fg{i}]"
        )

        filters_list.append(
            f"[bg{i}][fg{i}]"
            f"overlay=(W-w)/2:(H-h)/2,setsar=1[v{i}]"
        )

        filters_list.append(
            f"[0:a:0]atrim=start={start}:end={end},"
            f"asetpts=PTS-STARTPTS[a{i}]"
        )

    inputs = "".join(
        f"[v{i}][a{i}]" for i in range(len(segments))
    )

    filters_list.append(
        f"{inputs}concat=n={len(segments)}:v=1:a=1[outv][outa]"
    )

    command = [
        FFMPEG, "-y", "-i", input_path,
        "-filter_complex", ";".join(filters_list),
        "-map", "[outv]",
        "-map", "[outa]",
        "-c:v", "libx264",
        "-preset", "fast",
        "-crf", "18",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac",
        "-b:a", "192k",
        "-movflags", "+faststart",
        output_path
    ]

    result = run_ffmpeg(command)

    if result.returncode != 0 or not os.path.exists(output_path):
        logging.error("FFmpeg: %s", result.stderr[-3000:])
        raise RuntimeError("Ошибка монтажа")


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Привет! Я ATF AI VIDEO EDITOR 🎬\n\n"
        "Отправь видео — подготовлю вертикальную версию 9:16."
    )


async def process_video(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = update.message
    status = await message.reply_text("⏳ Получил видео. Начинаю монтаж...")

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

            await status.edit_text(
                "🎬 Создаю вертикальный формат 9:16..."
            )

            edit_video(input_path, output_path)

            await status.edit_text("📤 Отправляю готовое видео...")

            with open(output_path, "rb") as edited:
                await message.reply_video(
                    video=edited,
                    caption="Готово! 🎬 ATF — формат 9:16"
                )

            await status.delete()

        except subprocess.TimeoutExpired:
            await status.edit_text(
                "Видео слишком долго обрабатывается. Попробуй короткий ролик."
            )

        except Exception:
            logging.exception("Video processing error")
            await status.edit_text(
                "Ошибка обработки. Проверь видео или попробуй другое."
            )


def main():
    if not TOKEN:
        raise RuntimeError("BOT_TOKEN is not set")

    app = Application.builder().token(TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(
        MessageHandler(
            filters.VIDEO | filters.Document.VIDEO,
            process_video
        )
    )

    app.run_polling()


if __name__ == "__main__":
    main()
