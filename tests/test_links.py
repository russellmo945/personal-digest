import json
from contextlib import closing

import httpx
import pytest

from personal_digest import links, library, report, enrich, instagram

ID = 'a'*24
SHORT = 'https://xhslink.com/o/123XYZ'
LONG = 'https://www.rednote.com/discovery/item/'+ID+'?type=video&xsec_token=secret'
INSTA = 'https://www.instagram.com/reel/AbCd123/?tracker=secret'


def site(monkeypatch, respond):
    Client = httpx.Client
    monkeypatch.setattr(httpx,'Client',lambda **kw:Client(transport=httpx.MockTransport(respond),**kw))


def test_mixed_import_and_upgrade(tmp_path, monkeypatch):
    card = dict(noteId=ID,type='video',title='A post',desc='Practice',
                user=dict(nickName='Author'), video=dict(media=dict(stream=dict(
                h264=[dict(masterUrl='http://cdn.rednotecdn.com/clip.mp4?secret')]))))
    def respond(request):
        if str(request.url)==SHORT:
            return httpx.Response(302,headers={'location':LONG})
        assert str(request.url)==LONG
        body = json.dumps(dict(noteData=dict(data=dict(noteData=card))))
        return httpx.Response(200,html='<script>window.__INITIAL_STATE__='+body+'</script>')
    site(monkeypatch,respond)
    monkeypatch.setattr(instagram,'fetch',lambda *args:('@author','A post'))
    monkeypatch.setattr(instagram,'media_url',lambda *args:'https://cdn.cdninstagram.com/test.mp4')
    calls=[]
    def process(url,models,progress):
        calls.append(url)
        return 'Practice DJ sets','mixing',dict(audio=True,errors=[],rms_dbfs=-10)
    monkeypatch.setattr(enrich,'process_video',process)
    with closing(library.connect(tmp_path/'library.sqlite')) as db:
        library.put(db,dict(id='instagram:AbCd123',kind='video',source='instagram',caption='Old'))
        batch=links.urls('标题 '+SHORT+' Copy and open rednote\n'+INSTA+' '+INSTA)
        for _ in range(2):
            results=links.import_links(db,batch,tmp_path,lambda msg:None)
        assert len(calls)==2 and all('Already' in r for r in results)
        posts=report.records_for(db)
        assert len(posts)==2 and all(p['topic']=='DJing' for p in posts)
        assert all('Speech' in p['evidence'] and p['analysis']['audio'] for p in posts)
        assert 'secret' not in report.render(db)


@pytest.mark.parametrize('destination',['https://example.org/', 'http://127.0.0.1/a',
                                        'https://www.rednote.com/login'])
def test_no_external_redirect_or_login(monkeypatch,destination):
    seen=[]
    def respond(request):
        seen.append(request.url)
        return httpx.Response(302,headers={'Location':destination})
    site(monkeypatch,respond)
    saved=links.rednote_share(LONG)
    assert len(seen)==1 and saved['id']=='rednote:'+ID and not saved['stream']


def test_validate():
    with pytest.raises(ValueError):
        links.urls((SHORT+' ')*11)
    with pytest.raises(ValueError):
        links.rednote_id('https://xhslink.com.evil.com/o/123')
    assert not enrich.allowed_media('https://bad.net/movie.mp4')
    assert not enrich.allowed_media('https://cdn.cdninstagram.com/a.m3u8')
    assert links.parse_card('window.__INITIAL_STATE__={"noteData":{"data":{"noteData":{"noteId":"wrong"}}}}',ID)=={}



def test_real_mp4_audio_levels_and_partial_retry(tmp_path,monkeypatch):
    import av
    import numpy as np
    from fractions import Fraction

    path = tmp_path/'sample.mp4'
    with av.open(str(path),'w') as output:
        video=output.add_stream('mpeg4',rate=1)
        video.width=video.height=64
        audio=output.add_stream('aac',rate=16000)
        audio.layout='mono'
        frame=av.VideoFrame.from_ndarray(np.zeros((64,64,3),dtype=np.uint8),format='rgb24')
        for packet in video.encode(frame)+video.encode():
            output.mux(packet)
        wave=(0.5*np.sin(2*np.pi*440*np.arange(16000)/16000)).astype('float32')
        sound=av.AudioFrame.from_ndarray(wave[None,:],format='fltp',layout='mono')
        sound.sample_rate=16000
        sound.time_base=Fraction(1,16000)
        for packet in audio.encode(sound)+audio.encode():
            output.mux(packet)
    def fail(models):
        raise RuntimeError
    monkeypatch.setattr(enrich,'recognizer',fail)
    monkeypatch.setattr(enrich,'reader',lambda:lambda frame: ([(None,'Example',.99)],None))
    messages=[]
    result=enrich.extract(path,tmp_path,messages.append)
    speech,screen,info=result
    assert info['audio'] and info['errors']==['transcription']
    assert speech=='' and screen=='Example'
    assert info['rms_dbfs']==pytest.approx(-9,abs=1)
    assert info['peak_dbfs']==pytest.approx(-6,abs=2)
    assert any('Frame 1' in m for m in messages)
    with closing(library.connect(tmp_path/'library.sqlite')) as db:
        key='rednote:'+ID
        library.put(db,dict(id=key,kind='video',transcript='previous text'))
        enrich.save_result(db,key,result)
        assert not db.execute('SELECT media_complete FROM details').fetchone()[0]
        assert library.posts(db)[0]['transcript']=='previous text'


def test_ambiguous_opening_does_not_decide_language(monkeypatch,tmp_path):
    import numpy as np
    from faster_whisper import audio
    votes=iter([('cy',.6),('en',.5),('en',.6),('en',.7),('en',.6)])
    class Recognizer:
        def detect_language(self,audio):
            assert len(audio)==480000
            return (*next(votes),[])
        def transcribe(self,samples,**options):
            assert options['language']=='en'
            return ['test'],None
    monkeypatch.setattr(enrich,'recognizer',lambda models:Recognizer())
    monkeypatch.setattr(audio,'decode_audio',lambda *a,**kw:np.zeros(180*16000,dtype='float32'))
    info={}
    assert enrich.speech_segments('example',tmp_path,180,info)==['test']
    assert info['language']=='en'
