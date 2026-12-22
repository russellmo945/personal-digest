"""Produce a private, self-contained Personal Digest snapshot."""
import argparse
from base64 import b64encode
from collections import Counter
from contextlib import closing
from datetime import date
from functools import lru_cache
from importlib.resources import files
from io import BytesIO
import json
from pathlib import Path
import re
from tempfile import NamedTemporaryFile

from . import library, instagram, videos


def qr_image(link):
    import qrcode
    png = BytesIO()
    qrcode.make(link, box_size=6, border=4).save(png, format='PNG')
    return 'data:image/png;base64,' + b64encode(png.getvalue()).decode('ascii')


def rednote_link(ident):
    if not re.fullmatch(r'rednote:[0-9a-f]{24}', ident):
        raise ValueError('Invalid RedNote ID')
    return 'xhsdiscover://item/' + ident.removeprefix('rednote:')


@lru_cache(maxsize=512)
def rednote_access(ident):
    link = rednote_link(ident)
    return dict(app_link=link, qr=qr_image(link))


TOPICS = {
    "DJing": r"\bdj(?:s|ing)?\b|beatmatch|turntablism|serato|rekordbox|打碟|搓碟|混音",
    "Music": r"\b(?:music|rap|rnb|r&b|remix|mashup|playlist|musician|guitar|piano|hiphop|vocals?|audio mixing)\b|音乐|音樂|歌曲|吉他|钢琴|说唱",
    "Cooking": r"cook|recipe|kitchen|meal prep|\bbreakfast\b|早餐|清蒸|清炖|拌面|食谱|做法|菜谱|烹饪|做饭|下厨|炒菜|烘焙",
    "Fitness": r"fitness|\b(?:yoga|pilates|stretching|dynamic\s*stretch(?:es|ing)?|foam[ -]?roll(?:ing|er)|mobility (?:routine|drills?|exercises?)|(?:hip|joint|ankle|shoulder) mobility|calisthenics|warm[ -]?up)\b|#mobility\b|瑜伽|拉伸|泡沫轴|关节活动度|basketball|workout|strength training|sports?|jump|gym|健身|篮球|运动|弹跳|力量训练|深蹲|体能|投篮",
    "Finance": r"budget|sav(e|ing) money|invest|\bfinance\b|personal finance|理财|预算|投资|基金|储蓄|记账|省钱|房贷",
    "Everyday life": r"开车|驾驶|冬季|driving|winter|car maintenance",
    "Outdoors": r"hik(e|ing)|trail|徒步|游步道|登山",
    "Dining": r"餐厅|美食|吃饭|restaurant|dining",
    "Travel": r"旅游|旅行|葡萄牙|南葡|波尔图|里斯本|两日游|travel|portugal|itinerary",
    "Film & TV": r"电影|英剧|新剧|电视剧|影评|movie|apple tv|cinema",
    "Technology": r"\bai\b|anthropic|\bprompts?\b|machine learning|python|coding|人工智能|机器学习|编程",
}


def topic(text):
    return next((k for k,v in TOPICS.items() if re.search(v,text,re.I)),None)


def terms(text):
    return set(
        re.findall('[a-z]{3,}',text.lower())+re.findall(r'(?=([\u4e00-\u9fff]{2}))',text))


def condense(speech, screen, description):
    """Choose distinct, representative source lines, then restore their order."""
    lines = []
    for source,weight in [(speech,1.25),(screen,0.85),(description,1)]:
        for part in re.split(r'[\n。！？]+|(?<=[.!?])\s+',source):
            line = re.sub(r'#\S+|https?://\S+', '', part).strip(' ，,')
            if len(line)<6:
                continue
            words = terms(line[:160])
            if words:
                lines.append((line[:160],words,weight))
    if not lines:
        return ''
    freq = Counter(w for _,words,_ in lines for w in words)
    chosen, seen = [], set()
    for _ in range(3):
        def score(i):
            _, words, weight = lines[i]
            return weight * sum(min(freq[w],6) for w in words-seen) / len(words)**.65
        i = max(range(len(lines)),key=score)
        if score(i) == 0:
            break
        chosen.append(i)
        seen.update(lines[i][1])
    return ' … '.join(lines[i][0] for i in sorted(chosen))


