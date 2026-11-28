import asyncio
import io
import logging
import os
import re
import tempfile
from pathlib import Path
from urllib.parse import urlparse

import yt_dlp
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

logging.basicConfig(
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    level=os.getenv("LOG_LEVEL", "INFO"),
)
logger = logging.getLogger("media_bot")

BOT_TOKEN = os.getenv("BOT_TOKEN")
MAX_BYTES = 45 * 1024 * 1024  # Stay below Telegram's hosted Bot API upload limit.
ALLOWED_HOSTS = {
    "youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com",
    "youtu.be", "instagram.com", "www.instagram.com",
}
DOWNLOAD_SEMAPHORE = asyncio.Semaphore(2)
URL_RE = re.compile(r"https?://[^\s<>]+")


def validate_url(raw_url: str) -> str:
    """Accept only supported public YouTube/Instagram URL hosts."""
    url = raw_url.strip().rstrip(".,!?)\"]}")
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()

    if parsed.scheme != "https" or host not in ALLOWED_HOSTS:
        raise ValueError("Please send a valid HTTPS YouTube or Instagram link.")
    if parsed.username or parsed.password:
        raise ValueError("That link format is not supported.")
    return url


def download_media(url: str, mode: str) -> tuple[bytes, str]:
    """
    Download content only where the user has permission and platform rules allow.
    Does not use account cookies, private-account access, DRM, or login bypasses.
    """
    with tempfile.TemporaryDirectory(prefix="tg_media_") as temp_dir:
        options = {
            "outtmpl": str(Path(temp_dir) / "%(title).80s.%(ext)s"),
            "noplaylist": True,
            "max_filesize": MAX_BYTES,
            "restrictfilenames": True,
            "quiet": True,
            "no_warnings": True,
            "retries": 2,
            "socket_timeout": 25,
        }

        if mode == "audio":
            options.update({
                "format": "bestaudio/best",
                "postprocessors": [{
                    "key": "FFmpegExtractAudio",
                    "preferredcodec": "mp3",
                    "preferredquality": "192",
                }],
            })
        else:
            options.update({
                "format": "best[ext=mp4]/best",
                "merge_output_format": "mp4",
            })

        with yt_dlp.YoutubeDL(options) as ydl:
            ydl.download([url])

        candidates = [
            p for p in Path(temp_dir).iterdir()
            if p.is_file() and not p.name.endswith((".part", ".ytdl"))
        ]
        if not candidates:
            raise RuntimeError("No media file was produced.")

        output = max(candidates, key=lambda p: p.stat().st_mtime)
        size = output.stat().st_size
        if size > MAX_BYTES:
            raise RuntimeError("The finished file is larger than the 45 MB bot limit.")

        return output.read_bytes(), output.name


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(
        "👋 Welcome to Media Downloader!\n\n"
        "Send a supported YouTube or Instagram link.\n"
        "For YouTube, choose Video or MP3. For Instagram, choose Video.\n\n"
        "Only download content you own or are authorized to save. "
        "Private/login-protected content and DRM are not supported.\n\n"
        "Commands: /start /help /cancel"
    )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(
        "How to use:\n"
        "1. Send a YouTube or Instagram URL.\n"
        "2. Choose the available format.\n"
        "3. Wait while the bot processes it.\n\n"
        "Files must be under 45 MB. Playlists and private/login-protected "
        "content are not supported."
    )


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    context.user_data.pop("pending_url", None)
    await update.message.reply_text("Cancelled. Send another link whenever you're ready.")


async def receive_link(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    text = update.message.text or ""
    match = URL_RE.search(text)
    if not match:
        await update.message.reply_text("Please send a YouTube or Instagram link.")
        return

    try:
        url = validate_url(match.group(0))
    except ValueError as exc:
        await update.message.reply_text(str(exc))
        return

    context.user_data["pending_url"] = url
    host = urlparse(url).hostname or ""
    if "instagram.com" in host:
        keyboard = [[InlineKeyboardButton("🎬 Download video", callback_data="video")]]
    else:
        keyboard = [[
            InlineKeyboardButton("🎬 Video (MP4)", callback_data="video"),
            InlineKeyboardButton("🎵 Audio (MP3)", callback_data="audio"),
        ]]

    await update.message.reply_text(
        "Link received. Choose the format:",
        reply_markup=InlineKeyboardMarkup(keyboard),
    )


async def handle_choice(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()

    url = context.user_data.get("pending_url")
    if not url:
        await query.edit_message_text("Please send the link again.")
        return

    mode = query.data
    if mode not in {"video", "audio"}:
        await query.edit_message_text("Unknown format. Please send the link again.")
        return

    if mode == "audio" and "youtube.com" not in (urlparse(url).hostname or "") and \
            (urlparse(url).hostname or "") != "youtu.be":
        await query.edit_message_text("MP3 extraction is offered for YouTube links only.")
        return

    context.user_data.pop("pending_url", None)
    status = await query.edit_message_text("⏳ Processing your link…")

    try:
        async with DOWNLOAD_SEMAPHORE:
            data, filename = await asyncio.to_thread(download_media, url, mode)

        stream = io.BytesIO(data)
        stream.name = filename
        caption = "Downloaded. Please respect the creator's rights."

        if mode == "audio":
            await query.message.reply_audio(
                audio=stream,
                filename=filename,
                caption=caption,
                read_timeout=120,
                write_timeout=120,
                connect_timeout=30,
            )
        elif filename.lower().endswith(".mp4"):
            await query.message.reply_video(
                video=stream,
                filename=filename,
                caption=caption,
                supports_streaming=True,
                read_timeout=120,
                write_timeout=120,
                connect_timeout=30,
            )
        else:
            await query.message.reply_document(
                document=stream,
                filename=filename,
                caption=caption,
                read_timeout=120,
                write_timeout=120,
                connect_timeout=30,
            )

        await status.delete()
    except Exception as exc:
        logger.warning("Media processing failed: %s", exc)
        message = str(exc)
        if "larger than" in message or "maximum file size" in message.lower():
            user_message = "That file is too large. Please try a shorter or lower-quality version."
        else:
            user_message = (
                "I couldn't process that link. It may be unavailable, restricted, "
                "unsupported, or blocked by the platform. Please check the link "
                "and your permission to download it."
            )
        await status.edit_text(user_message)


def main() -> None:
    if not BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN environment variable is missing.")

    app = Application.builder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("cancel", cancel))
    app.add_handler(CallbackQueryHandler(handle_choice, pattern="^(video|audio)$"))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, receive_link))

    logger.info("Bot is starting...")
    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()
