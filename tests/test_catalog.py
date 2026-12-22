"""Performance contracts use counts of work, not machine-specific timings."""
from contextlib import closing
from unittest.mock import Mock

import pytest

from personal_digest import catalog, dashboard, enrich, library, links, report


def video(i):
    return dict(id=f'rednote:{i:024x}', kind='video', caption='Fitness drills',
                transcript='Ball handling 篮球 100% fast_drill', ocr=f'Screen {i}')


def seed(path, count):
    with closing(library.connect(path / 'library.sqlite')) as db, db:
        for i in range(count):
            library.put(db, video(i))


def ready(app):
    if hasattr(app, 'worker'):
        app.worker.join(10)
    assert app.state['stage'] in ('idle', 'done')


def test_incremental_dashboard(tmp_path, monkeypatch):
    seed(tmp_path, 3)
    prepare = Mock(wraps=report.prepare)
    monkeypatch.setattr(report, 'prepare', prepare)
    monkeypatch.setattr(report, 'snapshot', lambda *args: pytest.fail("automatic export"))
    app = dashboard.Dashboard(tmp_path, tmp_path)
    ready(app)
    assert prepare.call_count == 3
    app = dashboard.Dashboard(tmp_path, tmp_path)
    assert not app.state['busy']
    assert len(app.handle('/posts')['posts']) == 3
    assert 'Ball handling' not in app.handle('')
    assert 'data:image/png;base64,' not in app.handle('')
    key = video(1)['id']
    assert app.handle('/detail', {'id':key})['transcript'] == video(1)['transcript']
    assert app.handle('/qr', {'id':key})['qr'].startswith('data:image/png;base64,')
    assert prepare.call_count == 3
    with closing(library.connect(app.db)) as db, db:
        library.put(db, dict(video(1), transcript='Crossovers and layups.'))
    app = dashboard.Dashboard(tmp_path, tmp_path)
    ready(app)
    assert prepare.call_count == 4
    assert app.handle('/search', {'query':'crossOVER'})['ids'] == [key]
    assert key not in app.handle('/search', {'query':'handling'})['ids']
    app.handle('/goals', {'text':'Basketball'})
    ready(app)
    assert prepare.call_count == 4
    assert all('Basketball' in p['tags'] for p in app.handle('/posts')['posts'])
    with closing(library.connect(app.db)) as db, db:
        db.execute("DELETE FROM posts WHERE id=?", (key,))
    assert not app.handle('/search', {'query':'crossOVER'})['ids']
    assert len(app.handle('/posts')['posts']) == 2


def test_indexed_search_and_paging(tmp_path):
    seed(tmp_path, 26)
    with closing(library.connect(tmp_path/'library.sqlite')) as db:
        catalog.install(db)
        assert catalog.refresh(db) == 26
        for term in ('ball HAND','篮球','100%', 'fast_drill', 'reen'):
            assert len(catalog.search(db, term)['ids']) == 26
        for term in ('ball_hand', 'ball%hand', 'unrelated'):
            assert not catalog.search(db, term)['ids']
        ids = [video(i)['id'] for i in range(24)]
        assert [p['id'] for p in catalog.cards(db, ids)['posts']] == ids
        with pytest.raises(ValueError):
            catalog.cards(db, ids + [video(25)['id']])
        with pytest.raises(ValueError):
            catalog.detail(db, 'wrong', qr=True)
        with pytest.raises(ValueError):
            catalog.search(db, None)
        with db:
            db.execute("INSERT INTO details(id,body) VALUES(?,?)", (ids[0], 'new description'))
        assert catalog.refresh(db) == 1
        assert catalog.search(db,'description')['ids'] == [ids[0]]


