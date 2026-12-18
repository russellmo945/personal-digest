"""Canonical video shares and bounded public downloads for YouTube and TikTok."""
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs, urlsplit

from . import enrich
from .instagram import QuietLogger

NAMES = {'youtube':'YouTube', 'tiktok':'TikTok', 'instagram':'Instagram', 'rednote':'RedNote'}
YOUTUBE = {'youtube.com','www.youtube.com','m.youtube.com','music.youtube.com','youtu.be'}
TIKTOK = {'www.tiktok.com','tiktok.com','m.tiktok.com'}
ID = {'youtube':r'[A-Za-z0-9_-]{11}', 'tiktok':r'[0-9]{15,22}'}
LIMIT = 256 * 1024 * 1024


def parse_link(url):
    u = urlsplit(url)
    host = u.netloc.lower()
    if host not in YOUTUBE | TIKTOK:
        return None
    if u.scheme != 'https':
        raise ValueError('Expected HTTPS')
    if host in YOUTUBE:
        if host == 'youtu.be':
            key = u.path.removeprefix('/').removesuffix('/')
        elif u.path == '/watch':
            values = parse_qs(u.query).get('v',[])
            key = values[0] if len(values)==1 else ''
        else:
            match = re.fullmatch(r'/(?:shorts|live|embed)/([^/]+)/?',u.path)
            key = match[1] if match else ''
        if re.fullmatch(ID['youtube'],key):
            return dict(source='youtube', id='youtube:'+key, kind='video')
    else:
        match = re.fullmatch(r'/@([A-Za-z0-9._]{1,32})/video/([0-9]{15,22})/?',u.path)
        if match:
            return dict(source='tiktok', id='tiktok:'+match[2], kind='video', creator='@'+match[1])
    raise ValueError('Expected a single video URL')


def permalink(item):
    source, code = item['id'].split(':')
    if source != item['source'] or not re.fullmatch(ID[source],code):
        raise ValueError('Invalid video ID')
    if source == 'youtube':
        return 'https://www.youtube.com/watch?v='+code
    if not re.fullmatch(r'@[A-Za-z0-9._]{1,32}',item['creator']):
        raise ValueError('Invalid TikTok author')
    return f"https://www.tiktok.com/{item['creator']}/video/{code}"


def process(item, models, progress):
    """Keep extractor session and temporary media together. Return only text and metrics."""
    from yt_dlp import YoutubeDL
    url = permalink(item)
    source, code = item['id'].split(':')
    def limit(event):
        if event.get('downloaded_bytes',0) > LIMIT:
            raise ValueError('Clip too large')

    with TemporaryDirectory(prefix='digest-') as folder:
        path = Path(folder)/'clip.mp4'
        options = dict(noplaylist=True, quiet=True, logger=QuietLogger(), cachedir=False,
                       socket_timeout=25, js_runtimes={'node':{}}, retries=1, extractor_retries=1,
                       format='best[ext=mp4][protocol=https]', ignore_no_formats_error=True,
                       max_filesize=LIMIT, progress_hooks=[limit], outtmpl=str(path), noprogress=True)
        with YoutubeDL(options) as dl:
            info = dl.extract_info(url,download=False)
            if (info.get('id') != code or info.get('_type','video') != 'video'
                    or info.get('extractor_key','').lower() != source):
                raise ValueError('Unexpected video')
            description = (info.get('description') or '').strip()[:10000]
            if source == 'youtube':
                item.update(creator=info.get('uploader') or '',caption=info.get('title') or '',
                            body=description)
                hosts = ('.googlevideo.com',)
            else:
                item['caption'] = description or info.get('title') or ''
                hosts = ('.tiktok.com','.tiktokcdn.com','.tiktokcdn-us.com','.tiktokv.com')
            if info.get('is_live') or (info.get('duration') or 0)>3600 or (info.get('filesize') or 0)>LIMIT:
                item['reason']='Live or over the 60-minute / 256 MiB limit'
                return None
            media = urlsplit(info.get('url') or '')
            if (media.scheme!='https' or media.username is not None or media.port not in (None,443)
                    or not (media.hostname or '').endswith(hosts) or info.get('protocol')!='https'
                    or info.get('ext')!='mp4' or info.get('acodec')=='none' or info.get('vcodec')=='none'):
                return None
            progress('Loading temporary video…')
            dl.process_info(info)
        if not path.is_file() or not 0 < path.stat().st_size <= LIMIT:
            return None
        return enrich.extract(path, models, progress)
