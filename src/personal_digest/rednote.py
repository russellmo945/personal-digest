"""Read RedNote favorites into a local library. Enrich accessible posts with local text extraction."""
import argparse
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
import logging
from pathlib import Path
import re
import sys
from unittest.mock import patch

from . import library, report

SERVICE = "personal-content-intelligence.rednote"


def parse_note(row):
    card = row.get("note_card") or row
    ident = row.get("note_id") or card.get("note_id") or row.get("id")
    if not isinstance(ident, str) or not re.fullmatch("[a-fA-F0-9]{24}", ident):
        raise ValueError("Unexpected RedNote ID")
    title = card.get("display_title") or card.get("title") or ""
    body = card.get("desc") or ""
    user = card.get("user") or row.get("user") or {}
    creator = user.get("nickname") or user.get("nick_name") or ""
    caption = "\n".join(dict.fromkeys(t.strip() for t in (title, body) if t.strip()))
    return dict(id="rednote:"+ident.lower(), creator=creator, caption=caption,
                kind="video" if card.get("type")=="video" else "note")


def scan(client, uid, pages, contexts=None):
    items, cursors = {}, set()
    cursor = ""
    for number in range(1, pages+1):
        cursors.add(cursor)
        page = client.get_user_favorites(uid, cursor=cursor)
        rows = page.get("notes")
        if not isinstance(rows, list) or page.get("has_more") not in (0,1):
            raise ValueError("Incomplete collection response")
        for row in rows:
            item = parse_note(row)
            if item["id"] not in items or len(item["caption"]) > len(items[item["id"]]["caption"]):
                items[item["id"]] = item
                if contexts is not None:
                    contexts[item["id"]] = row.get("xsec_token") or (row.get("note_card") or {}).get("xsec_token") or ""
        if not page["has_more"]:
            return items, number, False
        cursor = page.get("cursor")
        if not rows or not isinstance(cursor,str) or not cursor or cursor in cursors:
            raise ValueError("Incomplete pagination")
    return items, pages, True


def sync(client, db, pages, *, models=None, progress=print):
    info = client.get_self_info()
    uid = info.get("user_id") or (info.get("basic_info") or {}).get("user_id")
    if not uid or info.get("guest"):
        raise PermissionError("Sign in again")
    owner = hashlib.sha256(str(uid).encode()).hexdigest()
    db.execute("""CREATE TABLE IF NOT EXISTS rednote_runs (
        run INTEGER PRIMARY KEY, owner TEXT NOT NULL, checked_at TEXT NOT NULL,
        scanned INTEGER, added INTEGER, updated INTEGER, with_text INTEGER,
        pages INTEGER, more_available INTEGER)""")
    last = db.execute("SELECT owner FROM rednote_runs LIMIT 1").fetchone()
    if last and last["owner"] != owner:
        raise PermissionError("Use a separate library per account")
    contexts = {}
    items, count, more = scan(client, uid, pages, contexts)
    if not items:
        raise ValueError("No saved posts returned")
    added = updated = 0
    with db:
        db.execute("BEGIN IMMEDIATE")
        bound = db.execute("SELECT owner FROM rednote_runs LIMIT 1").fetchone()
        if bound and bound["owner"] != owner:
            raise PermissionError("Account changed")
        for ident, item in items.items():
            old = db.execute("SELECT kind,caption,creator FROM posts WHERE id=?", (ident,)).fetchone()
            if old is None:
                added += 1
            else:
                for key in ("creator","caption"):
                    item[key] = item[key] or old[key]
                if all(item[k]==old[k] for k in old.keys()):
                    continue
                updated += 1
            library.put(db, item)
        metrics = dict(scanned=len(items), added=added, updated=updated,
                       with_text=sum(bool(p["caption"]) for p in items.values()),
                       pages=count, more_available=more)
        db.execute("""INSERT INTO rednote_runs
            (owner,checked_at,scanned,added,updated,with_text,pages,more_available)
            VALUES (?,?,?,?,?,?,?,?)""",
            (owner,datetime.now(timezone.utc).isoformat(),*metrics.values()))
    if models is not None:
        from .enrich import enrich
        metrics.update(enrich(client, db, items, contexts, models, progress))
    return metrics


def qr_session():
    from xhs_cli import qr_login
    if not sys.stdout.isatty():
        raise RuntimeError("Interactive terminal required for QR sign-in")
    print("Scan with RedNote and confirm on your phone. This reads your saved notes.")
    # The pinned CLI normally saves cookies in the user's home on QR success.
    with patch.object(qr_login, "save_cookies", lambda _: None):
        return qr_login.qrcode_login(on_status=lambda _: None, prefer_browser_assisted=False)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--library", type=Path, default=Path("data/rednote"))
    parser.add_argument("--pages", type=int, default=2, help="Maximum pages per run, starting at the newest page")
    parser.add_argument("--models", type=Path, default=Path(".cache/models"))
    parser.add_argument("--titles-only", action="store_true")
    auth = parser.add_mutually_exclusive_group()
    auth.add_argument("--remember", action="store_true", help="Save validated login in macOS Keychain")
    auth.add_argument("--reuse", action="store_true", help="Read this library's Keychain login, no QR fallback")
    auth.add_argument("--forget", action="store_true", help="Delete this library's Keychain login")
    args = parser.parse_args(argv)
    if args.pages < 1:
        parser.error("--pages must be positive")
    folder = args.library.resolve()
    key = hashlib.sha256(str(folder).encode()).hexdigest()
    logging.getLogger("xhs_cli").setLevel(logging.CRITICAL)
    try:
        if args.remember or args.reuse or args.forget:
            from keyring.backends.macOS import Keyring
            vault = Keyring()
            if args.forget:
                vault.delete_password(SERVICE,key)
                print("Removed the local RedNote login.")
                return 0
        from xhs_cli.client import XhsClient
        if args.reuse:
            value = vault.get_password(SERVICE,key)
            if not value:
                print("No login for this library. Start with --remember.",file=sys.stderr)
                return 1
            session = json.loads(value)
        else:
            session = qr_session()
        with XhsClient(session,max_retries=1) as client, closing(library.connect(folder/"library.sqlite")) as db:
            stats = sync(client,db,args.pages,models=None if args.titles_only else args.models)
            print(json.dumps(stats),flush=True)
            if args.remember or args.reuse:
                saved = {k:client.cookies[k] for k in ("a1","webId","web_session","web_session_sec")
                         if client.cookies.get(k)}
                if saved != session or args.remember:
                    try:
                        vault.set_password(SERVICE,key,json.dumps(saved))
                    except Exception:
                        print("Sync complete. Login could not be saved to Keychain.",file=sys.stderr)
        return report.main(["--library",str(folder)])
    except Exception as exc:
        print(f"RedNote sync failed ({type(exc).__name__}). Check login, library account and connection.",
              file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
