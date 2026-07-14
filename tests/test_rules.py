"""Unit tests for the deterministic filter rules.

Every case here is a regression from a real bug hit during the first
multi-company run (2026-07-13) — see git history.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import rules


def job(min_quals='', description='', title='PM', locations=None):
    return {'title': title, 'min_quals': min_quals, 'pref_quals': '',
            'description': description,
            'locations': locations or ['Atlanta, GA, USA']}


# ---- years hard gate -------------------------------------------------------

def test_structured_min_quals_years():
    assert rules.min_years_required(job(min_quals='8 years of experience')) == 8


def test_range_counts_lower_bound():
    # "3-5 years" means the requirement is 3, not 5
    assert rules.min_years_required(job(min_quals='3-5 years of PM work')) == 3


def test_preferred_section_is_ignored_in_free_text():
    desc = ('Requirements: 2 years of program management. '
            'Preferred qualifications: 7 years in hyperscale environments.')
    assert rules.min_years_required(job(description=desc)) == 2


def test_explicit_minimum_after_preferred_marker_still_counts():
    # EdgeConneX regression: hard wording buried after a "preferred" marker
    desc = ('Certifications preferred: PMP. Experience: '
            'Minimum 10 years in data center construction.')
    assert rules.min_years_required(job(description=desc)) == 10


def test_word_numbers():
    assert rules.min_years_required(job(min_quals='five years of EHS work')) == 5


def test_uptime_noise_is_not_years():
    assert rules.min_years_required(job(min_quals='24x7 operations, 365 days')) == 0


def test_gate_excludes_at_five_years():
    excluded, yrs, _, _ = rules.evaluate(job(min_quals='5 years of experience'))
    assert yrs == 5 and 'hard gate' in excluded


def test_gate_keeps_four_years():
    excluded, yrs, _, _ = rules.evaluate(
        job(title='Data Center Program Manager', min_quals='4 years of experience'))
    assert yrs == 4 and excluded is None


# ---- US location filter ----------------------------------------------------

def test_lowercase_de_in_french_place_is_not_delaware():
    assert not rules.is_us(job(locations=['Béthune, Pas-de-Calais, France']))


def test_remote_europe_is_not_us():
    assert not rules.is_us(job(locations=['Remote - Europe']))


def test_remote_united_states_is_us():
    assert rules.is_us(job(locations=['Remote - United States']))


def test_plain_us_city_state():
    assert rules.is_us(job(locations=['Sunnyvale, CA, USA']))


def test_spelled_out_state():
    assert rules.is_us(job(locations=['Kansas City, Missouri, United States']))


# ---- role / seniority / clearance gates ------------------------------------

def test_security_clearance_excluded():
    excluded, _, _, _ = rules.evaluate(
        job(min_quals='Current, active TS/SCI US Government Security Clearance'))
    assert excluded == 'requires US security clearance'


def test_director_title_excluded():
    excluded, _, _, _ = rules.evaluate(job(title='Principal Program Manager'))
    assert 'seniority' in excluded


def test_irrelevant_family_excluded():
    excluded, _, _, _ = rules.evaluate(job(title='Software Engineer, Data Center'))
    assert excluded == 'irrelevant role family'


def test_skill_scoring_matches_profile():
    j = job(title='Technical Program Manager, Data Center Capacity Planning',
            min_quals='Experience with DCIM and SQL, capacity planning, vendors')
    excluded, _, skills, score = rules.evaluate(j)
    assert excluded is None
    assert 'capacity planning' in skills and 'DCIM/EMS/BMS controls' in skills
    assert score >= 4
