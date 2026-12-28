"""Conservative, explainable ranking for the VacHunter shortlist."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import re
from urllib.parse import urlsplit
from bs4 import BeautifulSoup
from .config import PROVINCES
from .extract import classify
from .harness import SKILL as HARNESS_SKILL, has_ai_harness, is_harness_title

MONEY = r'(?:\d{1,3}(?:[., ]\d{3})+|\d+(?:[.,]\d+)?\s*[kK]|\d{4,6})(?![\d.,])'
RANGE = re.compile(rf'(?:€|EUR\s*)\s*(?P<low>{MONEY})(?:\s*(?:-|–|—|to|tot)\s*(?:€|EUR\s*)?\s*(?P<high>{MONEY}))?', re.I)
PERIOD = re.compile(r'\b(month(?:ly)?|maand|p\.?\s*m\.?|annually|annual|year(?:ly)?|annum|jaar)\b', re.I)
PAY = re.compile(r'\b(salar(?:y|is)|base pay|base compensation|base salary|bruto|gross|compensation|pay range)\b', re.I)
NON_BASE = re.compile(r'\b(total compensation|OTE|on.target earnings|includ\w*.{0,75}(?:bonus|incentive|equity|pension|benefit[s]? budget|job allowance|flex(?:ible)? budget|individueel keuzebudget)|incl\.?\s+.{0,75}(?:bonus|incentive|equity|pension|benefit[s]? budget|job allowance|flex(?:ible)? budget|individueel keuzebudget))\b', re.I)
INCL_HOLIDAY = re.compile(r'(?:incl\.?|including|includes|inclusive of)\s+(?:(?:an?|the)\s+)?(?:(\d+(?:[.,]\d+)?)\s*%\s+)?(?:holiday (?:pay|allowance)|vakantiegeld)', re.I)
DUTCH_REQUIRED = re.compile(r'(?:\b(?:fluent|proficien\w*|fluency|good command|excellent command|native|professional|business.level|good|strong|c1|c2|b2)\b[^.!?;]{0,50}\bdutch\b|\bdutch\b[^.!?;]{0,40}\b(?:required|mandatory|essential|fluency|native|proficiency|c1|c2|b2)\b|\b(?:speak|speaking|command of)\s+(?:both\s+)?(?:english and\s+)?dutch\b|\b(?:vloeiend|uitstekend|goede beheersing van)\s+(?:het\s+)?nederlands\b|\bnederlands\s+(?:is\s+)?(?:vereist|verplicht)\b)', re.I)
OPTIONAL = re.compile(r'\b(?:dutch|nederlands)\b[^.!?;]{0,45}\b(?:not (?:required|necessary|mandatory)|optional|nice.to.have|a plus|an advantage|preferred|pré)\b|\b(?:no dutch (?:required|necessary)|willingness to learn dutch|willing to learn dutch)\b', re.I)
ENGLISH = re.compile(r'\b(?:fluent|fluency|proficien\w*|good command|excellent command|strong communication skills)\b[^.!?;]{0,45}\benglish\b|\benglish\b[^.!?;]{0,30}\b(?:required|working language|spoken and written|written and spoken)\b', re.I)
STACK = {
    'Python/FastAPI': r'\b(?:python|fastapi)\b',
    'Node.js/TypeScript': r'\b(?:node(?:\.js|js)|typescript)\b',
    'C#/.NET': r'(?<!\w)(?:c#|asp\.net|\.net\b)',
    'React/Next.js': r'\b(?:react|next\.js)\b',
    'AWS': r'\baws\b',
    'APIs/integrations': r'\b(?:rest(?:ful)?|integrations?|microservices)\b',
    'PostgreSQL': r'\b(?:postgresql|postgres)\b',
    'Applied AI': r'\b(?:llm[s]?|rag|generative ai|genai|agentic ai)\b',
    'Industrial IoT': r'\b(?:iot|mqtt|embedded|sensor integration)\b',
}
ROLE = re.compile(r'\b(?:back[- ]?end|full[- ]?stack|software|platform|integrations?|ai|cloud|devops|embedded)\b', re.I)


def as_number(raw):
    raw = raw.strip().replace(' ', '').lower()
    if raw.endswith('k'):
        return Decimal(raw[:-1].replace(',', '.')) * 1000
    return Decimal(re.sub(r'[.,]', '', raw))


def salary(text, floor=6000):
    results = set()
    for loc in RANGE.finditer(text):
        # Salary and unit must be local to the same statement.
        before = text[max(0, loc.start()-75):loc.start()]
        after = text[loc.end():loc.end()+90]
        clause = re.split(r'[\n;]|[.!?]\s', before)[-1] + loc.group() + re.split(r'[\n;]|[.!?]\s', after)[0]
        if not PAY.search(clause) or NON_BASE.search(clause):
            continue
        period = PERIOD.search(clause)
        if not period or re.search(r'\b(?:hourly|per hour|per day|per uur|per dag|net|take.home)\b', clause, re.I):
            continue
        holiday = INCL_HOLIDAY.search(clause)
        if holiday and not holiday.group(1):
            continue
        multiplier = Decimal(1 if re.match(r'month|maand|p', period.group(), re.I) else 12)
        if holiday:
            multiplier *= 1 + Decimal(holiday.group(1).replace(',', '.')) / 100
        low = as_number(loc.group('low')) / multiplier
        high = as_number(loc.group('high') or loc.group('low')) / multiplier
        if not (500 <= low <= high <= 100_000):
            continue
        if not loc.group('high') and re.search(r'(?:up to|tot|max(?:imum)?|starting (?:at|from)|from|vanaf)\s*$', before, re.I):
            if re.search(r'(?:up to|tot|max(?:imum)?)\s*$', before, re.I):
                low = None
            else:
                high = None
        results.add((low, high))
    if len(results) != 1:
        return {'status': 'unknown', 'min_monthly': None, 'max_monthly': None}
    low, high = results.pop()
    status = ('confirmed_above' if low is not None and low > floor else
              'at_or_below' if high is not None and high <= floor else
              'possibly_above' if high is not None and high > floor else 'unknown')
    return {'status': status, 'min_monthly': round(float(low), 2) if low is not None else None,
            'max_monthly': round(float(high), 2) if high is not None else None}


def language_requirement(text, detected):
    lines = re.split(r'[\n;]|[.!?]\s', text)
    if any(DUTCH_REQUIRED.search(OPTIONAL.sub('', line)) for line in lines):
        return 'dutch_required'
    if any(OPTIONAL.search(line) for line in lines):
        return 'dutch_optional' if detected == 'en' or ENGLISH.search(text) else 'unclear'
    if ENGLISH.search(text):
        return 'english_required_no_dutch_listed'
    if detected == 'en' and not re.search(r'\bdutch\b|\bnederlands\b', text, re.I):
        return 'english_listing_dutch_unstated'
    return 'unclear'


def shortlist(store, floor=6000, limit=10, max_unknown=2, fresh_days=7):
    cutoff = datetime.now(timezone.utc) - timedelta(days=fresh_days)
    ranked = []
    companies = {}
    seen = set()
    query = {'active': True, 'last_seen_at': {'$gte': cutoff}}
    for job in store.db.vacancies.find(query):
        url = urlsplit(job['canonical_url'])
        if url.scheme != 'https' or not url.hostname or url.username or url.password:
            continue
        if not ROLE.search(job['title']) and not is_harness_title(job['title']):
            continue
        current = classify(job)
        if current['seniority'] in ('intern', 'junior') or not current['relevant']:
            continue
        provinces = current['province']
        location = str(job.get('location') or '')
        if not provinces and not re.search(r'\b(?:netherlands|nederland|the netherlands)\b|(?:^|[, /])NL(?:$|[, /])', location, re.I):
            continue
        if current.get('valid_through'):
            try:
                dt = datetime.fromisoformat(current['valid_through'].replace('Z', '+00:00'))
                if dt.replace(tzinfo=dt.tzinfo or timezone.utc) < datetime.now(timezone.utc):
                    continue
            except (TypeError, ValueError):
                pass
        soup = BeautifulSoup(job.get('description') or '', 'html.parser')
        for tag in soup.find_all(['p', 'li', 'br', 'div', 'section']):
            tag.insert_before('\n')
        text = soup.get_text(' ', strip=False)
        lang = language_requirement(text, current['language'])
        if lang in ('dutch_required', 'unclear'):
            continue
        pay = salary(text, floor)
        if pay['status'] == 'at_or_below':
            continue
        skills = [name for name, pattern in STACK.items() if re.search(pattern, job['title'] + ' ' + text, re.I)]
        harness_match = has_ai_harness(job['title']) or has_ai_harness(text)
        if harness_match:
            skills.append(HARNESS_SKILL)
        if len(skills) < 2:
            continue
        geo = max((6 - PROVINCES.index(p) for p in provinces if p in PROVINCES), default=0)
        score = 4 * len(skills) + geo + (8 if current['seniority'] in ('senior','staff','lead') else 0)
        if harness_match:
            score += 8  # Additional priority within existing eligibility/pay buckets.
        score += {'confirmed_above': 15, 'possibly_above': 5, 'unknown': 0}[pay['status']]
        if lang != 'english_listing_dutch_unstated':
            score += 4
        company_id = job.get('company_id')
        if company_id not in companies:
            row = store.db.companies.find_one({'_id': company_id}) or {}
            companies[company_id] = row.get('name') or '(company not recorded)'
        ranked.append((score, job.get('duplicate_group') or job['canonical_url'], {
            'title': job['title'], 'company': companies[company_id], 'location': location,
            'provinces': provinces, 'apply_url': job['canonical_url'],
            'language_evidence': lang, 'pay': pay, 'stack_matches': skills, 'score': score,
        }))
    output = {'verified_above_floor': [], 'pay_to_confirm': []}
    for _, key, row in sorted(ranked, key=lambda x: (-x[0], x[2]['apply_url'])):
        if key in seen or row['apply_url'] in seen:
            continue
        confirmed = row['pay']['status'] == 'confirmed_above'
        bucket = 'verified_above_floor' if confirmed else 'pay_to_confirm'
        if len(output[bucket]) < (limit if confirmed else max_unknown):
            output[bucket].append(row)
            seen.update((key, row['apply_url']))
    return output
