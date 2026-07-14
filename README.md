# job-hunter

**Multi-company job scraping + hard-rule filtering pipeline for data-center / infrastructure roles.**

Point it at 15+ company career sites, and it returns a deduplicated, scored CSV of
openings that pass *your* hard gates — most importantly the one no job board
supports: **exclude any role whose minimum qualifications demand ≥ N years of
experience**, parsed from the actual JD text.

Built because career-site "experience level" filters lie: a "Mid level" tag can
hide an 8-year minimum. This pipeline reads the qualifications text instead.

## Supported sources (all anonymous, no login, no account risk)

| Adapter | Covers | Notes |
|---|---|---|
| `google` | Google Careers | server-rendered HTML; min quals available on list pages |
| `amazon` | Amazon / AWS | public `search.json`; structured basic/preferred qualifications |
| `workday` | NVIDIA, Aligned, CyrusOne, any Workday tenant | `wday/cxs` JSON API |
| `greenhouse` | CoreWeave, Nebius, Anthropic, xAI, Together AI, EdgeConneX, any board | public boards API |
| `ashby` | OpenAI, Crusoe, Lambda, any board | public posting API |
| `tiktok` | TikTok / ByteDance careers | `api.lifeattiktok.com` |

Adding a Greenhouse/Ashby/Workday company = one line in `sources.json`.

## Quickstart

```bash
pip install beautifulsoup4         # the only dependency
python3 run.py                     # full fetch (~5 min), writes CSV + SQLite
python3 run.py --skip-fetch       # re-run rules/scoring on cached raw data
python3 -m pytest tests -q        # 20 offline tests, no network
```

Outputs:
- `output/jobs_all_<date>.csv` — every job with keep/exclude status, the reason,
  matched skills, and a relevance score
- `output/review_candidates.txt` — top candidates for a qualitative pass
- `jobs.sqlite` — incremental store; re-runs flag `new_this_run`

## Filtering rules (`rules.py`)

1. **Years hard gate** — parses `N+ years`, `N-M years` (lower bound), word
   numbers, and explicitly-hard phrasing (`Minimum N years`, `at least N`) even
   when buried after a "preferred" marker. Structured minimum-qualification
   fields are trusted as-is; free-text JDs get their preferred section stripped
   first.
2. **US-only** — case-sensitive state codes (so `Pas-de-Calais` ≠ Delaware),
   explicit non-US market rejection.
3. **Role family** — target families in, SWE/silicon/sales/legal out;
   Director+/Principal/Staff titles out; TS/SCI-clearance roles out.
4. **Skill scoring** — keyword matrix over the JD (currently tuned for a
   data-center TPM profile: capacity planning, DCIM/EMS/BMS, physical security,
   EHS, supply chain). Externalizing this into a `profile.yaml` is the top
   roadmap item.

## Honest limitations

- The skill matrix and role families are **hardcoded for one person's profile**
  today. Fork and edit `rules.py`, or wait for `profile.yaml`.
- Free-text JDs (Workday/Greenhouse/Ashby) have no machine-readable
  minimum-vs-preferred split; the parser is careful but not infallible.
- Backlog sources that resist anonymous access (Equinix/Phenom, Microsoft,
  Digital Realty/Oracle HCM, several colos behind WAFs) are listed in
  `sources.json` and intentionally unimplemented.
- LinkedIn / Indeed are **out of scope by design** — aggressive anti-bot,
  account-ban risk, ToS issues. Company-owned boards only.

## Etiquette

Requests are rate-limited (0.3–0.5 s between calls per host) and read-only.
Run it a few times a day at most; this is a personal job-search tool, not a
crawler farm. Respect each site's terms.

## Verification

Gated with [truth-auditor](https://github.com/CTlanston/truth-auditor):
completion 100%, depth L1, all modules REAL, 20 offline tests green.

## License

MIT
