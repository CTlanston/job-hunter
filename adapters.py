"""Fetch adapters. Each returns a list of normalized job dicts:
{uid, company, source, title, locations, url, posted, description, min_quals, pref_quals}
min_quals/pref_quals are filled only when the source provides them as separate fields;
otherwise description carries the full JD text and the rules layer splits it.
"""
import html as htmllib
import json, re, time, urllib.parse, urllib.request
from bs4 import BeautifulSoup

UA = ('Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/126.0 Safari/537.36')


def _http(url, body=None, headers=None, retries=3):
    h = {'User-Agent': UA, 'Accept': 'application/json'}
    if headers:
        h.update(headers)
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        h['Content-Type'] = 'application/json'
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, data=data, headers=h)
            with urllib.request.urlopen(req, timeout=20) as r:
                return r.read().decode('utf-8', 'ignore')
        except Exception:
            if attempt == retries - 1:
                raise
            time.sleep(2 * (attempt + 1))


def _text(html):
    return BeautifulSoup(html or '', 'html.parser').get_text('\n', strip=True)


# ---------------------------------------------------------------- google
def fetch_google(company, q):
    base = ('https://www.google.com/about/careers/applications/jobs/results/'
            f'?q={urllib.parse.quote(q)}&location=United%20States'
            '&target_level=EARLY&target_level=MID'
            '&degree=BACHELORS&degree=MASTERS&employment_type=FULL_TIME')
    jobs, page = {}, 1
    while page <= 30:
        html = _http(base + f'&page={page}', headers={'Accept': 'text/html'})
        soup = BeautifulSoup(html, 'html.parser')
        found = 0
        for li in soup.find_all('li'):
            a = li.find('a', href=re.compile(r'jobs/results/\d+-'))
            if not a:
                continue
            m = re.search(r'jobs/results/(\d+)-([a-z0-9-]+)', a['href'])
            if not m or m.group(1) in jobs:
                continue
            found += 1
            h = li.find(['h2', 'h3'])
            text = li.get_text('\n', strip=True)
            lines = [l.strip() for l in text.split('\n') if l.strip()]
            locs = [lines[i + 1] for i, l in enumerate(lines[:-1]) if l == 'place']
            minq = ''
            if 'Minimum qualifications' in text:
                minq = re.sub(r'\s+', ' ', text.split('Minimum qualifications', 1)[1])
                minq = re.split(r'Learn more', minq)[0].strip()
            jobs[m.group(1)] = {
                'uid': f'google:{m.group(1)}',
                'company': company, 'source': 'google',
                'title': h.get_text(' ', strip=True) if h else m.group(2),
                'locations': locs, 'posted': '',
                'url': ('https://www.google.com/about/careers/applications/'
                        f'jobs/results/{m.group(1)}-{m.group(2)}'),
                'description': '', 'min_quals': minq, 'pref_quals': '',
            }
        if not found:
            break
        page += 1
        time.sleep(0.4)
    return list(jobs.values())


# ---------------------------------------------------------------- amazon
def fetch_amazon(company, query):
    jobs, offset = [], 0
    while True:
        url = ('https://www.amazon.jobs/en/search.json'
               f'?base_query={urllib.parse.quote(query)}'
               '&normalized_country_code%5B%5D=USA&result_limit=100'
               f'&offset={offset}')
        d = json.loads(_http(url))
        batch = d.get('jobs', [])
        for j in batch:
            jobs.append({
                'uid': f"amazon:{j['id']}",
                'company': company, 'source': 'amazon',
                'title': j.get('title', ''),
                'locations': [j.get('normalized_location') or j.get('location', '')],
                'url': 'https://www.amazon.jobs' + j.get('job_path', ''),
                'posted': j.get('posted_date', ''),
                'description': _text(j.get('description', '')),
                'min_quals': _text(j.get('basic_qualifications', '')),
                'pref_quals': _text(j.get('preferred_qualifications', '')),
            })
        offset += len(batch)
        if not batch or offset >= d.get('hits', 0):
            break
        time.sleep(0.5)
    return jobs


