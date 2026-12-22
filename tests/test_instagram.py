from contextlib import closing
import pytest

from personal_digest import instagram as ig, library, dashboard, report


def test_meta_and_creator_paths():
    sample = """<meta property="og:url" content="https://www.instagram.com/test_user/reel/AbC123/">
      <meta property="og:description" content="10 likes, 3 comments - test_user on May 23, 2026: &quot;DJ set
with friends &amp; guests&quot;. ">"""
    assert ig.parse_page(sample, 'AbC123') == ('@test_user', 'DJ set\nwith friends & guests')
    assert ig.parse_page(sample, 'Other1') == ('','')
    assert ig.parse_page('<meta name="description" content="Log in to Instagram">','AbC123') == ('','')
    assert ig.parse_link("https://www.instagram.com/author/p/ABC_123/?tracking=x")==('p','ABC_123')


@pytest.mark.parametrize('url', [
    'https://instagram.com.evil.test/reel/test123/',
    'https://user@www.instagram.com/p/test123/',
    'https://127.0.0.1/reel/test123/',
    'https://instagram.com/accounts/login/',
    'http://www.instagram.com/reel/test123/',
])
def test_only_instagram_permalinks(url):
    with pytest.raises(ValueError):
        ig.parse_link(url)


def test_multi_import_retry_and_dedup(tmp_path,monkeypatch):
    app=dashboard.Dashboard(tmp_path,tmp_path)
    def run():
        app.handle('/import',dict(links=links))
        app.worker.join(5)
        return app.handle('/posts')
    monkeypatch.setattr(ig,'media_url',lambda *args: None)
    calls=[]
    def fetch(route,code):
        calls.append((route,code))
        if code=='Empty123' and len(calls)==2:
            return '', ''
        return '@test','How I record a DJ set </script><script>'
    monkeypatch.setattr(ig,'fetch',fetch)
    links='https://instagram.com/reel/AbC123/?secret=token\nhttps://instagram.com/p/Empty123/'
    response=run()
    assert {p['topic'] for p in response['posts']}=={'DJing','Links'}
    response=run()
    assert len(response['posts'])==2
    assert calls==[('reel','AbC123'),('p','Empty123'),('reel','AbC123'),('p','Empty123')]
    assert all(p['evidence']=='Caption only' for p in response['posts'])
    assert all('?' not in p['app_link'] and 'qr' not in p for p in response['posts'])
    assert 'secret=token' not in app.handle('') and app.handle('').count('</script>')==1
    with closing(library.connect(app.db)) as db:
        assert library.save_goals(db,'DJ, dj, #Music，个人理财\nBasketball')==['DJ','Music','个人理财','Basketball']
        assert 'Caption only' in report.render(db)
