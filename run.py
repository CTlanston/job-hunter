#!/usr/bin/env python3
"""Multi-company job hunt pipeline: fetch -> normalize -> rules -> store -> export.

Usage: python3 run.py [--skip-fetch]
Outputs: output/jobs_all_<date>.csv, output/review_candidates.txt, data in jobs.sqlite
"""
import concurrent.futures, csv, datetime, json, os, re, sqlite3, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from adapters import ADAPTERS
import rules

HERE = os.path.dirname(os.path.abspath(__file__))
TODAY = datetime.date.today().isoformat()
DC_PURE_COMPANIES = {  # every role at these companies is data-center adjacent
    'CoreWeave', 'Nebius', 'Crusoe', 'Lambda', 'Voltage Park',
    'Aligned Data Centers', 'CyrusOne', 'EdgeConneX'}
ROLE_DETAIL = rules.ROLE_OK.search  # detail-fetch gate for workday/ashby


def fetch_all(sources):
    def one(src):
        fn = ADAPTERS[src['adapter']]
        kwargs = dict(src['params'])
        if src['adapter'] in ('workday', 'ashby'):
            kwargs['detail_filter'] = lambda t: bool(ROLE_DETAIL(t))
        try:
            jobs = fn(src['company'], **kwargs)
            print(f"  {src['company']:22s} {len(jobs):5d} jobs", flush=True)
            return jobs
        except Exception as e:
            print(f"  {src['company']:22s} FAILED: {e}", flush=True)
            return []
    with concurrent.futures.ThreadPoolExecutor(6) as ex:
        return [j for batch in ex.map(one, sources) for j in batch]


def main():
    raw_path = os.path.join(HERE, 'output', 'raw_jobs.json')
    if '--skip-fetch' in sys.argv and os.path.exists(raw_path):
        jobs = json.load(open(raw_path))
    else:
        cfg = json.load(open(os.path.join(HERE, 'sources.json')))
        jobs = fetch_all(cfg['sources'])
        json.dump(jobs, open(raw_path, 'w'))
    print(f'total fetched: {len(jobs)}')

    # rules
    for j in jobs:
        dc_pure = j['company'] in DC_PURE_COMPANIES
        j['excluded'], j['min_years'], j['skills'], j['score'] = rules.evaluate(j, dc_pure)

    # store (incremental memory across runs)
    db = sqlite3.connect(os.path.join(HERE, 'jobs.sqlite'))
    db.execute('''CREATE TABLE IF NOT EXISTS jobs
        (uid TEXT PRIMARY KEY, company TEXT, title TEXT, url TEXT,
         first_seen TEXT, last_seen TEXT, excluded TEXT, score INT)''')
    new_uids = set()
    for j in jobs:
        cur = db.execute('SELECT uid FROM jobs WHERE uid=?', (j['uid'],)).fetchone()
        if cur is None:
            new_uids.add(j['uid'])
            db.execute('INSERT INTO jobs VALUES (?,?,?,?,?,?,?,?)',
                       (j['uid'], j['company'], j['title'], j['url'],
                        TODAY, TODAY, j['excluded'] or '', j['score']))
        else:
            db.execute('UPDATE jobs SET last_seen=?, excluded=?, score=? WHERE uid=?',
                       (TODAY, j['excluded'] or '', j['score'], j['uid']))
    db.commit()
    for j in jobs:
        j['is_new'] = j['uid'] in new_uids

    kept = [j for j in jobs if not j['excluded']]
    print(f'kept after rules: {len(kept)}')
    from collections import Counter
    for reason, n in Counter(j['excluded'] for j in jobs if j['excluded']).most_common():
        print(f'  excluded {n:5d}  {reason}')

    # CSV export (everything, sorted: kept-by-score first)
    csv_path = os.path.join(HERE, 'output', f'jobs_all_{TODAY}.csv')
    jobs.sort(key=lambda j: (j['excluded'] is not None, -j['score']))
    with open(csv_path, 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.writer(f)
        w.writerow(['status', 'company', 'title', 'level_hint_years', 'locations',
                    'skills_matched', 'keyword_score', 'exclude_reason', 'new_this_run',
                    'url', 'requirements_excerpt'])
        for j in jobs:
            req = (j['min_quals'] or rules.PREF_SPLIT.split(j['description'])[0])
            w.writerow(['kept' if not j['excluded'] else 'excluded',
                        j['company'], j['title'], j['min_years'],
                        '; '.join(j['locations'])[:200],
                        '; '.join(j['skills']), j['score'],
                        j['excluded'] or '', 'Y' if j['is_new'] else '',
                        j['url'], re.sub(r'\s+', ' ', req)[:1200]])
    print('csv ->', csv_path)

    # review file: top candidates for qualitative pass
    # Google's top-20 was already hand-tiered in the 2026-07-13 report; focus on the rest.
    # Dedupe multi-city clones of the same role, keeping the highest-scoring copy.
    kept.sort(key=lambda j: -j['score'])
    seen_role, top = set(), []
    from collections import Counter as _C
    per_company = _C()
    for j in kept:
        if j['source'] == 'google':               # already hand-tiered separately
            continue
        if rules.HANDS_ON_TIER.search(j['title']):  # technician/specialist tier
            continue
        key = (j['company'], re.sub(r'[^a-z]', '', j['title'].lower()))
        if key in seen_role or per_company[j['company']] >= 10:
            continue
        seen_role.add(key)
        per_company[j['company']] += 1
        top.append(j)
        if len(top) >= 50:
            break
    rev_path = os.path.join(HERE, 'output', 'review_candidates.txt')
    with open(rev_path, 'w') as f:
        for j in top:
            req = (j['min_quals'] or rules.PREF_SPLIT.split(j['description'])[0])
            pref = j['pref_quals'] or ''.join(rules.PREF_SPLIT.split(j['description'])[1:2])
            f.write(f"##### [{j['score']}] {j['company']} | {j['title']} | minY={j['min_years']}\n")
            f.write(f"LOC: {'; '.join(j['locations'])[:150]}\nURL: {j['url']}\n")
            f.write('REQ: ' + re.sub(r'\s+', ' ', req)[:900] + '\n')
            if pref:
                f.write('PREF: ' + re.sub(r'\s+', ' ', pref)[:500] + '\n')
            desc = re.sub(r'\s+', ' ', j['description'])[:400]
            if desc:
                f.write('DESC: ' + desc + '\n')
            f.write('\n')
    print('review ->', rev_path, f'({len(top)} candidates)')


if __name__ == '__main__':
    main()
