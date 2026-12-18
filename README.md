# Personal digest

A local dashboard for individual RedNote, Instagram, YouTube and TikTok shares. Paste links, organize saves by topic, and search captions, speech and on-screen text. The dashboard requires no social login or hosted LLM.

## Start

Use Python 3.11 or newer. For YouTube, put Node.js 22 or newer on PATH. This setup was tested with Python 3.12 and Node.js 24. From this directory, run

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
rednote-dashboard --library data/rednote
```

1. Choose **+ Add links**. Paste up to ten shares across all four platforms together, including surrounding text. For RedNote, copy a fresh share via 分享 → 复制链接. Instagram supports direct Reel, post and TV permalinks. Use YouTube watch, Shorts or youtu.be links and full TikTok @creator/video/ID links. YouTube playlist parameters are discarded. Short TikTok redirect links are unsupported.
2. Choose **Import links**. Leave the local server running. Check each result. Paste a fresh link to retry unavailable content. The importer preserves first-seen dates and skips finished videos.
3. Choose **Edit tags** to update interests. The displayed tags are labels. Use the dropdown by the search field to filter. Expand summaries and **Source text** for evidence. RedNote post QR codes open individual posts in the app.
4. Control-C stops the local server. Reopen it with the same command. Each launch creates a new local address.

## Processing and privacy

The dashboard reads public mobile share pages for RedNote and public metadata and yt-dlp video formats for Instagram. The YouTube and TikTok adapters use yt-dlp to resolve and transfer a single public MP4 within the same session. These unofficial integrations depend on the sites' current public responses. A missing post, login requirement or expired share may leave only text, a bookmark or a failed import. The app does not read your Saved folders.

All four sources use the same video processor. It temporarily loads a direct MP4 up to 256 MiB and 60 minutes, measures audio levels, runs local Faster Whisper and samples up to 32 frames with RapidOCR. The first run can fetch the Whisper base model. Temporary clips are removed after processing, including handled failures. Images and multi-item galleries use available post text. Separate audio/video streams and playlists are unsupported. OCR can miss quick subtitles and transcription can mistake lyrics for speech.

The report selects representative source lines. Optional reviewed summaries are tied to their evidence. Bilingual rules suggest actions and match interests. Check the source before relying on an excerpt or suggestion.

Keep the private SQLite database, HTML snapshot, backups and model cache out of version control. The snapshot includes source text and interests. Offline edits stay in the current browser. Run the live dashboard to update the database.

## Other commands

```sh
rednote-report --library data/rednote
rednote-report --library data/rednote fitness
python -m pytest -q
node tests/actions.test.cjs
```

The separate legacy `rednote-sync` CLI still supports an authenticated RedNote collection import. The dashboard never invokes it. Tests use synthetic data and require no account.
