"""Persistent live view. Full evidence stays in SQLite until explicitly requested."""
from functools import lru_cache
from hashlib import sha256
from importlib.resources import files
import json
import sqlite3
import subprocess

from . import library, report


@lru_cache(maxsize=1)
def rules():
    root = files('rednote_digest')
    return '\n'.join(root.joinpath(f).read_text(encoding='utf8') for f in
                     ('profile.js', 'actions.js', 'index.js'))


@lru_cache(maxsize=1)
def version():
    root = files('rednote_digest')
    code = rules() + ''.join(root.joinpath(f).read_text(encoding='utf8')
                             for f in ('report.py', 'catalog.py', 'library.py', 'instagram.py', 'videos.py'))
    return sha256(code.encode()).hexdigest()


def install(db):
    # Triggers also fire for changes by the legacy importer or review scripts.
    db.executescript("""
        CREATE TABLE IF NOT EXISTS digest_cards(
            id TEXT PRIMARY KEY, card TEXT NOT NULL, features TEXT NOT NULL,
            version TEXT NOT NULL, profile TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS digest_text(id TEXT PRIMARY KEY, text TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS digest_order ON posts(first_seen DESC);
    """)
    for table in ('posts', 'details', 'reviews', 'video_reviews', 'instagram_links'):
        for event, row in [('INSERT', 'NEW'), ('DELETE', 'OLD'), ('UPDATE', 'OLD')]:
            db.execute(f"""CREATE TRIGGER IF NOT EXISTS digest_{table}_{event}
                AFTER {event} ON {table} BEGIN
                  DELETE FROM digest_cards WHERE id={row}.id;
                  DELETE FROM digest_text WHERE id={row}.id;
                END""")
    # External content avoids a second copy of the searchable text.
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='digest_fts'").fetchone():
        return
    try:
        with db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("""CREATE VIRTUAL TABLE IF NOT EXISTS digest_fts USING fts5(
                text, content='digest_text', tokenize='trigram', detail=none)""")
            db.execute("""CREATE TRIGGER IF NOT EXISTS digest_index_insert
                AFTER INSERT ON digest_text BEGIN
                INSERT INTO digest_fts(rowid,text) VALUES(new.rowid,new.text);
                END""")
            db.execute("""CREATE TRIGGER IF NOT EXISTS digest_index_delete
                AFTER DELETE ON digest_text BEGIN
                INSERT INTO digest_fts(digest_fts,rowid,text) VALUES('delete',old.rowid,old.text);
                END""")
            db.execute("INSERT INTO digest_fts(digest_fts) VALUES('rebuild')")
    except sqlite3.OperationalError as error:
        if 'no such module' not in str(error) and 'tokenizer' not in str(error):
            raise


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'))


def derive(records, goals):
    # Execute the exact same packaged rules as the offline page. Imported data
    # goes through stdin as JSON, never through command arguments or source code.
    result = subprocess.run(
        ['node', '-e', rules()], input=encode(dict(posts=records, goals=goals)),
        capture_output=True, encoding='utf8', check=True, timeout=120)
    return json.loads(result.stdout)


def stale(db, profile, limit=-1):
    return [row[0] for row in db.execute("""
        SELECT p.id FROM posts p LEFT JOIN digest_cards c USING(id)
        WHERE p.source IN ('rednote','youtube','instagram','tiktok')
          AND (c.id IS NULL OR c.version<>? OR c.profile<>?) LIMIT ?
    """, (version(), profile, limit))]


