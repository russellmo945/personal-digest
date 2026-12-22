"""End-to-end SQLite tests using a fictional paginated favorites list."""
import base64
from contextlib import closing
import json

import pytest

from personal_digest import library, rednote, report


class Feed:
    def __init__(self, pages, uid="test-account"):
        self.pages = pages
        self.uid = uid

    def get_self_info(self):
        return {"basic_info": {"user_id": self.uid}}

    def get_user_favorites(self, uid, cursor):
        assert uid == self.uid
        return self.pages[cursor]


def note(n, title):
    return dict(note_id=f"{n:024d}", display_title=title, user={"nickname": "Fiction"},
                xsec_token="do-not-store", cover={"url": "do-not-store"})


def page(*notes, cursor=""):
    return dict(notes=list(notes), has_more=bool(cursor), cursor=cursor)


def run(path, feed, pages=2):
    with closing(library.connect(path/"library.sqlite")) as db:
        return rednote.sync(feed, db, pages)


def test_restarts_overlap_edits_and_rednote_only_search(tmp_path):
    a,b,c = note(1,"力量训练"),note(2,"SQL"),note(3,"AI")
    feed = Feed({"":page(a,b,cursor="next"),"next":page(b)})
    assert run(tmp_path,feed)["added"]==2
    feed.pages[""]=page(c,note(1,"深蹲训练"),cursor="next")
    change = run(tmp_path,feed)
    assert (change["added"],change["updated"])==(1,1)
    repeat = run(tmp_path,feed)
    assert repeat["added"]==repeat["updated"]==0
    with closing(library.connect(tmp_path/"library.sqlite")) as db:
        assert len(library.posts(db))==3
        assert db.execute("SELECT COUNT(*) FROM rednote_runs").fetchone()[0]==3
    report.main(["--library",str(tmp_path),"fitness"])
    html=(tmp_path/"search.html").read_text()
    assert "深蹲训练" in html and "rednote:"+a["note_id"] in html
    assert "do-not-store" not in html and "do-not-store" not in (tmp_path/"library.sqlite").read_bytes().decode(errors="ignore")


def test_interrupted_scan_never_commits_a_partial_run(tmp_path):
    feed=Feed({"":page(note(1,"a"))})
    run(tmp_path,feed)
    feed.pages={"":page(note(2,"b"),cursor="x"),"x":page(note(3,"c"),cursor="x")}
    with pytest.raises(ValueError,match="pagination"):
        run(tmp_path,feed)
    with pytest.raises(PermissionError):
        run(tmp_path,Feed({},uid="different-account"))
    with closing(library.connect(tmp_path/"library.sqlite")) as db:
        assert len(library.posts(db))==1
        assert db.execute("SELECT COUNT(*) FROM rednote_runs").fetchone()[0]==1


def test_report_embeds_per_post_app_links_and_local_qrs(tmp_path):
    video = dict(note(1, "Recipe"), type="video")
    run(tmp_path, Feed({"": page(video, note(2, "Photo"))}))
    report.main(["--library", str(tmp_path)])
    html = (tmp_path/"report.html").read_text()
    payload, _ = json.JSONDecoder().raw_decode(html.split("const data=", 1)[1])
    assert "www.xiaohongshu.com/explore/" not in html
    assert len({p["qr"] for p in payload["posts"]}) == 2
    for post in payload["posts"]:
        assert post["app_link"] == "xhsdiscover://item/" + post["id"].split(":")[1]
        assert post["qr"].startswith("data:image/png;base64,")
        assert base64.b64decode(post["qr"].split(",")[1]).startswith(b"\x89PNG")
    with pytest.raises(ValueError):
        report.rednote_access("rednote:" + video["note_id"] + "?token=private")


def test_limit_and_missing_text_are_visible(tmp_path):
    feed=Feed({"":page(note(1,""),cursor="second"),"second":page(note(2,"food"))})
    stats=run(tmp_path,feed,1)
    assert stats["more_available"] and stats["with_text"]==0
    stats=run(tmp_path,feed)
    assert stats["added"]==1 and not stats["more_available"]


def test_nested_note_and_untrusted_id():
    item=rednote.parse_note({"id":"c"*24,"note_card":{"title":"Meal prep","desc":"Rice","type":"video"}})
    assert item["caption"]=="Meal prep\nRice" and item["kind"]=="video"
    with pytest.raises(ValueError):
        rednote.parse_note({"id":"../../private"})
