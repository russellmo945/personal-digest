import json
from contextlib import closing
from threading import Thread
import httpx
import pytest
from personal_digest import dashboard, enrich, library, rednote, report
from test_rednote import Feed, note, page


def test_profile_persists_escapes_and_clears(tmp_path):
    app = dashboard.Dashboard(tmp_path, tmp_path)
    value = "Cooking\nBasketball\nCooking\n</script><img src=x>"
    assert len(app.handle('/goals',dict(text=value))['goals']) == 3
    html = app.handle('')
    assert html.count('</script>') == 1 and '<img src=x>' not in html
    with closing(library.connect(app.db)) as db:
        assert library.goals(db)[0] == 'Cooking'
        with pytest.raises(ValueError):
            library.save_goals(db, 'a'*241)
        assert len(library.goals(db)) == 3
    assert app.handle('/goals',dict(text=''))['goals'] == []


def test_local_http(tmp_path):
    app = dashboard.Dashboard(tmp_path,tmp_path)
    server, base = dashboard.server(app)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        headers = {'X-Digest':'1','Origin':base.rsplit('/',1)[0]}
        assert httpx.get(base+'/status').status_code == 403
        assert httpx.get(base,headers={'Host':'malicious.example'}).status_code == 404
        assert httpx.post(base+'/goals',json={'text':'x'}).status_code == 403
        assert httpx.post(base+'/goals',headers=headers,json={'text':'Cooking'}).json()['goals']==['Cooking']
        assert httpx.get(base).headers['Cache-Control']=='no-store'
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def test_video_enrichment_repeat_and_private_fields(tmp_path,monkeypatch):
    row = dict(note(1,'篮球投篮'),type='video')
    client = Feed({'':page(row)})
    calls=[]
    url='http://demo.xhscdn.com/demo.mp4?private=secret'
    def fetch(ident,**kwargs):
        calls.append(ident)
        assert kwargs['xsec_token']=='do-not-store'
        return {'items':[{'id':ident,'note_card':{'desc':'Basketball practice',
            'video':{'media':{'stream':{'h264':[{'masterUrl':url}]}}}}}]}
    client.get_note_by_id=fetch
    def recognize(link,models):
        assert link.startswith('https://')
        return 'Track free throws over time.', 'Ten attempts',dict(errors=[])
    monkeypatch.setattr(enrich,'process_video',recognize)
    with closing(library.connect(tmp_path/'library.sqlite')) as db:
        assert rednote.sync(client,db,1,models=tmp_path)['videos']==1
        assert rednote.sync(client,db,1,models=tmp_path)['videos']==0
        assert len(calls)==1
        html=report.render(db)
        assert 'Track free throws' in html and 'Ten attempts',dict(errors=[]) in html
        assert 'do-not-store' not in html and 'private=secret' not in html


def test_title_tags_only_and_failures(tmp_path):
    row = dict(note(1,'Fitness'),type='video')
    client = Feed({'':page(row)})
    client.get_note_by_id=lambda ident,**kw:{'items':[{'id':ident,'note_card':{'desc':'#sports[话题]#'}}]}
    with closing(library.connect(tmp_path/'library.sqlite')) as db:
        assert rednote.sync(client,db,1,models=tmp_path)['no_stream']==1
        post=report.prepare(library.posts(db)[0])
        assert post['summary']=='Fitness' and post['evidence']=='Title + tags'
        assert not enrich.video_url({'stream':{'h264':[{'master_url':'https://example.org/file.mp4'}]}})


def test_temporary_clip_removed(monkeypatch,tmp_path):
    files=[]
    class Stream:
        def __enter__(self): return self
        def __exit__(self,*args): pass
        def raise_for_status(self): pass
        def iter_bytes(self,size): yield b'clip'
    monkeypatch.setattr(httpx,'stream',lambda *a,**kw:Stream())
    def fake_extract(path,models):
        files.append(path)
        assert path.read_bytes()==b'clip'
        raise ValueError('failed decode')
    monkeypatch.setattr(enrich,'extract',fake_extract)
    with pytest.raises(ValueError):
        enrich.process_video('https://cdn.xhscdn.com/test.mp4',tmp_path)
    assert files and not files[0].exists()


def test_video_review_tracks_evidence_and_excludes_background_audio(tmp_path):
    post = rednote.parse_note(dict(note(1,'Recipe'),type='video'))
    with closing(library.connect(tmp_path/'library.sqlite')) as db, db:
        library.put(db,dict(post,transcript='Background song',ocr='Cook the vegetables'))
        library.review_video(db,library.posts(db)[0],'Reviewed recipe',use_audio=False)
        prepared=report.prepare(library.posts(db)[0])
        assert prepared['summary']=='Reviewed recipe'
        assert prepared['evidence']=='On-screen text'
        assert prepared['transcript']=='Background song'
        library.put(db,dict(post,transcript='A new voiceover'))
        revised=report.prepare(library.posts(db)[0])
        assert revised['summary']!='Reviewed recipe'
        assert 'Speech' in revised['evidence']
        assert 'Reviewed recipe' not in report.render(db)


def test_background_import(tmp_path,monkeypatch):
    from threading import Event
    gate = Event()
    app = dashboard.Dashboard(tmp_path,tmp_path)
    def worker(db,batch,models,progress):
        progress("Checking")
        gate.wait(3)
        return ['Result']
    monkeypatch.setattr(dashboard.links,'import_links',worker)
    start = app.handle('/import',dict(links='https://instagram.com/p/AbCd123/'))
    assert start['busy']
    with pytest.raises(ValueError):
        app.handle('/import',dict(links='https://instagram.com/p/AbCd123/'))
    gate.set()
    app.worker.join(5)
    assert app.handle('/status')['results']==['Result']
    assert app.handle('/posts')['revision']==1
    html=app.handle('')
    assert 'Sync RedNote' not in html and 'Import links' in html
    assert 'id="draft" aria-label="Interest tags"' in html and 'tag.onclick' not in html
    assert 'id="topics"' in html and 'id="mobileTopic"' in html
    assert 'function featuredIdeas(' in html and '__DIGEST__' not in html


def test_failed_worker_does_not_leak_share(tmp_path,monkeypatch):
    app = dashboard.Dashboard(tmp_path,tmp_path)
    def fail(*args):
        raise ValueError('secret')
    monkeypatch.setattr(dashboard.links,'import_links',fail)
    app.run(['secret'])
    assert not app.state['busy'] and app.state['stage']=='error'
    assert 'secret' not in str(app.state)