# ---------------------------------------------------------------- workday
def fetch_workday(company, tenant, wd, site, query, detail_filter=None):
    """detail_filter(title) -> bool decides which jobs get a detail fetch."""
    base = f'https://{tenant}.{wd}.myworkdayjobs.com/wday/cxs/{tenant}/{site}'
    jobs, offset, total = [], 0, None
    while True:
        d = json.loads(_http(f'{base}/jobs', body={
            'appliedFacets': {}, 'limit': 20, 'offset': offset,
            'searchText': query}))
        if total is None:
            total = d.get('total', 0)   # only the first page reports total
        batch = d.get('jobPostings', [])
        for p in batch:
            path = p.get('externalPath', '')
            jobs.append({
                'uid': f'{tenant}:{path}',
                'company': company, 'source': 'workday',
                'title': p.get('title', ''),
                'locations': [p.get('locationsText', '')],
                'url': f'https://{tenant}.{wd}.myworkdayjobs.com/en-US/{site}{path}',
                'posted': p.get('postedOn', ''),
                'description': '', 'min_quals': '', 'pref_quals': '',
                '_detail_path': f'{base}{path}',
            })
        offset += len(batch)
        if not batch or offset >= total:
            break
        time.sleep(0.4)
    # detail fetch (JD text + real locations) only where the title is worth it
    for j in jobs:
        path = j.pop('_detail_path')
        if detail_filter and not detail_filter(j['title']):
            continue
        try:
            info = json.loads(_http(path)).get('jobPostingInfo', {})
            j['description'] = _text(info.get('jobDescription', ''))
            locs = [info.get('location', '')] + (info.get('additionalLocations') or [])
            j['locations'] = [l for l in locs if l]
            time.sleep(0.3)
        except Exception:
            pass
    return jobs


# ---------------------------------------------------------------- greenhouse
def fetch_greenhouse(company, board):
    d = json.loads(_http(
        f'https://boards-api.greenhouse.io/v1/boards/{board}/jobs?content=true'))
    jobs = []
    for j in d.get('jobs', []):
        jobs.append({
            'uid': f'greenhouse:{board}:{j["id"]}',
            'company': company, 'source': 'greenhouse',
            'title': j.get('title', ''),
            'locations': [ (j.get('location') or {}).get('name', '') ],
            'url': j.get('absolute_url', ''),
            'posted': (j.get('updated_at') or '')[:10],
            # greenhouse double-encodes the JD: entities first, tags inside
            'description': _text(htmllib.unescape(j.get('content', ''))),
            'min_quals': '', 'pref_quals': '',
        })
    return jobs


# ---------------------------------------------------------------- ashby
def fetch_ashby(company, org, detail_filter=None):
    d = json.loads(_http(
        f'https://api.ashbyhq.com/posting-api/job-board/{urllib.parse.quote(org)}'
        '?includeCompensation=true'))
    jobs = []
    for j in d.get('jobs', []):
        locs = [j.get('location', '')] + [
            s.get('location', '') for s in (j.get('secondaryLocations') or [])]
        jobs.append({
            'uid': f'ashby:{org}:{j["id"]}',
            'company': company, 'source': 'ashby',
            'title': j.get('title', ''),
            'locations': [l for l in locs if l],
            'url': j.get('jobUrl', ''),
            'posted': (j.get('publishedAt') or '')[:10],
            'description': _text(j.get('descriptionHtml', '')) or j.get('descriptionPlain', ''),
            'min_quals': '', 'pref_quals': '',
            '_id': j['id'],
        })
    # list payload usually includes descriptions; fetch per-posting only if missing
    for j in jobs:
        jid = j.pop('_id')
        if j['description'] or (detail_filter and not detail_filter(j['title'])):
            continue
        try:
            info = json.loads(_http(
                f'https://api.ashbyhq.com/posting-api/job-board/'
                f'{urllib.parse.quote(org)}/posting/{jid}')).get('job') or {}
            j['description'] = _text(info.get('descriptionHtml', ''))
            time.sleep(0.3)
        except Exception:
            pass
    return jobs


# ---------------------------------------------------------------- tiktok
def fetch_tiktok(company, query):
    url = 'https://api.lifeattiktok.com/api/v1/public/supplier/search/job/posts'
    jobs, offset = [], 0
    while True:
        d = json.loads(_http(url, body={
            'keyword': query, 'limit': 100, 'offset': offset,
            'job_category_id_list': [], 'tag_id_list': [],
            'location_code_list': [], 'subject_id_list': [],
            'recruitment_id_list': [], 'portal_type': 4,
            'job_function_id_list': [], 'storefront_id_list': []},
            headers={'website-path': 'tiktok'}))
        data = d.get('data') or {}
        batch = data.get('job_post_list', [])
        for j in batch:
            city = ((j.get('city_info') or {}).get('en_name') or '')
            jobs.append({
                'uid': f"tiktok:{j['id']}",
                'company': company, 'source': 'tiktok',
                'title': j.get('title', ''),
                'locations': [city],
                'url': f"https://careers.tiktok.com/position/{j['id']}/detail",
                'posted': '',
                'description': (j.get('description', '') + '\n'),
                'min_quals': j.get('requirement', ''),
                'pref_quals': '',
            })
        offset += len(batch)
        if not batch or offset >= data.get('count', 0):
            break
        time.sleep(0.5)
    return jobs


ADAPTERS = {
    'google': fetch_google,
    'amazon': fetch_amazon,
    'workday': fetch_workday,
    'greenhouse': fetch_greenhouse,
    'ashby': fetch_ashby,
    'tiktok': fetch_tiktok,
}
