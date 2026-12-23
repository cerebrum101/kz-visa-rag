"""Frozen policy regression matrix: each country/passport cell is independently read
from the original source Markdown, not the production parser or a model.
These are snapshot transcription tests, not live visa-law verification.
"""
import csv
import json
import pathlib
import re
import sys
from collections import defaultdict
import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from visa_rag.answer import compose, render

def expected_rows():
    rows = defaultdict(list)
    raw = (ROOT / 'data/snapshots/kz-govkz-visafree.md').read_text()
    for line in raw.splitlines():
        if re.match(r'^\|\s*\d+\.\s*\|', line):
            cells = next(csv.reader([line.strip().strip('|')], delimiter='|'))
            if len(cells) == 5:
                _, country, diplomatic, service, ordinary = map(str.strip, cells)
                rows[country].append(dict(D=diplomatic, S=service, N=ordinary))
    assert len(rows) == 193, 'Review changed corpus before changing coverage'
    return rows

ROWS = expected_rows()
LABELS = dict(D='diplomatic', S='official', N='ordinary')
CASES = [(country, code) for country in ROWS for code in LABELS]

@pytest.fixture(scope='module')
def frozen():
    return json.loads((ROOT / 'docs/index.json').read_text())

@pytest.mark.parametrize('country,code', CASES, ids=[f'{c}-{p}' for c,p in CASES])
def test_exact_passport_rule(frozen, country, code):
    expected = list(dict.fromkeys(r[code] for r in ROWS[country]))
    answer = compose(f'What is the visa regime for Kazakhstan {LABELS[code]} passport holders visiting {country}?', frozen, use_llm=False)
    assert answer['mode'] == 'regime', answer
    rule = answer['regime']
    assert (rule['country'], rule['passport'], rule['values']) == (country, code, expected)
    assert rule['status'] == ('conflict' if len(expected)>1 else 'recorded')
    assert not rule['assumption']
    assert len(rule['passage_ids']) == len(ROWS[country])
    assert answer['sources'][0]['url'] == 'https://www.gov.kz/org/mfa/activities/34741?lang=en'
    assert answer['sources'][0]['fetched']
    assert all(item['cite']==1 and item['text'].endswith(value) for item,value in zip(answer['extract'], expected))
    assert len(answer['extract']) == len(expected)
    passages = {p['id']: p for p in frozen['passages']}
    assert all(country in passages[pid]['text'] and passages[pid]['source_id']=='kz-govkz-visafree' for pid in rule['passage_ids'])

@pytest.mark.parametrize('question,status', [
    ('Do I need a visa for Mars?', 'missing'),
    ('Do Indian citizens need a visa for Germany?', 'outside_scope'),
    ('Do Kazakhstan citizens need a visa for Syria, not Serbia?', 'ambiguous'),
    ('Visa regime for Japan with ordinary and diplomatic passports?', 'ambiguous'),
    ('Need a visa for China as Kazakhstan citizen in transit?', 'missing'),
])
def test_scope_abstains(frozen, question, status, monkeypatch):
    from visa_rag import llm
    monkeypatch.setattr(llm, 'generate', lambda *a: pytest.fail('unresolved scope called LLM'))
    result=compose(question,frozen,use_llm=True)
    assert result['mode']=='none' and result['regime']['status']==status
    assert not result['extract'] and not result['sources']

@pytest.mark.parametrize('question',[ 'Nigeria visitor visa fee', 'Montenegro tourist visa cost', 'What visa do I need for Mars?', 'Visa processing fee?'])
def test_missing_destination_evidence(frozen,question):
    result=compose(question,frozen,use_llm=False)
    assert result['mode']=='none' and not result['extract']

def test_conflict_notice_and_default_assumption(frozen, monkeypatch):
    from visa_rag import llm
    monkeypatch.setattr(llm, 'generate', lambda *a: pytest.fail('exact regime called LLM'))
    result=compose('Do I need a visa for Canada?',frozen,use_llm=True)
    assert result['regime']['status']=='conflict'
    assert result['regime']['assumption'] and len(result['regime']['values'])==2
    assert 'conflicting' in render(result) and 'ordinary' in render(result)
