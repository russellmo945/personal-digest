"""Import public Instagram permalinks without login, trackers or stored media."""
from html.parser import HTMLParser
import re
from urllib.parse import urlsplit

import httpx


def parse_link(value):
    if not isinstance(value,str) or len(value)>4096:
        raise ValueError("Invalid link")
    u=urlsplit(value.strip())
    match=re.fullmatch(r'/(?:[A-Za-z0-9._]{1,30}/)?(reel|p|tv)/([A-Za-z0-9_-]{5,32})/?',u.path)
    if u.scheme!='https' or u.netloc.lower() not in ('instagram.com','www.instagram.com','m.instagram.com') or not match:
        raise ValueError("Expected an Instagram post or Reel link")
    return match.groups()


def permalink(route,code):
    url=f'https://www.instagram.com/{route}/{code}/'
    if parse_link(url)!=(route,code):
        raise ValueError("Invalid Instagram identity")
    return url


class Metadata(HTMLParser):
    def __init__(self):
        super().__init__()
        self.meta={}

    def handle_starttag(self,tag,attrs):
        if tag=='meta':
            a=dict(attrs)
            key=a.get('property') or a.get('name')
            if key in ('og:description','description','og:url'):
                self.meta[key]=a.get('content') or ''


def parse_page(html,code):
    parser=Metadata()
    parser.feed(html)
    meta=parser.meta
    if meta.get('og:url') and parse_link(meta['og:url'])[1]!=code:
        return '', ''
    text=(meta.get('og:description') or meta.get('description') or '').strip()
    match=re.search(r'(?:^| - )([a-zA-Z0-9._]{1,30}) on [A-Za-z]+ \d{1,2}, \d{4}:\s*"(.*)"\.?$',text,re.S)
    if not match:
        return '', ''
    return '@'+match[1],match[2].strip()[:5000]


def fetch(route,code):
    with httpx.stream('GET',permalink(route,code),follow_redirects=False,
                      headers={'Accept-Language':'en-US,en;q=0.9'},timeout=10) as response:
        response.raise_for_status()
        if 'text/html' not in response.headers.get('content-type',''):
            return '', ''
        head=bytearray()
        for chunk in response.iter_bytes(32768):
            head.extend(chunk)
            if b'</head>' in head or len(head)>=1024*1024:
                break
        return parse_page(head.decode('utf8',errors='replace'),code)


class QuietLogger:
    def debug(self,*args,**kwargs):
        pass
    info = warning = error = debug


def media_url(route, code):
    """Resolve a public, combined MP4. Never load browser cookies or retain URLs."""
    from yt_dlp import YoutubeDL
    options = dict(quiet=True, no_warnings=True, cachedir=False, noplaylist=True,
                   socket_timeout=12, retries=0, logger=QuietLogger())
    with YoutubeDL(options) as dl:
        info = dl.extract_info(permalink(route,code),download=False)
    if info.get('id') != code:
        return None
    for fmt in reversed(info.get('formats') or []):
        if fmt.get('ext') == 'mp4' and fmt.get('acodec') != 'none' and fmt.get('vcodec') != 'none':
            return fmt.get('url')
    return None
