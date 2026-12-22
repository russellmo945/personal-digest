from contextlib import closing
from pathlib import Path

import pytest
import yt_dlp

from personal_digest import videos, enrich, links, library, report


YT = 'https://www.youtube.com/watch?v=AbcDEF_9-87'
TT = 'https://www.tiktok.com/@some_creator/video/1234567891234567890'


def test_clean_links_and_identities():
    video = videos.parse_link(YT+'&list=WL&index=3')
    assert videos.permalink(video) == YT
    assert videos.parse_link('https://youtu.be/AbcDEF_9-87?si=abc') == video
    assert videos.parse_link('https://youtube.com/shorts/AbcDEF_9-87') == video
    assert videos.permalink(videos.parse_link(TT+'?tracking=private')) == TT
    for url in ['https://youtube.com/playlist?list=WL',YT+'&v=abcdefghi12',
                'https://www.tiktok.com/@foo/video/short']:
        with pytest.raises(ValueError):
            videos.parse_link(url)
    assert videos.parse_link('https://youtube.com.evil.example/watch?v=AbcDEF_9-87') is None


def test_public_video_path(tmp_path,monkeypatch):
    loaded,files = [],[]
    class FakeDL:
        def __init__(self,config):
            assert config['noplaylist'] and not config.get('cookiesfrombrowser')
            self.path = Path(config['outtmpl'])

        def __enter__(self):
            return self

        def __exit__(self,*args):
            pass

        def extract_info(self,url,download):
            assert not download
            loaded.append(url)
            item = videos.parse_link(url)
            return dict(id=item['id'].split(':')[1],extractor_key=item['source'],
                        uploader_id='999999',title='Foam rolling for basketball',
                        description='Easy breakfast',protocol='https',ext='mp4',
                        url='https://cdn.'+('googlevideo.com' if url==YT else 'tiktok.com')+'/private')

        def process_info(self,info):
            self.path.write_bytes(b'test')
            files.append(self.path)

    monkeypatch.setattr(yt_dlp,'YoutubeDL',FakeDL)
    monkeypatch.setattr(enrich,'extract',lambda *args:('speech','words',dict(errors=[],audio=True)))
    with closing(library.connect(tmp_path/'library.sqlite')) as db:
        for _ in range(2):
            links.import_links(db,[YT+'&list=WL',TT+'?secret=foo'],tmp_path,lambda msg:None)
        assert loaded == [YT,TT] and all(not f.exists() for f in files)
        records=report.records_for(db)
        assert {p['app_link']:p['topic'] for p in records} == {YT:'Fitness',TT:'Cooking'}
        assert all(p['transcript']=='speech' and p['ocr']=='words' for p in records)
        assert 'secret=foo' not in report.render(db)


def test_mobility_classification(tmp_path):
    with closing(library.connect(tmp_path/'library.sqlite')) as db:
        key='instagram:Test123'
        db.execute('INSERT INTO instagram_links VALUES(?,?)',(key,'p'))
        library.put(db,dict(source='instagram',id=key,kind='video',
                            caption='FOLLOW ALONG IN MY APP\n#mobility #stretching #yoga'))
        post=report.records_for(db)[0]
        assert post['topic']=='Fitness' and 'APP' not in post['title']
        assert 'APP' in post['caption']
    assert report.topic('An active or dynamic stretch')=='Fitness'
    assert report.topic('Social mobility and housing') is None
    assert report.topic('Mixing vocals')=='Music'
    assert report.topic('Canadian finance')=='Finance'
