# Personal Digest

Search posts from **RedNote, Instagram, YouTube, and TikTok** in one local library. Personal Digest groups related saves, suggests actions based on your interests, and links each suggestion to its sources.

[![Watch the Personal Digest demo](docs/demo-preview.png)](docs/personal-digest-demo.mp4?raw=1)

[Watch the 37-second demo](docs/personal-digest-demo.mp4?raw=1) · Follow two basketball clips from import to practice drills. The silent, captioned demo uses sample posts and simulated imports.

## Quick start

Requires Python 3.11+ and Node.js 22+ for YouTube extraction. Tested on macOS with Python 3.12 and Node.js 24.

```sh
git clone https://github.com/russellmo945/personal-digest.git
cd personal-digest
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
rednote-dashboard --library data/rednote
```

1. Choose **Edit tags** to set your interests.
2. Choose **Add links** and paste up to 10 public posts. Keep the terminal open during processing.
3. Search or filter the library. Expand a topic to see summaries and **Source text** to check the evidence.

Use a fresh RedNote share message, a direct Instagram post or Reel, a YouTube video or Short, or a full TikTok `@creator/video/ID` link. The dashboard imports individual links without signing in or reading saved folders.

## How it works

| Stage | Method |
| --- | --- |
| [Import](src/rednote_digest/links.py) | Resolve links and deduplicate by platform and post ID. |
| [Extract](src/rednote_digest/enrich.py) | Transcribe audio with Faster Whisper and read up to 32 frames with RapidOCR. |
| [Summarize](src/rednote_digest/report.py) | Select representative excerpts and classify topics with English and Chinese keyword rules. |
| [Recommend](src/rednote_digest/actions.js) | Group matching posts and suggest actions tied to [interest tags](src/rednote_digest/profile.js). |

**Privacy.** Processing runs locally without a hosted LLM. The first transcription may download model weights. Temporary videos are deleted after processing. Keep the SQLite library and HTML report in `data/rednote/` private.

**Limits.** Each video needs a combined MP4 up to 256 MiB and 60 minutes. Galleries use post text. Restricted links may yield only a caption or bookmark. Paste a fresh link to retry.

## Tests

```sh
python -m pip install -e '.[dev]'
python -m pytest -q
node tests/actions.test.cjs
```

Tests use synthetic data and require no social accounts.
