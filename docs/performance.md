# Dashboard performance

The local dashboard uses SQLite to cache summaries, classifications, interest matches, movement labels and the evidence needed to group actions. The live view sends one compact entry per post, preserving library-wide counts and filters. It fetches up to 24 summary cards or source titles at a time. Full evidence and QR images load separately on demand.

## Daily Digest dashboard

A single run on a Mac used 1,000 distinct public post records repeated ten times with separate IDs. Each platform contributed 2,500 rows. The records contained titles and available descriptions, captions or tags, with no transcripts or OCR. Indexing took 4.37 seconds. Reopening the indexed dashboard through the local server took 0.243 seconds with Qt WebEngine already running. The live HTML was 3.88 MB.

Across five trials in that session, the median Fitness filter took 3 ms and a search for “fitness” took 108 ms, including a 90 ms typing delay. The interest filter returned 1,520 records and text search returned 1,530. They cover different fields. This checks responsiveness on repeated records. It does not establish categorization accuracy or timings for 10,000 distinct videos.

## Earlier measurements with transcripts

These measurements used the previous interface with separate topic and interest filters.

The comparison used the same 13 video records repeated under unique IDs, with equal numbers from each platform and review overrides removed. All work used isolated copies. These are scale tests of software behavior. They do not measure recognition quality or performance on 10,000 independently collected videos.

| Metric | 1,000 videos | 10,000 videos |
| --- | ---: | ---: |
| Previous launch estimate | 4.19 s | 47.89 s |
| Initial index build, one run | 2.61 s | 25.74 s |
| Reopen with the index ready, median of three runs | 0.069 s | 0.285 s |
| Previous HTML size | 8.78 MB | 87.32 MB |
| Live HTML size | 0.62 MB | 5.84 MB |
| Fitness interest filter | 1 ms | 4 ms |
| YouTube platform filter | 1 ms | 2 ms |
| Fitness topic filter | 1 ms | 3 ms |
| Video format filter | 3 ms | 7 ms |
| Search for “fitness” | 108 ms | 110 ms |
| Add and index one new text post, one run | 37 ms | 51 ms |

The old estimate sums separately timed startup snapshot, live HTML generation and a browser file load under revision 33b48da. The new measurements time Dashboard construction, the local HTTP server and a headless Qt WebEngine navigation through load completion. The browser was initialized before timing. The OS file cache was allowed to warm. Neither measurement includes launching the user's desktop browser, model loading, network retrieval or media processing. Avoid reporting the ratio as a measured end-to-end speedup.

The filter results are medians of five trials in each of three browser sessions. Synchronous trials include forced layout. Search includes a 90 ms typing delay, a loopback request and polling for the result count. Repeating the most recent search can reuse its IDs. All 2,501 expected matches appeared in the large sample. The browser checks also covered source links, the second page of results, on-demand evidence, QR images and clearing pending searches.

## Costs and limits

- The first run after an upgrade can require a background index build. It commits in groups of 400 posts, so the next launch can resume after interruption. Text or review changes invalidate the corresponding cached row. Changing interests recomputes matching across the library while retaining summaries. Changed processing code can trigger a full rebuild.
- The 10,000-video test used about 83 MB for original tables and indexes and 197 MB for the whole indexed database. Disk use varies with transcript length and vocabulary. Keep the database and any exported reports private.
- SQLite FTS5 with the trigram tokenizer accelerates longer substring searches. Short queries, literal percent or underscore characters and deployments without trigram support use a text scan. The live filter metadata still grows with the library. Much larger deployments may benefit from server-side grouping and filtering.
- The offline report remains a full standalone document. Choose **Save offline report** to update it after changes. It can take longer to generate and open than the live view.
- Node.js runs the same packaged interest and movement rules used by the offline report. Imported post data is passed locally as JSON. A completed direct RedNote video can now skip a network request. A short link may still require resolution. Speech recognition and level measurement reuse one decoded 16 kHz waveform. Transcription and OCR still run for newly accessible videos.

## Repeat the server test

After installing the project and Node.js, run the following from the repository root.

```sh
python scripts/benchmark.py --posts 1000
python scripts/benchmark.py --posts 10000
```

This portable benchmark uses synthetic text in a temporary database. It reports separate index, server startup, HTML size and query measurements. It omits browser time and uses shorter text than the private test, so the absolute numbers will differ.