def refresh(db, progress=None):
    """Fill only missing/stale projections. Commit bounded chunks for restartability."""
    goals = library.goals(db)
    profile = encode(goals)
    pending = stale(db, profile)
    for start in range(0, len(pending), 400):
        if progress:
            progress(f"Preparing dashboard · {start} of {len(pending)} posts")
        batch = pending[start:start + 400]
        with db:
            db.execute("BEGIN IMMEDIATE")
            # Check for invalidations after the initial scan, including edits
            # committed on another connection while an earlier batch ran.
            current = dict(db.execute(
                "SELECT id,card FROM digest_cards WHERE version=? AND id IN (" +
                ",".join("?" for _ in batch) + ")", (version(), *batch)))
            records, cards = [], []
            for item in library.posts(db, batch):
                cached = current.get(item['id'])
                if cached:
                    card = json.loads(cached)
                    post = dict(item, **card)
                    if item['source'] in ('instagram', 'tiktok'):
                        post['body'] = ''
                    elif not post['body']:
                        post['body'] = post['caption'].partition('\n')[2]
                else:
                    post = report.prepare(item, include_qr=False)
                    card = {k: post[k] for k in ('id','title','topic','summary','evidence',
                                                'app_link','kind','creator','first_seen','source','route')}
                cards.append(card)
                records.append(post)
            features = derive(records, goals)
            for card, (compact, text) in zip(cards, features, strict=True):
                key = card['id']
                # A tag edit often leaves the entire search document unchanged.
                if key not in current or not cached_text_matches(db, key, text):
                    db.execute("DELETE FROM digest_text WHERE id=?", (key,))
                    db.execute("INSERT INTO digest_text VALUES(?,?)", (key, text))
                db.execute("INSERT OR REPLACE INTO digest_cards VALUES(?,?,?,?,?)",
                           (key, encode(card), encode(compact), version(), profile))
    return len(pending)


def cached_text_matches(db, key, text):
    return db.execute("SELECT 1 FROM digest_text WHERE id=? AND text=?", (key, text)).fetchone()


def listing(db, revision):
    # Full cards are only needed when opening summaries or their sources.
    rows = db.execute("""SELECT c.features FROM digest_cards c JOIN posts p USING(id)
                         ORDER BY p.first_seen DESC, p.rowid DESC""")
    return dict(posts=[json.loads(r[0]) for r in rows], goals=library.goals(db),
                revision=revision, indexed=True)


def search(db, query):
    if not isinstance(query, str) or not query.strip() or '\0' in query:
        raise ValueError('Enter search text')
    q = query.lower().strip()
    # LIKE on a trigram FTS5 table keeps substring matching. Punctuation
    # with wildcard semantics and short Chinese queries use exact instr.
    indexed = db.execute("SELECT 1 FROM sqlite_master WHERE name='digest_fts'").fetchone()
    if indexed and len(q) >= 3 and '%' not in q and '_' not in q:
        rows = db.execute("""SELECT t.id FROM digest_fts f JOIN digest_text t ON t.rowid=f.rowid
                             WHERE f.text LIKE ?""", ('%' + q + '%',))
    else:
        rows = db.execute("SELECT id FROM digest_text WHERE instr(text,?)>0", (q,))
    return dict(ids=[r[0] for r in rows])


def cards(db, ids):
    if not isinstance(ids, list) or not 1 <= len(ids) <= 24 or not all(isinstance(k,str) for k in ids):
        raise ValueError('Invalid page')
    rows = db.execute("SELECT id,card FROM digest_cards WHERE id IN (" +
                      ",".join("?" for _ in ids) + ")", ids)
    by_id = {key: json.loads(card) for key,card in rows}
    return dict(posts=[by_id[key] for key in ids if key in by_id])


def detail(db, key, qr=False):
    if not isinstance(key, str):
        raise ValueError('Invalid post')
    if qr:
        if not db.execute('SELECT 1 FROM posts WHERE id=?', (key,)).fetchone():
            raise ValueError('Missing post')
        return report.rednote_access(key)
    records = library.posts(db, [key])
    if not records:
        raise ValueError('Missing post')
    post = records[0]
    if post['source'] in ('instagram','tiktok'):
        post['body'] = ''
    elif not post['body']:
        post['body'] = post['caption'].partition('\n')[2]
    return {k:post[k] for k in ('caption','body','transcript','ocr','analysis','use_audio')}
