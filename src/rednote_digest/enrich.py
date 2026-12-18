"""Read accessible note descriptions and extract video text locally."""
from collections import Counter
from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.parse import urlsplit

import json
import math
import httpx


def detail(client, ident, token):
    from xhs_cli import client_mixins
    note_id = ident.split(':')[1]
    if token:
        # Keep the collection's per-note token in memory only.
        with patch.object(client_mixins, 'cache_note_context', lambda *a, **kw: None):
            payload = client.get_note_by_id(note_id, xsec_token=token, xsec_source='pc_user')
        for row in payload.get('items', []):
            card = row.get('note_card', {})
            if (row.get('id') or card.get('note_id')) == note_id:
                return card
    else:
        card = client.get_note_from_html(note_id)
        if (card.get('noteId') or card.get('note_id') or card.get('id')) == note_id:
            return card
    raise ValueError('Note ID mismatch')


def video_url(card):
    video = card.get('video') or {}
    stream = (video.get('media') or {}).get('stream') or video.get('stream') or {}
    for codec in ('h264','h265','av1','h266'):
        for variant in stream.get(codec) or []:
            links = [variant.get('master_url') or variant.get('masterUrl')]
            links.extend(variant.get('backup_urls') or variant.get('backupUrls') or [])
            for url in links:
                if not isinstance(url, str):
                    continue
                parsed = urlsplit(url)
                if (parsed.scheme in ('http','https') and parsed.port in (None,443) and parsed.username is None
                        and (parsed.hostname or '').endswith(('.rednotecdn.com','.xhscdn.com','.xiaohongshu.com','.rednote.com'))
                        and '.m3u8' not in parsed.path.lower()):
                    return parsed._replace(scheme='https').geturl()
    return None


@lru_cache(maxsize=1)
def recognizer(models):
    from faster_whisper import WhisperModel
    return WhisperModel("base", device="cpu", compute_type="int8", cpu_threads=4,
                        download_root=str(models))


@lru_cache(maxsize=1)
def reader():
    from rapidocr_onnxruntime import RapidOCR
    return RapidOCR()


def allowed_media(url):
    u = urlsplit(url)
    return (u.scheme == 'https' and u.port in (None, 443) and u.username is None
            and (u.hostname or '').endswith(('.cdninstagram.com', '.fbcdn.net',
                '.xhscdn.com', '.xiaohongshu.com', '.rednote.com', '.rednotecdn.com'))
            and not u.path.lower().endswith(('.m3u8', '.mpd')))


def analyze_audio(path):
    import av
    import numpy as np
    # Stream mono PCM. Keep only energy statistics, even for long videos.
    samples, total, peak = 0, 0., 0.
    with av.open(str(path), format='mp4', options={'protocol_whitelist':'file'}) as movie:
        resampler = av.AudioResampler(format='fltp', layout='mono', rate=16000)
        for frame in movie.decode(audio=0):
            for mono in resampler.resample(frame):
                data = mono.to_ndarray().ravel()
                samples += data.size
                total += float(np.dot(data, data))
                peak = max(peak, float(np.abs(data).max()))
    if not samples:
        raise ValueError('Empty audio stream')
    def dbfs(value):
        return round(20 * float(np.log10(max(value, 1e-6))), 1)
    return dict(rms_dbfs=dbfs((total/samples)**.5), peak_dbfs=dbfs(peak))


def save_result(db, key, result):
    speech, screen, info = result
    with db:
        db.execute("""UPDATE posts SET kind='video',
                   transcript=COALESCE(NULLIF(?,''),transcript),
                   ocr=COALESCE(NULLIF(?,''),ocr) WHERE id=?""", (speech,screen,key))
        db.execute("""INSERT INTO details(id,media_complete) VALUES(?,?)
                   ON CONFLICT(id) DO UPDATE SET media_complete=excluded.media_complete""",
                   (key, int(not info.get('errors'))))
        db.execute("INSERT OR REPLACE INTO media_analysis VALUES(?,?)", (key,json.dumps(info)))


def speech_segments(path, models, duration, metadata):
    model = recognizer(models)
    if duration < 120:
        segments, info = model.transcribe(str(path), vad_filter=True,
                                          condition_on_previous_text=False)
        metadata['language'] = info.language
        return segments
    # An intro can mislead single-window detection for the entire recording.
    from faster_whisper.audio import decode_audio
    samples = decode_audio(str(path), sampling_rate=16000)
    votes = Counter()
    for fraction in (0, .1, .33, .6, .8):
        start = int((len(samples)-480000)*fraction)
        lang, confidence, _ = model.detect_language(audio=samples[start:start+480000])
        votes[lang] += confidence
    language = votes.most_common(1)[0][0]
    metadata['language'] = language
    segments, _ = model.transcribe(samples, language=language, vad_filter=True,
                                    condition_on_previous_text=False, beam_size=1, temperature=0.0)
    return segments


