# Personal Digest

Turn saved posts from **Instagram, RedNote, TikTok, and YouTube** into a searchable library of ideas to try. A search for *basketball*, for example, can bring together ball-handling drills and recovery routines. Each suggestion links to the posts behind it.

## Demo

https://github.com/user-attachments/assets/086b3fe1-1730-4394-8e1b-728c9e2a228f

**39 seconds · Silent with captions** · [Download the MP4](docs/personal-digest-demo.mp4)

The tour uses a sample library and a simulated import. It shows how to filter by interest, compare two summaries, inspect the transcript, and open the [original YouTube tutorial](https://www.youtube.com/watch?v=6XjVEr3Nk4E). The final YouTube shot uses an earlier capture of that tutorial.

## Why I built this

I save ideas across several apps, from basketball drills to recipes. When I’m planning a practice session, I want to see which drills I’ve saved and what each one helps me improve. I built Personal Digest to answer that question without having to replay every video.

## Quick start

Requires Python 3.11+ and Node.js 22+. Tested on macOS with Python 3.12 and Node.js 24. Node runs the local matching rules and supports YouTube extraction.

```sh
git clone https://github.com/russellmo945/personal-digest.git
cd personal-digest
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
personal-digest
```

Keep the terminal open while using the dashboard. The default library remains in `data/rednote` so existing saves stay available. The first transcription may download model weights.

1. **Edit tags** to set your interests. A post can match more than one. **Other** collects posts with no interest matches.
2. **Add links** accepts up to 10 public posts at a time. Paste a RedNote share message, an Instagram post or Reel, a YouTube video or Short, or a TikTok `@creator/video/ID` link.
3. **What to try today** features an idea that rotates by day. Browse with the arrows, or narrow the digest using search, the interest sidebar, and the platform and format filters. On smaller screens, use the topic picker.
4. **View sources** opens the supporting posts. Select a title to jump to its summary, then expand **Source text** or open the original post.

## How it works

| Stage | Implementation |
| --- | --- |
| [Import](src/personal_digest/links.py) | Normalize share links and deduplicate by platform and post ID. |
| [Extract](src/personal_digest/enrich.py) | Transcribe speech with Faster Whisper and read text from up to 32 frames with RapidOCR. |
| [Summarize](src/personal_digest/report.py) | Select representative excerpts and classify topics with English and Chinese keyword rules. |
| [Recommend](src/personal_digest/actions.js) | Match [interest tags](src/personal_digest/profile.js), group related actions, and retain source references. |
| [Search](src/personal_digest/catalog.py) | Cache summaries and matches in SQLite. Use FTS5 trigram search when available and load summaries in pages of 24. |

### Performance

In one local test, the indexed dashboard reopened in **0.24 seconds** with 10,000 rows. The test repeated 1,000 real post records ten times using titles and captions. It excluded browser startup, network retrieval, and media processing. See [benchmark methods, limitations, and reproduction steps](docs/performance.md).

### Privacy and limits

- The dashboard imports individual links without signing in to social accounts or reading saved folders. Processing runs locally without a hosted LLM. Imports still contact the source platforms.
- Temporary media is removed after processing. The SQLite library retains source references, text, and analysis. **Save offline report** creates a self-contained `report.html`. Keep both files private.
- Video processing requires an accessible combined MP4 up to 256 MiB and 60 minutes. Galleries use post text. Restricted posts may yield only a caption or bookmark. Try a fresh share link if access expires.

## Tests

```sh
python -m pip install -e '.[dev]'
python -m pytest -q
node tests/actions.test.cjs
```

Tests use synthetic data and require no social accounts.
