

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
    command = [
        FFMPEG, "-i", input_path,
        "-af", "silencedetect=noise=-40dB:d=1.0",
        "-f", "null", "-"
    ]

    result = run_ffmpeg(command)
    log = result.stderr

    duration_match = re.search(
        r"Duration:\s*(\d+):(\d+):([\d.]+)", log
    )

    if not duration_match:
        raise RuntimeError("Не удалось определить длительность видео")

    hours, minutes, seconds = duration_match.groups()
    duration = int(hours) * 3600 + int(minutes) * 60 + float(seconds)

    if "Audio:" not in log:
        return duration, [], False

    silences = []
    silence_start = None

    pattern = r"silence_start:\s*([\d.]+)|silence_end:\s*([\d.]+)"

    for match in re.finditer(pattern, log):
        if match.group(1) is not None:
            silence_start = float(match.group(1))
        elif match.group(2) is not None and silence_start is not None:
            silence_end = float(match.group(2))
            silences.append((silence_start, silence_end))
            silence_start = None

    if silence_start is not None:
        silences.append((silence_start, duration))

    return duration, silences, True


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
    duration, silences, has_audio = detect_silence(input_path)

    segments = make_segments(duration, silences)

    if not segments:
        raise RuntimeError("Не удалось найти участки видео для сохранения")

    if len(segments) == 1 and not silences:
        # Если пауз нет, сохраняем исходный видеопоток без перекодирования.
        command = [
            FFMPEG, "-y", "-i", input_path,
            "-map", "0:v:0", "-map", "0:a?",
            "-c", "copy", "-movflags", "+faststart",
            output_path
        ]
        result = run_ffmpeg(command)

    else:
        filters = []

        for i, (start, end) in enumerate(segments):
            filters.append(
                f"[0:v:0]trim=start={start}:end={end},"
                f"setpts=PTS-STARTPTS[v{i}]"
            )

            if has_audio:
                filters.append(
                    f"[0:a:0]atrim=start={start}:end={end},"
                    f"asetpts=PTS-STARTPTS[a{i}]"
                )

        if has_audio:
            inputs = "".join(
                f"[v{i}][a{i}]" for i in range(len(segments))
            )
            filters.append(
                f"{inputs}concat=n={len(segments)}:v=1:a=1[outv][outa]"
            )
        else:
            inputs = "".join(
                f"[v{i}]" for i in range(len(segments))
            )
            filters.append(
                f"{inputs}concat=n={len(segments)}:v=1:a=0[outv]"
            )

        command = [
            FFMPEG, "-y", "-i", input_path,
            "-filter_complex", ";".join(filters),
            "-map", "[outv]",
        ]

        if has_audio:
            command += ["-map", "[outa]"]

        command += [
            "-c:v", "libx264",
            "-preset", "fast",
            "-crf", "18",
            "-pix_fmt", "yuv420p",
        ]

        if has_audio:
            command += [
                "-c:a", "aac",
                "-b:a", "192k",
            ]

        command += [
            "-map_metadata", "0",
            "-movflags", "+faststart",
            output_path
        ]

        result = run_ffmpeg(command)

    if result.returncode != 0 or not os.path.exists(output_path):
        logging.error("FFmpeg error: %s", result.stderr[-3000:])
        raise RuntimeError("Ошибка обработки видео")


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Привет! Я AI VIDEO EDITOR 🎬\n"
        "Отправь видео — попробую убрать длинные паузы."
    )


async def process_video(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = update.message
    status = await message.reply_text("⏳ Получил видео. Обрабатываю...")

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

            await status.edit_text("🎬 Анализирую паузы и монтирую...")

            edit_video(input_path, output_path)

            await status.edit_text("📤 Отправляю готовое видео...")

            with open(output_path, "rb") as edited:
                await message.reply_video(
                    video=edited,
                    caption="Готово! 🎬 Видео обработано."
                )

            await status.delete()

        except subprocess.TimeoutExpired:
            await status.edit_text(
                "Обработка заняла слишком много времени. Попробуй короткое видео."
            )

        except Exception:
            logging.exception("Video processing error")
            await status.edit_text(
                "Не удалось обработать видео. Попробуй другой ролик."
            )


def main():
    if not TOKEN:
        raise RuntimeError("BOT_TOKEN is not set")

    app = Application.builder().token(TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(
        MessageHandler(filters.VIDEO | filters.Document.VIDEO, process_video)
    )

    app.run_polling()


if __name__ == "__main__":
    main()