def test_review_and_version_invalidation(tmp_path, monkeypatch):
    seed(tmp_path, 2)
    with closing(library.connect(tmp_path/'library.sqlite')) as db:
        catalog.install(db)
        catalog.refresh(db)
        post = library.posts(db)[0]
        with db:
            library.review_video(db, post, 'Reviewer correction', use_audio=False)
        assert catalog.refresh(db) == 1
        assert catalog.search(db, 'correction')['ids'] == [post['id']]
        assert catalog.detail(db,post['id'])['use_audio'] == 0
        with db:
            library.put(db, dict(post, transcript='Revised audio'))
        assert catalog.refresh(db) == 1
        assert not catalog.search(db, 'correction')['ids']
        monkeypatch.setattr(catalog,'version', lambda:'new-version')
        assert catalog.refresh(db) == 2
        assert catalog.refresh(db) == 0


def test_resumes_at_last_committed_chunk(tmp_path, monkeypatch):
    seed(tmp_path, 401)
    with closing(library.connect(tmp_path/'library.sqlite')) as db:
        catalog.install(db)
        original = catalog.derive
        def interrupted(records, goals):
            if len(records) == 1:
                raise RuntimeError('interrupted')
            return original(records, goals)
        with monkeypatch.context() as m:
            m.setattr(catalog,'derive',interrupted)
            with pytest.raises(RuntimeError):
                catalog.refresh(db)
    with closing(library.connect(tmp_path/'library.sqlite')) as db:
        assert catalog.refresh(db) == 1
        assert len(catalog.search(db,'handling')['ids']) == 401


def test_export_on_request(tmp_path):
    seed(tmp_path, 1)
    app = dashboard.Dashboard(tmp_path,tmp_path)
    ready(app)
    target = tmp_path/'report.html'
    assert not target.exists()
    app.handle('/export', {})
    ready(app)
    html = target.read_text()
    assert 'Ball handling' in html and 'data:image/png;base64,' in html


def test_completed_rednote_has_no_network_or_media_work(tmp_path,monkeypatch):
    seed(tmp_path,1)
    with closing(library.connect(tmp_path/'library.sqlite')) as db:
        key=video(0)['id']
        enrich.save_result(db,key,('speech','screen',dict(errors=[])))
        monkeypatch.setattr(links,'rednote_share',lambda *_:pytest.fail('network request'))
        url='https://www.xiaohongshu.com/explore/'+key.split(':')[1]
        assert 'Already' in links.import_one(db,url,tmp_path,None,set())



def test_single_decode_for_levels_and_speech(tmp_path,monkeypatch):
    import av
    import numpy as np
    from faster_whisper import audio
    from types import SimpleNamespace
    samples = np.ones(16000, dtype='float32') * 0.5
    decode = Mock(return_value=samples)
    monkeypatch.setattr(audio, 'decode_audio', decode)
    model = Mock()
    model.transcribe.return_value = ([], SimpleNamespace(language='en'))
    monkeypatch.setattr(enrich,'recognizer',lambda _:model)
    stream = SimpleNamespace(time_base=1)
    movie = Mock(duration=av.time_base,streams=SimpleNamespace(video=[stream],audio=[stream]))
    movie.decode.return_value = iter([])
    from contextlib import nullcontext
    monkeypatch.setattr(av, 'open', lambda *args, **kwargs: nullcontext(movie))
    info = enrich.extract('example.mp4',tmp_path)[2]
    assert info['rms_dbfs'] == info['peak_dbfs'] == -6.0
    assert not info['errors']
    decode.assert_called_once()
    assert model.transcribe.call_args.args[0] is samples


def test_user_tags_refresh_without_resummarizing(tmp_path, monkeypatch):
    seed(tmp_path, 2)
    app = dashboard.Dashboard(tmp_path,tmp_path)
    ready(app)
    monkeypatch.setattr(report,'prepare',lambda *a,**k:pytest.fail("Unexpected refresh"))
    app.handle('/goals', {'text':'Fitness'})
    ready(app)
    assert all(row['tags']==['Fitness'] for row in app.handle('/posts')['posts'])
    assert not app.handle('/goals', {'text':'Fitness'})['busy']
    assert len(app.handle('/search', {'query':'handling'})['ids'])==2
