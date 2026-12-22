"""Receive pasted shares. Only validated post IDs and extracted content reach SQLite."""
import json
import re
from urllib.parse import urljoin, urlsplit, parse_qs

import httpx

from . import enrich, instagram, library, videos


SHORT = {'xhslink.com', 'www.xhslink.com'}
SITES = {'www.rednote.com', 'rednote.com', 'www.xiaohongshu.com', 'xiaohongshu.com'}
MOBILE = ('Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 '
          '(KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1')


def urls(text):
    if not isinstance(text, str):
        raise ValueError('Paste a link')
    found = [s.rstrip('.,!?:;)]，。！）】') for s in re.findall(r"""https?://[^\s<>"'【】]+""",text)]
    if not 1 <= len(found) <= 10 or any(len(s)>4096 for s in found):
        raise ValueError('Paste up to ten links')
    return found


def rednote_id(url):
    parsed = urlsplit(url)
    host = parsed.netloc.lower()
    if parsed.scheme not in ('https','http') or host not in SHORT | SITES:
        raise ValueError('Unsupported host')
    if host in SHORT and re.fullmatch(r'/(?:[a-zA-Z]/)?[a-zA-Z0-9_-]+/?',parsed.path):
        return None
    match = re.fullmatch(r'/(?:explore|discovery/item|user/profile/[0-9a-f]{24})/([0-9a-f]{24})/?',parsed.path)
    if host not in SITES or not match:
        raise ValueError('Unsupported path')
    return match[1]


def parse_card(html, ident):
    marker = re.search(r'window\.__INITIAL_STATE__\s*=\s*',html)
    if not marker:
        return {}
    raw = html[marker.end():].split('</script>',1)[0]
    # Some pages include JS undefined in otherwise valid JSON. Never execute page scripts.
    raw = re.sub(r'("(?:[^"\\]|\\.)*")|\bundefined\b',lambda m:m[1] or 'null',raw)
    state = json.JSONDecoder().raw_decode(raw)[0]
    card = state.get('noteData',{}).get('data',{}).get('noteData')
    if not card:
        card = state.get('note',{}).get('noteDetailMap',{}).get(ident,{}).get('note')
    if card and (card.get('noteId') or card.get('id')) == ident:
        return card
    return {}


def rednote_share(url):
    ident = rednote_id(url)
    video = False
    card = {}
    with httpx.Client(headers={'User-Agent':MOBILE},timeout=12,follow_redirects=False) as client:
        for _ in range(6):
            try:
                current = rednote_id(url)
                if ident and current != ident:
                    break
                ident = current
                parsed = urlsplit(url)
                video |= 'video' in parse_qs(parsed.query).get('type',[])
                url = parsed._replace(scheme='https',fragment='').geturl()
                with client.stream('GET',url) as response:
                    if response.is_redirect:
                        url = urljoin(url,response.headers['location'])
                        continue
                    response.raise_for_status()
                    if 'text/html' not in response.headers.get('content-type',''):
                        break
                    page = bytearray()
                    for chunk in response.iter_bytes(32768):
                        page.extend(chunk)
                        if len(page) > 4*1024*1024:
                            raise ValueError('Page too large')
                    if ident:
                        card = parse_card(page.decode('utf8',errors='replace'),ident)
                    break
            except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
                break
    if not ident:
        raise ValueError('No post ID')
    video |= card.get('type')=='video' or bool(card.get('video'))
    user = card.get('user') or {}
    return dict(id='rednote:'+ident, source='rednote', kind='video' if video else 'note',
                creator=user.get('nickName') or user.get('nickname') or '',
                caption=card.get('title') or '',body=card.get('desc') or '',
                stream=enrich.video_url(card) if video else None)


def import_one(db, url, models, progress, seen):
    pending_share = False
    try:
        route, code = instagram.parse_link(url)
    except ValueError:
        item = videos.parse_link(url)
        if not item:
            ident = rednote_id(url)
            pending_share = bool(ident)
            item = (dict(source='rednote', id='rednote:'+ident)
                    if pending_share else rednote_share(url))
    else:
        item = dict(source='instagram',id='instagram:'+code,kind='note' if route=='p' else 'video')
    label = videos.NAMES[item['source']]
    key = item['id']
    if key in seen:
        return label+' · Already imported'
    old = db.execute("""SELECT p.kind, p.caption!='' caption, p.transcript!='' transcript,
                        p.ocr!='' ocr, d.media_complete, d.body!='' body, m.info!='' info FROM posts p
                        LEFT JOIN details d USING(id) LEFT JOIN media_analysis m USING(id)
                        WHERE p.id=?""",(key,)).fetchone()
    if old and old['media_complete'] and old['info']:
        return label+' · Already imported'
    if pending_share:
        item = rednote_share(url)
    seen.add(key)
    if old and old['kind']=='video':
        item['kind']='video'
    result = None
    if item['source'] in videos.ID:
        try:
            result = videos.process(item,models,progress)
        except Exception:
            item['reason'] = 'Video unavailable or processing failed. Paste again to retry.'
    elif item['source']=='instagram':
        try:
            item['creator'], item['caption'] = instagram.fetch(route,code)
        except (ValueError,httpx.HTTPError):
            pass
        try:
            item['stream'] = instagram.media_url(route,code)
        except Exception:
            item['stream'] = None
        if item['stream']:
            item['kind']='video'
    with db:
        library.put(db,item)
        if item['source']=='instagram':
            db.execute("INSERT OR REPLACE INTO instagram_links VALUES(?,?)",(key,route))
        if item.get('body'):
            db.execute("""INSERT INTO details(id,body) VALUES(?,?)
                          ON CONFLICT(id) DO UPDATE SET body=excluded.body""",(key,item['body']))
    label += ' · '+('Updated' if old else 'Added')
    if not result and not item.get('stream'):
        if old and (old['transcript'] or old['ocr']):
            return label+' · Kept earlier video text'
        text = item.get('caption') or item.get('body') or (old and (old['body'] or old['caption']))
        if not text:
            return label+' · Link only, no public text or video'
        return label+' · Text only'+(' · '+item.get('reason','Video unavailable') if item['kind']=='video' else '')
    if result is None:
        progress('Loading temporary video…')
        try:
            result = enrich.process_video(item['stream'],models,progress)
        except Exception:
            return label+' · Video processing failed or exceeded limits. Paste again to retry.'
    enrich.save_result(db,key,result)
    speech, screen, info = result
    stages = [name for name,ok in [('Transcript',speech),('Screen text',screen),
              ('Audio levels','rms_dbfs' in info)] if ok]
    if not speech and not screen:
        stages.append('No video text detected')
    if info['errors']:
        stages.append('Retry '+', '.join(info['errors']))
    return label+' · '+' · '.join(stages)


def import_links(db, batch, models, progress):
    results, seen, attempted = [], set(), set()
    for index,url in enumerate(batch,1):
        prefix = f'{index} of {len(batch)} · '
        progress(prefix+'Reading public post…')
        try:
            if url in attempted:
                status = 'Already checked in this batch'
            else:
                status = import_one(db,url,models,lambda msg:progress(prefix+msg),seen)
                attempted.add(url)
        except Exception:
            status = 'Could not import. Check the link or copy a fresh share.'
        results.append(f'{index}. {status}')
    return results
