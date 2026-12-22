"""Local dashboard for shared posts."""
import argparse
from contextlib import closing
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import secrets
import threading
import webbrowser

from . import catalog, links, library, report


class Dashboard:
    def __init__(self, folder, models):
        self.folder, self.models = folder, models
        self.db = folder/'library.sqlite'
        self.lock = threading.RLock()
        self.state = dict(busy=False, revision=0, msg='', results=[], stage='idle')
        with closing(library.connect(self.db)) as db:
            catalog.install(db)
            if catalog.stale(db, catalog.encode(library.goals(db)), limit=1):
                self.start("index", "Preparing the library for its first use…")

    def start(self, stage, msg, batch=None):
        if self.state['busy']:
            raise ValueError("A background job is already running")
        self.state.update(busy=True, msg=msg, results=[], stage=stage)
        self.worker = threading.Thread(target=self.run, args=(batch, stage), daemon=False)
        self.worker.start()
        return self.state.copy()

    def progress(self, msg):
        with self.lock:
            self.state.update(msg=msg)

    def run(self, batch, stage='import'):
        results = []
        try:
            with closing(library.connect(self.db)) as db:
                if stage == 'export':
                    report.snapshot(db, self.folder/'report.html')
                    msg = "Offline report saved as report.html in your library folder."
                else:
                    if stage == 'import':
                        results = links.import_links(db, batch, self.models, self.progress)
                    catalog.refresh(db, self.progress)
                    msg = 'Finished checking links' if stage == 'import' else 'Library ready.'
            status = 'done'
        except Exception:
            status = 'error'
            msg = {'import':'Import interrupted. Check your library and retry.',
                   'export':'Could not save the offline report. Please try again.',
                   'index':'Could not prepare the library. Check Node.js and restart the dashboard.'}[stage]
        with self.lock:
            self.state.update(busy=False, revision=self.state['revision']+int(stage!='export'),
                              msg=msg, results=results, stage=status)

    def handle(self, action, value=None):
        with self.lock:
            if action == '/status':
                return self.state.copy()
            if action == '/import':
                return self.start('import', 'Reading links…', links.urls(value.get('links')))
            if action == '/export':
                return self.start('export', 'Saving a full offline report…')
            if action == '/goals':
                if self.state['busy']:
                    raise ValueError("A background job is already running")
                with closing(library.connect(self.db)) as db:
                    goals = library.save_goals(db, value.get('text'))
                    if catalog.stale(db, catalog.encode(goals), limit=1):
                        self.start('index', 'Updating your interest matches…')
                    return dict(goals=goals, busy=self.state['busy'])
            revision = self.state['revision']
            preparing = self.state['stage'] == 'index'
        # Keep reads and serialization outside the worker's progress lock.
        with closing(library.connect(self.db)) as db:
            if action in ('', '/posts'):
                payload = (dict(posts=[], goals=library.goals(db), revision=revision,
                                indexed=True, preparing=True)
                           if preparing else catalog.listing(db, revision))
                if action:
                    return payload
                return report.page_for(dict(payload, live=True, date=date.today().isoformat()))
            if action == '/search':
                return catalog.search(db, value.get('query'))
            if action == '/cards':
                return catalog.cards(db, value.get('ids'))
            if action in ('/detail', '/qr'):
                return catalog.detail(db, value.get('id'), qr=action == '/qr')
        raise ValueError('Unknown action')


def server(app):
    prefix = '/'+secrets.token_urlsafe(24)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):
            pass

        def dispatch(self):
            if self.headers.get('Host')!=host or not self.path.startswith(prefix):
                return self.send_error(404)
            action = self.path[len(prefix):]
            routes = {'GET': ('','/status','/posts'),
                      'POST': ('/goals','/import','/export','/search','/cards','/detail','/qr')}
            if action not in routes[self.command]:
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
            body = (catalog.encode(result) if action else result).encode()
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
