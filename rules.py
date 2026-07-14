"""Deterministic filter + scoring rules for Lanston's profile."""
import re

# --- years hard gate ------------------------------------------------------
PREF_SPLIT = re.compile(
    r'(?i)preferred qualifications|preferred skills|nice to have|bonus points'
    r'|preferred:|it would be great if|stand out|plus:|pluses\b|preferred experience')
RANGE_PAT = re.compile(r'(\d{1,2})\s*[-–—]\s*\d{1,2}\s*\+?\s*(?:years|yrs)', re.I)
YEARS_PAT = re.compile(r'(\d{1,2})\s*\+?\s*(?:or more\s*)?(?:years|yrs)\b', re.I)
WORDS = {'five': 5, 'six': 6, 'seven': 7, 'eight': 8, 'nine': 9, 'ten': 10}


def min_years_required(job):
    """Max years demanded by the requirements part of the JD (hard gate input).
    Uses structured min_quals when present, else the description with any
    detectable 'preferred' section removed. Ranges like '3-5 years' count as
    their lower bound."""
    if job['min_quals']:
        req = job['min_quals']
    else:
        req = PREF_SPLIT.split(job['description'])[0]
    req = req.replace(',', '')
    yrs = [int(m.group(1)) for m in RANGE_PAT.finditer(req)]
    stripped = RANGE_PAT.sub(' ', req)
    yrs += [int(m.group(1)) for m in YEARS_PAT.finditer(stripped)]
    yrs += [v for w, v in WORDS.items()
            if re.search(rf'\b{w}\s+\+?\s*years', stripped, re.I)]
    # explicitly-hard phrasing counts wherever it appears, even after a
    # 'preferred' section marker ("Minimum 10 years...", "at least 6 years")
    whole = (job['min_quals'] + ' ' + job['description']).replace(',', '')
    yrs += [int(m.group(1)) for m in re.finditer(
        r'(?i)(?:minimum (?:of )?|at least )(\d{1,2})\s*\+?\s*years', whole)]
    yrs += [int(m.group(1)) for m in re.finditer(
        r'(?i)(\d{1,2})\s*\+?\s*years[^.]{0,30}(?:is |are )?required', whole)]
    yrs = [y for y in yrs if y <= 30]        # ignore '24x7', '365 days' noise
    return max(yrs) if yrs else 0


# --- role relevance -------------------------------------------------------
ROLE_OK = re.compile(
    r'(?i)program manager|project manager|technical program|\btpm\b|campus lead'
    r'|operations manager|operations lead|operations engineer|site operations'
    r'|it operations|facilit|critical environment|controls|\behs\b'
    r'|environmental health|safety|physical security|security (manager|program|specialist)'
    r'|construction|site acquisition|site selection|energy|supply chain|logistics'
    r'|deployment|capacity|infrastructure (manager|lead|program)|asset manag'
    r'|commissioning|maintenance|plant engineer|data cent(er|re)|colocation')
ROLE_BAD = re.compile(
    r'(?i)software (dev|eng)|swe\b|account (executive|manager)|sales|marketing'
    r'|attorney|counsel|paralegal|recruit|talent|people ops|scientist|research'
    r'|machine learning engineer|ml engineer|ai engineer|silicon|asic|rtl|dft\b'
    r'|firmware|kernel|site reliability|solutions architect|customer (success|engineer)'
    r'|finance|accountant|accounting|payroll|tax\b|treasury|intern\b|apprentice'
    r'|\blegal\b|people (program|operations|partner)|human resources|development engineer'
    r'|physician|nurse|chef|barista|warehouse associate|driver\b|fulfillment')
SENIOR_BAD = re.compile(
    r'(?i)\b(principal|director|vice president|vp\b|head of|chief|distinguished'
    r'|fellow|staff|sr\.? principal|executive)\b')
CLEARANCE = re.compile(
    r'(?i)(active|current)[^.]{0,40}(TS/SCI|Top Secret|Secret.{0,10}Clearance'
    r'|Government Security Clearance)|TS/SCI')
HANDS_ON_TIER = re.compile(r'(?i)\btech(nician)?\b|\btech [ivx]+\b|specialist')
# big-tech sources need explicit DC relevance; pure-DC/AI-infra companies don't
NEEDS_DC_TERM = {'google', 'amazon', 'workday_bigtech', 'tiktok'}
DC_TERM = re.compile(r'(?i)data cent|datacenter|critical facilit|colocation|colo\b')

