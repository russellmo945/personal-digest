"""Offline benchmark for the live server. Run after installing the project."""
import argparse
from contextlib import closing
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter

from personal_digest import catalog, dashboard, library


def populate(db, n):
    with db:
        for i in range(n):
            source, key = (
                ('rednote', f'{i:024x}'), ('instagram', f'Ig{i:09d}'),
                ('tiktok', f'7{i:018d}'), ('youtube', f'YT{i:09d}')
            )[i % 4]
            topic = ('Basketball workout', 'Cooking recipe', 'Travel tips',
                     'Mixing vocals', 'Budgeting', 'Machine learning')[i // 4 % 6]
            ident = source + ':' + key
            library.put(db, dict(id=ident, source=source, kind='video', creator='@sample',
                                  caption=f'{topic} {i}', transcript=(topic + ' practice. ') * 60,
                                  ocr='Sample screen text'))
            if source == 'instagram':
                db.execute("INSERT INTO instagram_links VALUES(?, 'reel')", (ident,))
    library.save_goals(db, 'Fitness, Cooking, Finance, Music, AI')


def benchmark(n):
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        path = folder / 'library.sqlite'
        with closing(library.connect(path)) as db:
            populate(db, n)
            before = path.stat().st_size
            start = perf_counter()
            catalog.install(db)
            built = catalog.refresh(db)
            print(f'Indexed {built} records in {perf_counter()-start:.3f} s')
            print(f'Database size {before/1e6:.2f} MB before, {path.stat().st_size/1e6:.2f} MB after')
        renders, searches = [], []
        for _ in range(5):
            start = perf_counter()
            app = dashboard.Dashboard(folder, folder)
            assert not app.state['busy']
            page = app.handle('')
            renders.append(perf_counter() - start)
            start = perf_counter()
            hits = app.handle('/search', {'query': 'basketball'})
            searches.append(perf_counter() - start)
        print(f'Median server startup and HTML build {median(renders):.3f} s')
        print(f'Page size {len(page.encode())/1e6:.2f} MB')
        print(f"Median local search {1000*median(searches):.1f} ms for {len(hits['ids'])} results")


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--posts', type=int, default=1000)
    args = parser.parse_args()
    if args.posts < 1:
        parser.error('Choose a positive number of records')
    benchmark(args.posts)
