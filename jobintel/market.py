"""Public-board market observations, independent of the personal shortlist."""
import argparse
import json
import re
from pathlib import Path
from bs4 import BeautifulSoup
from .config import Settings
from .harness import SKILL as HARNESS_SKILL, has_ai_harness, is_harness_title
from .shortlist import language_requirement, salary
from .store import Store, key

FAMILIES = [
    ('Industrial / embedded / controls', r'\b(embedded|firmware|mechatronic\w*|robotics|machine control|control systems|plc|industrial software|industrial automation)\b'),
    ('Security / DevSecOps', r'\b(devsecops|cybersecurity|cyber security|security engineer)\b'),
    ('AI / ML', r'\b(ai|machine learning|ml engineer|llm|computer vision|mlops)\b'),
    ('Data engineering / analytics', r'\b(data engineer\w*|data architect|data analy\w*|data scien\w*|analytics engineer\w*)\b'),
    ('Platform / cloud / SRE', r'\b(platform engineer\w*|devops|cloud engineer\w*|sre|site reliability|infrastructure engineer\w*)\b'),
    ('Test / quality / integration', r'\b(qa engineer\w*|test engineer\w*|test automation|software quality|systems? integration)\b'),
    ('Full stack', r'\bfull[- ]?stack\b'),
    ('Frontend', r'\bfront[- ]?end\b'),
    ('Backend / integrations', r'\b(back[- ]?end|integrations? engineer\w*|api engineer\w*)\b'),
]
SKILLS = {
    'Python': r'\bpython\b', 'C#/.NET': r'(?<!\w)c#|\.net\b',
    'C++': r'(?<!\w)c\+\+', 'C': r'\b(?:embedded c|c programming)\b',
    'TypeScript': r'\btypescript\b', 'Node.js': r'\bnode(?:\.js|js)\b',
    'Java': r'\bjava\b', 'React': r'\breact(?:\.js)?\b',
    'Next.js': r'\bnext\.js\b', 'SQL': r'\b(?:sql|postgres(?:ql)?|sql server|mysql)\b',
    'AWS': r'\baws\b', 'Azure': r'\bazure\b', 'GCP': r'\b(?:gcp|google cloud)\b',
    'Kubernetes': r'\b(?:kubernetes|k8s)\b', 'Docker': r'\bdocker\b',
    'Terraform': r'\bterraform\b', 'CI/CD': r'\b(?:ci/cd|continuous integration)\b',
    'Test automation': r'\b(?:test automation|automated testing|pytest|playwright)\b',
    'Observability': r'\b(?:observability|opentelemetry|grafana)\b',
    'REST / APIs': r'\b(?:restful|rest api|web api|apis)\b',
    'PLC / industrial protocols': r'\b(?:plc|siemens tia|opc\s*ua|modbus|ethercat|profinet)\b',
    'Embedded Linux / real-time': r'\b(?:embedded linux|rtos|real-time linux|freertos)\b',
    'LLMs / RAG': r'\b(?:llms?|rag|retrieval.augmented generation|generative ai)\b',
    'Machine learning': r'\b(?:machine learning|pytorch|tensorflow|scikit.learn)\b',
}
REQUIRE = re.compile(r'^(?:requirements|minimum qualifications|required qualifications|required skills|must haves?|functie[- ]?eisen|wat (?:jij|je) meebrengt)\s*:?$', re.I)
OTHER = re.compile(r'^(?:preferred qualifications|nice to haves?|benefits|responsibilities|what we offer|about us|preferred skills|pre|pré)\s*:?$', re.I)
OPTIONAL = re.compile(r'\b(?:preferred|nice to have|a plus|bonus|advantage|not required|optional|pré|bij voorkeur)\b', re.I)
NL = re.compile(r'\b(?:netherlands|nederland|the netherlands)\b|(?:^|[, /"])NL(?:$|[, /"])', re.I)

def skill_evidence(text):
    lines = text.splitlines()
    required, mentioned = set(), set()
    in_requirements = False
    for raw in lines:
        line = raw.strip()
        if REQUIRE.fullmatch(line):
            in_requirements = True
        elif OTHER.fullmatch(line) or raw.startswith('# '):
            in_requirements = False
        found = {name for name, rx in SKILLS.items() if re.search(rx, line, re.I)}
        if has_ai_harness(line):
            found.add(HARNESS_SKILL)
        mentioned.update(found)
        if in_requirements and not OPTIONAL.search(line):
            required.update(found)
    return sorted(required), sorted(mentioned - required)

def posting_text(html):
    soup = BeautifulSoup(html or '', 'html.parser')
    for tag in soup.find_all(['p', 'li', 'br', 'div', 'section', 'h1', 'h2', 'h3', 'h4', 'strong', 'b']):
        tag.insert_before('\n')
        if tag.name in ('h1', 'h2', 'h3', 'h4'):
            tag.insert_before('# ')
        tag.insert_after('\n')
    text = soup.get_text(' ', strip=False)
    return re.sub(r'(?m)^\s*#\s*(.*)$', lambda m: m[1].strip() if REQUIRE.fullmatch(m[1].strip()) else '# '+m[1].strip(), text)

def snapshot(store, shortlist_report):
    collection = shortlist_report['collection']
    sources = {s['_id']: s['url'] for s in store.db.sources.find({}, {'url': 1})}
    okay = {t['board'] for t in collection['tasks'] if t['status'] == 'done'}
    result = []
    for job in store.db.vacancies.find({'active': True}):
        provinces = job.get('province', [])
        if not provinces and not NL.search(str(job.get('location') or '')):
            continue
        family = next((name for name, rx in FAMILIES if re.search(rx, job['title'], re.I)), None)
        if is_harness_title(job['title']) and has_ai_harness(job['title']):
            family = 'AI / ML'
        if not family and not job.get('relevant') and not is_harness_title(job['title']):
            continue
        boards = sorted({sources.get(x) for x in job.get('source_ids', [])} & okay)
        if not boards:
            continue
        text = posting_text(job.get('description'))
        req, other = skill_evidence(text)
        if has_ai_harness(job['title']) and HARNESS_SKILL not in req:
            other = sorted(set(other) | {HARNESS_SKILL})
        result.append({
            'id': key(job['canonical_url']), 'boards': boards,
            'family': family or 'Other software / ICT', 'provinces': provinces,
            'seniority': job.get('seniority', 'unspecified'),
            'language': language_requirement(text, job.get('language')),
            'salary_screen': salary(text)['status'],
            'required_skills': req, 'other_skill_mentions': other,
        })
    return {'version': 1, 'skill_taxonomy_version': 2, 'cycle': collection['cycle'], 'boards': collection['tasks'],
            'positions': sorted(result, key=lambda row: (row['id'], row['boards']))}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('shortlist', type=Path)
    args = parser.parse_args()
    db = Store.connect(Settings())
    try:
        print(json.dumps(snapshot(db, json.loads(args.shortlist.read_text(encoding='utf-8'))), ensure_ascii=False))
    finally:
        db.db.client.close()

if __name__ == '__main__':
    main()
