# Telegram Media Downloader Bot

A Python Telegram bot for processing supported YouTube and Instagram links where
the user owns the content or has permission to save it.

## Features
- YouTube: MP4 video or MP3 audio option
- Instagram: video option for supported, accessible links
- URL host allowlist, playlist disabled, 45 MB output cap
- Temporary files are deleted after processing
- No cookies, private-account access, DRM, or login bypasses

## Run locally
1. Install Python 3.12+, FFmpeg, and Deno.
2. Create a Telegram bot with `@BotFather` and copy its token.
3. Set `BOT_TOKEN` in your environment.
4. Install dependencies: `pip install -r requirements.txt`
5. Run: `python main.py`

## Cloud deployment on Render
1. Push these files to a GitHub repository.
2. In Render, create **New → Background Worker** and connect the repository.
3. Choose Docker as the runtime / environment (Render detects the Dockerfile).
4. Add environment variable `BOT_TOKEN` with the token from BotFather.
5. Deploy. Check the worker logs; it should say `Bot is starting...`.

A continuously running worker generally requires a paid cloud instance. Check
Render's current pricing before deploying. The worker uses temporary local
storage only; downloaded files are sent to Telegram and then deleted.

## Telegram upload limit
This starter project caps output at 45 MB to leave headroom below the hosted
Telegram Bot API's current 50 MB bot upload limit. Limits can change.

## Important
Platform terms, copyright, privacy, and local law apply. Only download media
you own or are authorized to save, and only where the platform permits it.
This project does not support private/login-protected content, DRM, or bypasses.
