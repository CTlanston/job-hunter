"""Offline tests for adapter parsing helpers (no network)."""
import html
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import adapters


def test_text_strips_html():
    assert adapters._text('<p>Hello <b>world</b></p>') == 'Hello\nworld'


def test_greenhouse_double_encoded_content_unescapes_then_strips():
    # Greenhouse regression: content arrives entity-encoded, tags inside
    raw = '&lt;div&gt;&lt;p&gt;Minimum 10 years&lt;/p&gt;&lt;/div&gt;'
    assert adapters._text(html.unescape(raw)) == 'Minimum 10 years'


def test_adapter_registry_complete():
    assert set(adapters.ADAPTERS) == {
        'google', 'amazon', 'workday', 'greenhouse', 'ashby', 'tiktok'}
