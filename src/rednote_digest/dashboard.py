"""Local dashboard for shared posts."""
import argparse
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import secrets
import threading
import webbrowser

from . import links, library, report


class Dashboard:
    def __init__(self, folder, models):
        self.folder, self.models = folder, models
        self.db = folder/'library.sqlite'
        self.lock = threading.RLock()
        self.state = dict(busy=False, revision=0, msg='', results=[], stage='idle')
        with closing(library.connect(self.db)) as db:
            report.snapshot(db, folder/'report.html')

    def progress(self, msg):
        with self.lock:
            self.state.update(msg=msg)

    def run(self, batch):
        try:
            with closing(library.connect(self.db)) as db:
                results = links.import_links(db,batch,self.models,self.progress)
                with self.lock:
                    report.snapshot(db,self.folder/'report.html')
            stage, msg = 'done', 'Finished checking links'
        except Exception:
            stage, msg, results = 'error', 'Import interrupted. Check your library and retry.', []
        with self.lock:
            self.state.update(busy=False, revision=self.state['revision']+1,
                              msg=msg, results=results, stage=stage)

    def handle(self, action, value=None):
        with self.lock:
            if action == '':
                with closing(library.connect(self.db)) as db:
                    return report.render(db,live=True,revision=self.state['revision'])
            if action == '/goals':
                with closing(library.connect(self.db)) as db:
                    goals = library.save_goals(db,value.get('text'))
                    report.snapshot(db,self.folder/'report.html')
                    return dict(goals=goals)
            if action == '/posts':
                with closing(library.connect(self.db)) as db:
                    return dict(posts=report.records_for(db),revision=self.state['revision'])
            if action == '/import':
                if self.state['busy']:
                    raise ValueError('An import is running')
                batch = links.urls(value.get('links'))
                self.state.update(busy=True,msg='Reading links…',results=[],stage='import')
                self.worker = threading.Thread(target=self.run,args=(batch,),daemon=False)
                self.worker.start()
            return self.state.copy()


def server(app):
    prefix = '/'+secrets.token_urlsafe(24)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):
            pass

        def dispatch(self):
            if self.headers.get('Host')!=host or not self.path.startswith(prefix):
                return self.send_error(404)
            action = self.path[len(prefix):]
            if (self.command,action) not in [('GET',''),('GET','/status'),('GET','/posts'),('POST','/goals'),('POST','/import')]:
                return self.send_error(404)
            if action and self.headers.get('X-Digest')!='1':
                return self.send_error(403)
            data = None
            if self.command=='POST':
                if self.headers.get('Origin')!='http://'+host or self.headers.get_content_type()!='application/json':
                    return self.send_error(403)
                try:
                    size = int(self.headers.get('Content-Length','0'))
                    if not 0<size<=16384:
                        raise ValueError
                    data = json.loads(self.rfile.read(size))
                    if not isinstance(data,dict):
                        raise ValueError
                except ValueError:
                    return self.send_error(400)
            try:
                result = app.handle(action,data)
            except ValueError:
                return self.send_error(400)
            body = (json.dumps(result) if action else result).encode()
            self.send_response(200)
            self.send_header('Content-Type','application/json' if action else 'text/html; charset=utf-8')
            self.send_header('Content-Length',str(len(body)))
            self.send_header('Cache-Control','no-store')
            self.send_header('Referrer-Policy','no-referrer')
            self.send_header('Content-Security-Policy',"frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(body)
        do_GET = do_POST = dispatch

    srv = ThreadingHTTPServer(('127.0.0.1',0), Handler)
    host = f'127.0.0.1:{srv.server_port}'
    return srv, 'http://'+host+prefix


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--library',type=Path,default=Path('data/rednote'))
    parser.add_argument('--models',type=Path,default=Path('.cache/models'))
    parser.add_argument('--no-browser',action='store_true')
    args = parser.parse_args()
    srv, link = server(Dashboard(args.library,args.models))
    print(link,flush=True)
    if not args.no_browser:
        webbrowser.open(link)
    with srv:
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__=='__main__':
    main()