def prepare(item, *, include_qr=True):
    source = item['source']
    caption_post = source in ('instagram','tiktok')
    title, _, tail = item['caption'].partition('\n')
    body = item['body'] or tail
    if caption_post:
        title = title.partition('…')[0].strip()
        if len(title)>108:
            title = title[:105]+'…'
        body = item['caption']
    if source in videos.ID:
        access = dict(app_link=videos.permalink(item))
    elif source=='instagram':
        access = dict(app_link=instagram.permalink(item['route'],item['id'].split(':')[1]))
    else:
        access = rednote_access(item['id']) if include_qr else dict(app_link=rednote_link(item['id']))
    speech, screen = item['transcript'], item['ocr']
    if not item.get('use_audio',True):
        speech = ''
    prose = re.sub(r'#[^#\n]*?\[话题\]#|#\S+|\[\w+R\]', '', body).strip()
    # Routine evidence can sit below a promotional opening or only in hashtags.
    if caption_post and re.search(r'follow along in my app|comment .{1,25} (?:for|to)|link in (?:my )?bio',title,re.I):
        hashtags = re.findall(r'#(mobility|stretching|yoga|pilates|fitness|workout)\b',body,re.I)
        if hashtags:
            title = ' · '.join(dict.fromkeys(tag.capitalize() for tag in hashtags[:3]))
            prose = prose.partition('\n')[2].strip()
    summary = condense(speech,screen,prose)
    if not summary:
        summary = (speech or screen or prose)[:180]
    evidence = ' + '.join(s for s,v in [('Speech',speech),('On-screen text',screen),('Description',prose)] if v)
    if caption_post and body:
        evidence = evidence.replace('Description','Caption') if speech or screen else 'Caption only'
    if not evidence and body:
        evidence = 'Title + tags'
    if item.get('video_summary'):
        summary = item['video_summary']
    elif not speech and not screen and item.get('review') and item['review_body']==body:
        summary = item['review']
    title_text = item['gloss'] or title
    category = topic(title) or topic(body) or topic(' '.join([title_text,speech,screen])) or 'Other'
    if not (title or body or speech or screen):
        category, evidence = 'Links', 'Link only'
    return dict(item, title=title or videos.NAMES[source]+' post · '+item['id'].split(':')[1],
                body='' if caption_post else body, topic=category,
                summary=summary or title_text or 'No public text available. Try a fresh share link.',
                evidence=evidence or 'Title only', **access)



def records_for(db):
    records = [prepare(item) for item in library.posts(db)]
    for record in records:
        for key in ('review','review_body','video_summary'):
            record.pop(key,None)
    return records


def render(db, query='', live=False, revision=0):
    records = records_for(db)
    if query:
        records = [p for p in records if query.casefold() in ' '.join(
            p[k] for k in ('topic','creator','caption','body','summary','transcript','ocr','gloss')).casefold()]
    payload = dict(posts=records,goals=library.goals(db),live=live,revision=revision,date=date.today().isoformat())
    return page_for(payload)


def page_for(payload):
    folder = files(__package__)
    page = folder.joinpath('report.html').read_text(encoding='utf8')
    page = page.replace('__PROFILE__',folder.joinpath('profile.js').read_text(encoding='utf8'))
    page = page.replace('__ACTIONS__',folder.joinpath('actions.js').read_text(encoding='utf8'))
    return page.replace('__LIBRARY__',json.dumps(payload,ensure_ascii=False,separators=(',',':')).replace('<',r'\u003c'))


def snapshot(db, output, query=''):
    page = render(db,query)
    with NamedTemporaryFile('w',dir=output.parent,encoding='utf8',delete=False) as f:
        f.write(page)
    Path(f.name).replace(output)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('query',nargs='?',default='')
    p.add_argument('--library',type=Path,default=Path('data/rednote'))
    args = p.parse_args(argv)
    with closing(library.connect(args.library/'library.sqlite')) as db:
        snapshot(db,args.library/('search.html' if args.query else 'report.html'),args.query)
    return 0


if __name__=='__main__':
    raise SystemExit(main())