NON_US = re.compile(
    r'(?i)europe|netherlands|france|germany|united kingdom|\bUK\b|ireland'
    r'|israel|india|singapore|japan|china|canada|mexico|brazil|amsterdam'
    r'|london|dublin|paris|LATAM|APAC|EMEA')
US_WORDS = re.compile(r'(?i)\b(USA|United States|U\.S\.)\b'
                      r'|remote\s*[-–]?\s*(US\b|United States)')
US_STATE = re.compile(   # state codes are uppercase — keep this case-sensitive
    r'\b(AL|AK|AZ|AR|CA|CO|CT|DE|FL|GA|HI|ID|IL|IN|IA|KS|KY|LA|ME|MD|MA|MI|MN'
    r'|MS|MO|MT|NE|NV|NH|NJ|NM|NY|NC|ND|OH|OK|OR|PA|RI|SC|SD|TN|TX|UT|VT|VA'
    r'|WA|WV|WI|WY|DC)\b')
US_CITY = re.compile(
    r'(?i)san jose|san francisco|sunnyvale|santa clara|seattle|bellevue|redmond'
    r'|austin|dallas|atlanta|new york|boston|chicago|denver|phoenix|portland'
    r'|reston|ashburn|sterling|columbus|kansas city|memphis|virginia|texas'
    r'|california|oregon|arizona|georgia|iowa|nebraska|oklahoma|nevada|ohio'
    r'|tennessee|carolina|alabama|indiana|illinois|michigan|missouri|wyoming'
    r'|minnesota|mississippi')


def is_us(job):
    blob = ' ; '.join(job['locations'])
    if not blob.strip():
        return False
    if NON_US.search(blob) and not US_WORDS.search(blob):
        return False
    return bool(US_WORDS.search(blob) or US_STATE.search(blob)
                or US_CITY.search(blob))


# --- skill match scoring --------------------------------------------------
SKILLS = {
    'program/project mgmt': r'(?i)program manag|project manag|cross-functional|stakeholder|\bPMP\b',
    'capacity planning':    r'(?i)capacity plan|capacity manag|demand plan|forecast',
    'deployment/delivery':  r'(?i)deploy|delivery|fleet|provision|ramp\b',
    'DCIM/EMS/BMS controls': r'(?i)\bDCIM\b|\bEMS\b|\bBMS\b|\bEPMS\b|building management|control system|SCADA|monitoring system',
    'IT/DC operations':     r'(?i)data cent(er|re) operation|server operation|IT operation|hardware operation|troubleshoot|incident',
    'physical security':    r'(?i)physical security|access control|badge|CCTV|security system',
    'EHS/safety':           r'(?i)\bEHS\b|environmental health|safety program|OSHA|fire (protection|suppression|life safety)|life safety',
    'construction/site':    r'(?i)construction|site selection|site acquisition|commissioning|retrofit|fit-?up|buildout|greenfield',
    'supply chain/procure': r'(?i)supply chain|procurement|logistics|vendor|supplier|inventory|asset manag',
    'data/analytics':       r'(?i)\bSQL\b|dashboards?|data analy|metrics|\bBI\b|BigQuery|Tableau|Python',
    'power/cooling infra':  r'(?i)electrical|mechanical|power distribution|cooling|HVAC|\bUPS\b|generator|critical (facility|environment|power)|megawatt|\bMW\b',
}
TITLE_BOOST = re.compile(
    r'(?i)data cent|technical program|program manager|supply chain|capacity'
    r'|deployment|ehs|safety|security|controls|critical|infrastructure|site (acquisition|selection)')


def evaluate(job, dc_pure=True):
    """Returns (excluded_reason_or_None, min_years, matched_skills, score)."""
    title = job['title']
    yrs = min_years_required(job)
    blob = ' '.join([title, job['min_quals'], job['pref_quals'], job['description']])

    excluded = None
    if not is_us(job):
        excluded = 'non-US location'
    elif SENIOR_BAD.search(title):
        excluded = 'seniority too high (Director/Principal/Staff+)'
    elif CLEARANCE.search(job['min_quals'] or job['description'][:2000]):
        excluded = 'requires US security clearance'
    elif yrs >= 5:
        excluded = f'requires {yrs}y (hard gate >=5y)'
    elif ROLE_BAD.search(title):
        excluded = 'irrelevant role family'
    elif not ROLE_OK.search(title):
        excluded = 'title outside target role families'
    elif not dc_pure and not DC_TERM.search(blob):
        excluded = 'no data-center relevance'

    matched = [k for k, pat in SKILLS.items() if re.search(pat, blob)]
    score = len(matched) + (2 if TITLE_BOOST.search(title) else 0)
    return excluded, yrs, matched, score
