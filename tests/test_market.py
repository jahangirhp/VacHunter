from datetime import date, timedelta
import mongomock
from jobintel.market import snapshot, skill_evidence, posting_text
from jobintel.store import Store
from scripts.weekly_market import weekly

def test_html_requirements_do_not_include_preferred_or_benefits():
    text = posting_text('<h2>Requirements</h2><li>Python</li><li>AWS is a plus</li>'
                        '<h2>Our process</h2><p>Kubernetes</p>')
    assert skill_evidence(text) == (['Python'], ['AWS', 'Kubernetes'])

def test_market_includes_dutch_and_pay_below_personal_filter_without_text():
    store = Store(mongomock.MongoClient().db)
    store.db.sources.insert_many([{'_id': 'a', 'url': 'board-a'}, {'_id': 'b', 'url': 'board-b'}])
    base = {'title': 'Embedded Software Engineer', 'province': ['Limburg'], 'active': True,
            'description': 'Nederlands vereist; gross salary €5,000 per month.', 'source_ids': ['a']}
    store.db.vacancies.insert_many([
        {**base, 'canonical_url': 'https://example.com/nl'},
        {**base, 'province': [], 'location': 'France', 'canonical_url': 'https://example.com/fr'},
        {**base, 'source_ids': ['b'], 'canonical_url': 'https://example.com/unavailable'},
    ])
    report = {'collection': {'cycle': 'boards-2026-12-15', 'tasks': [
        {'board': 'board-a', 'status': 'done'}, {'board': 'board-b', 'status': 'failed'}]}}
    positions = snapshot(store, report)['positions']
    assert len(positions) == 1
    assert positions[0]['language'] == 'dutch_required'
    assert positions[0]['salary_screen'] == 'at_or_below'
    assert 'description' not in positions[0] and 'url' not in positions[0]

def test_weekly_dedupes_daily_repeats_and_compares_only_common_boards():
    monday = date(2026, 12, 21)
    one = {'id': 'one', 'boards': ['a'], 'family': 'Backend', 'seniority': 'senior',
           'language': 'dutch_optional', 'salary_screen': 'unknown',
           'required_skills': ['Python'], 'other_skill_mentions': []}
    two = {**one, 'id': 'two', 'boards': ['b']}
    snaps = {}
    for i in range(-7, 7):
        day = monday + timedelta(days=i)
        snaps[day] = {'cycle': 'boards-' + day.isoformat(),
                      'boards': [{'board': 'a', 'status': 'done'},
                                 {'board': 'b', 'status': 'done' if i >= 0 else 'failed'}],
                      'positions': [one, two] if i >= 0 else [one]}
    result = weekly(snaps, monday)
    assert result['observed']['required_skills'] == {'Python': 2}
    assert result['comparison']['common_daily_boards'] == ['a']
    assert result['comparison']['prior']['distinct_ads'] == result['comparison']['current']['distinct_ads'] == 1
    del snaps[monday]
    assert weekly(snaps, monday)['comparison'] is None


def test_ai_harness_skill_is_specific_and_separates_requirements_from_mentions():
    req, other = skill_evidence(posting_text(
        '<h2>Requirements</h2><li>Design LLM evaluation harnesses.</li>'
        '<li>Automotive wiring harness engineering.</li>'
        '<h2>Preferred qualifications</h2><li>React</li>'))
    assert 'AI harness engineering' in req
    assert 'AI harness engineering' not in other
    req, other = skill_evidence('Requirements\nPython\nResponsibilities\nBuild sandboxed coding agents.')
    assert 'AI harness engineering' in other and 'AI harness engineering' not in req
    req, other = skill_evidence('Requirements\nDesign wiring harnesses and test fixtures.\nExperience with LLMs.')
    assert 'AI harness engineering' not in req + other


def test_ai_harness_title_is_in_market_without_inventing_requirement():
    store = Store(mongomock.MongoClient().db)
    store.db.sources.insert_one({'_id': 'a', 'url': 'board-a'})
    store.db.vacancies.insert_one({
        'title': 'Agent Harness Engineer', 'province': ['Limburg'], 'active': True,
        'description': 'Build engineering tools and infrastructure.', 'source_ids': ['a'],
        'canonical_url': 'https://example.com/nl',
    })
    report = {'collection': {'cycle': 'boards-2026-12-28', 'tasks': [
        {'board': 'board-a', 'status': 'done'}]}}
    result = snapshot(store, report)
    assert result['skill_taxonomy_version'] == 2 and result['version'] == 1
    row, = result['positions']
    assert row['family'] == 'AI / ML'
    assert 'AI harness engineering' in row['other_skill_mentions']
    assert 'AI harness engineering' not in row['required_skills']
