import argparse
import asyncio
import logging
import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
from .config import Settings
from .store import Store
from .http import Web
from .pipeline import Pipeline
from .shortlist import shortlist

async def run(args):
    settings = Settings()
    store = Store.connect(settings)
    store.indexes()
    web = Web(settings)
    pipeline = Pipeline(store, web, settings)
    try:
        if args.command in ('seed-boards', 'daily'):
            if not args.boards:
                raise ValueError('--boards is required for seed-boards and daily')
            entries = json.loads(Path(args.boards).read_text(encoding='utf-8'))
            if not isinstance(entries, list) or not entries or not all(
                isinstance(entry, dict) and isinstance(entry.get('name'), str) and isinstance(entry.get('url'), str)
                for entry in entries
            ):
                raise ValueError('Boards must be a non-empty JSON list of name/url objects')
            cycle = args.cycle or 'boards-' + datetime.now(ZoneInfo('Europe/Amsterdam')).date().isoformat()
            pipeline.seed_boards(entries, cycle)
            if args.command == 'daily':
                await pipeline.run(cycle=cycle)
        if args.command in ('shortlist', 'daily'):
            result = shortlist(store, floor=args.salary_floor, limit=args.limit)
            if args.command == 'daily':
                tasks = store.db.tasks.find({'payload.cycle': cycle})
                result['collection'] = {'cycle': cycle, 'requested_boards': len(entries),
                                        'tasks': [{'board': task['payload']['url'], 'status': task['status'],
                                                   **({'error': task['last_error']} if task.get('last_error') else {})}
                                                  for task in tasks]}
            print(json.dumps(result, indent=2, ensure_ascii=False))
        if args.command in ('initial', 'seed'):
            pipeline.seed(args.cycle or 'initial', args.page_size)
        if args.command in ('initial', 'worker'):
            if args.watch:
                await asyncio.gather(*(pipeline.worker(drain=False) for _ in range(settings.concurrency)))
            else:
                await pipeline.run()
        if args.command == 'status':
            print({state: store.db.tasks.count_documents({'status': state}) for state in ['pending', 'running', 'done', 'failed']})
    finally:
        await web.client.aclose()
        store.db.client.close()


def main():
    parser = argparse.ArgumentParser(description='Resumable Dutch vacancy discovery')
    parser.add_argument('command', choices=['initial', 'seed', 'worker', 'status', 'seed-boards', 'shortlist', 'daily'])
    parser.add_argument('--cycle')
    parser.add_argument('--boards', type=Path)
    parser.add_argument('--salary-floor', type=int, default=6000)
    parser.add_argument('--limit', type=int, default=10)
    parser.add_argument('--page-size', type=int, default=100)
    parser.add_argument('--watch', action='store_true')
    logging.basicConfig(level=logging.INFO)
    args = parser.parse_args()
    if args.command in ('seed-boards', 'daily') and not args.boards:
        parser.error('--boards is required')
    if not 1 <= args.limit <= 200 or not 1 <= args.salary_floor <= 100_000:
        parser.error('--limit must be 1..200 and --salary-floor must be 1..100000')
    asyncio.run(run(args))

if __name__ == '__main__':
    main()
