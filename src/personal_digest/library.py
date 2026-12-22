"""Local library of shared posts."""
from datetime import date
import hashlib
import json
from pathlib import Path
import re
import sqlite3

from .videos import ID


def connect(path):
    path = Path(path)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=15)
    db.row_factory = sqlite3.Row
    db.executescript("""
        CREATE TABLE IF NOT EXISTS posts (
            id TEXT PRIMARY KEY, kind TEXT NOT NULL, creator TEXT NOT NULL,
            caption TEXT NOT NULL, transcript TEXT NOT NULL, ocr TEXT NOT NULL,
            first_seen TEXT NOT NULL, source TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS media_analysis(id TEXT PRIMARY KEY, info TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS goals(position INTEGER PRIMARY KEY, goal TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS instagram_links(
            id TEXT PRIMARY KEY, route TEXT NOT NULL CHECK(route IN ('reel','tv','p'))
        );
        CREATE TABLE IF NOT EXISTS reviews(id TEXT PRIMARY KEY, review TEXT, review_body TEXT);
        CREATE TABLE IF NOT EXISTS video_reviews(
            id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, summary TEXT NOT NULL,
            use_audio INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS details(
            id TEXT PRIMARY KEY, body TEXT NOT NULL DEFAULT '',
            title_gloss TEXT NOT NULL DEFAULT '', original_title TEXT NOT NULL DEFAULT '',
            media_complete INTEGER NOT NULL DEFAULT 0
        );
    """)
    return db


def put(db, item):
    source=item.get('source','rednote')
    pattern = {'rednote':r'[0-9a-f]{24}', 'instagram':r'[A-Za-z0-9_-]{5,32}', **ID}.get(source)
    if not pattern or not re.fullmatch(source+':'+pattern, item['id']) or item['kind'] not in ('note','video'):
        raise ValueError('Invalid post identity')
    values = [item.get(k) or '' for k in ('creator','caption','transcript','ocr')]
    if not all(isinstance(v, str) for v in values):
        raise ValueError('Expected text fields')
    db.execute("""
        INSERT INTO posts VALUES(?,?,?,?,?,?,?,?)
        ON CONFLICT(id) DO UPDATE SET
            kind = excluded.kind,
            creator = COALESCE(NULLIF(excluded.creator,''), posts.creator),
            caption = COALESCE(NULLIF(excluded.caption,''), posts.caption),
            transcript = COALESCE(NULLIF(excluded.transcript,''), posts.transcript),
            ocr = COALESCE(NULLIF(excluded.ocr,''), posts.ocr)
    """, (item['id'], item['kind'], *values, date.today().isoformat(), source))


def fingerprint(post):
    text = json.dumps([post[k] for k in ('caption','body','transcript','ocr')],ensure_ascii=False)
    return hashlib.sha256(text.encode()).hexdigest()


def review_video(db, post, summary, use_audio=True):
    if post['kind'] != 'video' or not (post['transcript'] or post['ocr']) or not summary.strip():
        raise ValueError("Expected video text and a nonempty summary")
    db.execute("INSERT OR REPLACE INTO video_reviews VALUES(?,?,?,?)",
               (post['id'],fingerprint(post),summary.strip(),int(use_audio)))


def posts(db, ids=None):
    if ids is not None and not ids:
        return []
    restrict = "" if ids is None else " AND p.id IN (" + ",".join("?" for _ in ids) + ")"
    records = [dict(row) for row in db.execute("""
        SELECT p.*, i.route, m.info, coalesce(d.body,'') body, r.review, r.review_body,
          v.fingerprint, v.summary video_summary, v.use_audio,
          CASE WHEN d.original_title=p.caption THEN d.title_gloss ELSE '' END gloss
        FROM posts p LEFT JOIN details d USING(id) LEFT JOIN reviews r USING(id)
        LEFT JOIN video_reviews v USING(id)
        LEFT JOIN media_analysis m USING(id)
        LEFT JOIN instagram_links i USING(id)
        WHERE p.source IN ('rednote','instagram','youtube','tiktok')""" + restrict +
        " ORDER BY p.first_seen DESC, p.rowid DESC", () if ids is None else ids)]
    for post in records:
        post["analysis"]=json.loads(post.pop("info") or "{}")
        if post.pop('fingerprint') != fingerprint(post):
            post.update(video_summary=None,use_audio=True)
    return records


def goals(db):
    return [r[0] for r in db.execute('SELECT goal FROM goals ORDER BY position')]


def save_goals(db, text):
    if not isinstance(text, str):
        raise ValueError('Enter one goal per line.')
    tags = {}
    for raw in re.split(r'[,，\n]',text):
        tag=' '.join(raw.strip().lstrip('#').split())
        if tag:
            tags.setdefault(tag.casefold(),tag)
    values=list(tags.values())
    if len(values)>24 or any(len(s)>80 for s in values):
        raise ValueError('Use up to 24 tags of 80 characters each.')
    with db:
        db.execute('DELETE FROM goals')
        db.executemany('INSERT INTO goals VALUES(?,?)', enumerate(values))
    return values