def extract(path, models, progress=None):
    import av
    # Only local MP4 files, never remote manifests.
    with av.open(str(path), format='mp4', options={'protocol_whitelist':'file'}) as movie:
        if not movie.streams.video or not movie.duration or movie.duration > 3600*av.time_base:
            raise ValueError("Unsupported video")
        duration = movie.duration / av.time_base
        audio = bool(movie.streams.audio)
    speech, screen = [], {}
    metadata = dict(audio=audio, duration=round(duration,1), errors=[])
    if audio:
        if progress:
            progress("Measuring audio levels…")
        try:
            metadata.update(analyze_audio(path))
        except Exception:
            metadata["errors"].append("audio analysis")
        if progress:
            progress("Transcribing audio locally…")
        try:
            segments = speech_segments(path,models,duration,metadata)
            second = 0
            for segment in segments:
                if segment.avg_logprob > -1 and segment.text.strip():
                    speech.append(segment.text.strip())
                if progress and segment.end >= second:
                    progress(f"Transcribing · {min(100,round(segment.end/duration*100))}% of video")
                    second = segment.end+5
        except Exception:
            metadata["errors"].append("transcription")
    try:
        with av.open(str(path), format='mp4', options={'protocol_whitelist':'file'}) as movie:
            interval = max(3, movie.duration / av.time_base / 32)
            video = movie.streams.video[0]
            for index in range(32):
                at = index*interval
                if at >= duration:
                    break
                if progress:
                    progress(f"Reading on-screen text · Frame {index+1} of {min(32,math.ceil(duration/interval))}")
                movie.seek(int(at/video.time_base), stream=video)
                frame = next((f for f in movie.decode(video=0)
                              if f.time is not None and f.time >= at), None)
                if frame is None:
                    break
                im = frame.reformat(width=480, height=max(1, round(480*frame.height/frame.width)))
                lines, _ = reader()(im.to_ndarray(format='bgr24'))
                for _, text, confidence in lines or []:
                    if confidence > .75 and len(text.strip()) >= 2:
                        screen[text.strip()] = None
    except Exception:
        metadata["errors"].append("on-screen text")
    return '\n'.join(speech), '\n'.join(screen), metadata


def process_video(url, models, progress=None):
    if not allowed_media(url):
        raise ValueError("Unsupported media URL")
    with TemporaryDirectory(prefix="digest-") as folder:
        path = Path(folder)/'clip.mp4'
        with httpx.stream('GET',url,timeout=35,follow_redirects=False) as response:
            response.raise_for_status()
            with path.open('wb') as output:
                for chunk in response.iter_bytes(256*1024):
                    if output.tell()+len(chunk) > 256*1024*1024:
                        raise ValueError("Clip too large")
                    output.write(chunk)
        return extract(path, models, progress) if progress else extract(path, models)


def enrich(client, db, items, contexts, models, progress):
    from xhs_cli.exceptions import NeedVerifyError, SessionExpiredError, IpBlockedError
    stats = dict(descriptions=0, videos=0, unavailable=0, stopped=False,
                 no_stream=0, processing_failed=0)
    pending = []
    for key, item in items.items():
        row = db.execute('SELECT body,media_complete FROM details WHERE id=?',(key,)).fetchone()
        if not row or not (row['media_complete'] if item['kind']=='video' else row['body']):
            pending.append(item)
    pending.sort(key=lambda p: p['kind']!='video')
    for n, item in enumerate(pending, 1):
        key = item['id']
        progress(f"Reading post {n} of {len(pending)} · {stats['videos']} videos processed")
        try:
            card = detail(client, key, contexts[key])
            body = (card.get('desc') or '').strip()
            if body:
                with db:
                    db.execute("""INSERT INTO details(id,body) VALUES(?,?)
                                ON CONFLICT(id) DO UPDATE SET body=excluded.body""",(key,body))
                stats['descriptions'] += 1
            if item['kind']=='video':
                url = video_url(card)
                if not url:
                    stats['no_stream'] += 1
                    stats['unavailable'] += 1
                    continue
                progress(f"Transcribing video · Post {n} of {len(pending)}")
                try:
                    result = process_video(url, models)
                except Exception:
                    stats['processing_failed'] += 1
                    stats['unavailable'] += 1
                    continue
                save_result(db,key,result)
                stats['videos'] += 1
            elif not body:
                stats['unavailable'] += 1
        except (NeedVerifyError, SessionExpiredError, IpBlockedError):
            stats['stopped'] = True
            break
        except Exception:
            stats['unavailable'] += 1
    return stats
