"""Summarize local JSON snapshots for a Monday–Sunday reporting period."""
import argparse
from collections import Counter
from datetime import date, timedelta
import json
from pathlib import Path

def panel(snapshots):
    return set.intersection(*(
        {b['board'] for b in snap['boards'] if b['status'] == 'done'}
        for snap in snapshots
    )) if snapshots else set()

def summarize(snapshots, boards=None):
    rows = {}
    for snap in sorted(snapshots, key=lambda x: x['cycle']):
        for item in snap['positions']:
            if boards is None or set(item['boards']) & boards:
                rows[item['id']] = item
    items = list(rows.values())
    req = Counter(s for item in items for s in set(item['required_skills']))
    other = Counter(s for item in items for s in set(item['other_skill_mentions']))
    return {'distinct_ads': len(items),
            'role_families': dict(Counter(x['family'] for x in items).most_common()),
            'seniority': dict(Counter(x['seniority'] for x in items).most_common()),
            'required_skills': dict(req.most_common()),
            'skills_other_mentions': dict(other.most_common()),
            'english_friendly': sum(x['language'] not in ('dutch_required', 'unclear') for x in items),
            'pay_confirmed_above': sum(x['salary_screen'] == 'confirmed_above' for x in items)}

def weekly(by_date, week_start):
    if week_start.weekday() != 0:
        raise ValueError('--week-start must be a Monday')
    current_dates = [week_start + timedelta(days=i) for i in range(7)]
    prior_dates = [d - timedelta(days=7) for d in current_dates]
    current = [by_date[d] for d in current_dates if d in by_date]
    prior = [by_date[d] for d in prior_dates if d in by_date]
    same = panel(current + prior) if len(current) == len(prior) == 7 else set()
    planned = {b['board'] for s in current for b in s['boards']}
    s_counts = Counter(b['board'] for snap in current for b in snap['boards'] if b['status'] == 'done')
    return {'week_start': week_start.isoformat(), 'days_available': len(current),
            'days_expected': 7, 'source_success_days': {b: s_counts[b] for b in sorted(planned)},
            'observed': summarize(current),
            'comparison': {'common_daily_boards': sorted(same),
                           'current': summarize(current, same), 'prior': summarize(prior, same)}
            if same else None}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--week-start', required=True, type=date.fromisoformat)
    parser.add_argument('snapshots', nargs='+', type=Path)
    args = parser.parse_args()
    snapshots = {}
    for file in args.snapshots:
        row = json.loads(file.read_text(encoding='utf-8'))
        if row.get('version') != 1 or not row['cycle'].startswith('boards-'):
            raise ValueError(f'Unsupported market snapshot: {file.name}')
        day = date.fromisoformat(row['cycle'].removeprefix('boards-'))
        if day in snapshots:
            raise ValueError(f'Duplicate snapshot day: {day}')
        snapshots[day] = row
    print(json.dumps(weekly(snapshots, args.week_start), indent=2))

if __name__ == '__main__':
    main()
