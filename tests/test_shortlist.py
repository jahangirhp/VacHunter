from datetime import timedelta
import httpx
import mongomock
import pytest
from jobintel.cli import run
from jobintel.config import Settings
from jobintel.http import Web
from jobintel.pipeline import Pipeline
from jobintel.shortlist import language_requirement, salary, shortlist
from jobintel.store import Store, now


@pytest.mark.parametrize('text,status,low,high', [
    ('Gross salary €6.000–€7.000 per month.', 'possibly_above', 6000, 7000),
    ('Gross salary €6,001 per month.', 'confirmed_above', 6001, 6001),
    ('Gross salary €6,000 per month.', 'at_or_below', 6000, 6000),
    ('Salary starting from €80,000 annually, including an 8% holiday allowance.', 'confirmed_above', 6172.84, None),
    ('Salary €90k to €120k per year, including 8% holiday allowance.', 'confirmed_above', 6944.44, 9259.26),
    ('Salary €90k–€140k annually, including holiday allowance and an incentive.', 'unknown', None, None),
    ('Salary up to €95,000 annually.', 'possibly_above', None, 7916.67),
    ('Annual training budget €7,000. Salary not listed.', 'unknown', None, None),
    ('Salary €90,000 annually including holiday pay.', 'unknown', None, None),
    ('Gross monthly salary €7,185–€9,290 including 8% holiday allowance and an 11% benefits budget.', 'unknown', None, None),
])
def test_salary(text, status, low, high):
    assert salary(text) == {'status': status, 'min_monthly': low, 'max_monthly': high}


@pytest.mark.parametrize('text,expected', [
    ('Fluent English. Dutch is a plus.', 'dutch_optional'),
    ('Fluent English and willingness to learn Dutch.', 'dutch_optional'),
    ('Dutch is not required.', 'dutch_optional'),
    ('Fluent English and Dutch.', 'dutch_required'),
    ('English is our working language. Dutch is mandatory for this role.', 'dutch_required'),
    ('We operate across the Dutch market.', 'unclear'),
    ('Strong communication skills in English.', 'english_required_no_dutch_listed'),
])
def test_language_requirements(text, expected):
    assert language_requirement(text, 'en') == expected


def test_shortlist_cutoff_language_stale_and_duplicates():
    store = Store(mongomock.MongoClient(tz_aware=True).db)
    body = ('We build distributed services in Python, FastAPI, and PostgreSQL. '
            'You will work closely with our engineering team to design, test, and launch new APIs. ')
    def insert(n, suffix, **attrs):
        values = {'_id': str(n), 'title': 'Senior Backend Engineer', 'location': 'Rotterdam',
                  'description': body + suffix, 'active': True,
                  'canonical_url': f'https://example.com/{n}', 'last_seen_at': now(), 'duplicate_group': str(n)}
        store.db.vacancies.insert_one({**values, **attrs})
    insert(1, 'Fluent English. Gross salary €7,000 per month.')
    insert(2, 'Fluent English. Gross salary €7,000 per month.', duplicate_group='1')
    insert(3, 'Fluent Dutch required. Gross salary €8,000 per month.')
    insert(4, 'Fluent English. Gross salary €6,000 per month.')
    insert(5, 'Fluent English.', location='Amsterdam')
    insert(6, 'Fluent English. Gross salary €8,000 per month.', last_seen_at=now()-timedelta(days=10))
    insert(7, 'Fluent English. Gross salary €8,000 per month.', location='London')
    rows = shortlist(store)
    assert [r['apply_url'] for r in rows['verified_above_floor']] == ['https://example.com/1']
    assert [r['apply_url'] for r in rows['pay_to_confirm']] == ['https://example.com/5']


@pytest.mark.asyncio
async def test_daily_cli_runs_public_board_then_prints_shortlist(tmp_path, monkeypatch, capsys):
    import argparse
    import json
    from jobintel import cli

    store = Store(mongomock.MongoClient(tz_aware=True).db)
    unrelated = store.enqueue('discover', {'cycle':'unrelated'}, cycle='unrelated')
    entries = tmp_path / 'boards.json'
    entries.write_text(json.dumps([{'name':'Example','url':'https://jobs.eu.lever.co/example'},
                                   {'name':'Second Board','url':'https://jobs.lever.co/second'}]))
    paths = []
    def reply(request):
        paths.append(str(request.url))
        if request.url.path == '/robots.txt':
            return httpx.Response(200, text='User-agent: *\nAllow: /')
        if request.url.path == '/v0/postings/second':
            return httpx.Response(200, json=[])
        assert request.url.host == 'api.eu.lever.co'
        return httpx.Response(200, json=[{
            'id': '10', 'text': 'Senior Backend Engineer',
            'hostedUrl': 'https://jobs.eu.lever.co/example/10',
            'categories': {'location': 'Eindhoven'},
            'descriptionPlain': ('Build reliable Python and FastAPI services with PostgreSQL for our customers. '
                                 'Fluent English required. Gross salary €7,000 per month.'),
        }])
    settings = Settings(concurrency=1, request_interval=0)
    monkeypatch.setattr(cli, 'Settings', lambda: settings)
    monkeypatch.setattr(Store, 'connect', lambda _: store)
    monkeypatch.setattr(cli, 'Web', lambda s: Web(s, transport=httpx.MockTransport(reply)))
    args = argparse.Namespace(command='daily', boards=entries, cycle='test', salary_floor=6000, limit=10)
    await run(args)
    report = json.loads(capsys.readouterr().out)
    assert report['verified_above_floor'][0]['company'] == 'Example'
    assert all(t['status'] == 'done' for t in report['collection']['tasks'])
    assert store.db.tasks.find_one({'_id': unrelated})['status'] == 'pending'
    assert sum('/v0/postings/example' in p for p in paths) == 1


def test_ai_harness_priority_preserves_eligibility_and_pay_filters():
    store = Store(mongomock.MongoClient(tz_aware=True).db)
    body = ('Build maintainable services in Python and PostgreSQL for our engineering team. '
            'The core responsibilities include implementation and supporting internal users. ')
    def insert(n, title, detail='', **attrs):
        values = {'_id': str(n), 'title': title, 'location': 'Eindhoven',
                  'description': body + detail, 'active': True,
                  'canonical_url': f'https://example.com/{n}', 'last_seen_at': now()}
        store.db.vacancies.insert_one({**values, **attrs})
    pay = 'Fluent English required. Gross salary €7,000 per month.'
    insert(1, 'Senior Software Engineer', pay)
    insert(2, 'Senior Agent Harness Engineer', pay + ' Build a sandbox for coding agents.')
    insert(3, 'Senior Software Engineer', pay + ' Design automotive wiring harnesses.')
    insert(4, 'Senior AI Harness Engineer', 'Fluent Dutch required. Gross salary €9,000 per month.')
    insert(5, 'Senior AI Harness Engineer', 'Fluent English required. Gross salary €6,000 per month.')
    insert(6, 'Senior AI Harness Engineer', pay, location='Berlin')
    rows = shortlist(store)['verified_above_floor']
    assert [r['apply_url'] for r in rows] == ['https://example.com/2', 'https://example.com/1', 'https://example.com/3']
    assert 'AI harness engineering' in rows[0]['stack_matches']
    assert all('AI harness engineering' not in r['stack_matches'] for r in rows[1:])
