"""Targeted regressions after independently identified phase-1 residual failures."""
import json,pathlib,sys
import pytest
ROOT=pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT))
from visa_rag.answer import compose
@pytest.fixture(scope='module')
def index(): return json.loads((ROOT/'docs/index.json').read_text())
@pytest.mark.parametrize('q,dest,expected',[
 ('KZ ordinary passport: visiting Baku for 45 days. Any registration requirement?', 'Azerbaijan','registration'),
 ('Таджикистан: 40 дней с обычным паспортом РК. Нужно регистрироваться?', 'Tajikistan','registration'),
 ('Visa regime for Kazakhstan ordinary passport in Burundi','Burundi','visa'),
 ('Замбия: можно ли получить визу по прилёте гражданину Казахстана?', 'Zambia','visa on the arrival'),
])
def test_exact_scope_and_policy(index,q,dest,expected):
 r=compose(q,index,use_llm=False)
 assert r['mode']=='regime' and r['regime']['country']==dest
 assert expected in ' '.join(r['regime']['values'])
@pytest.mark.parametrize('q',[
 'What registration requirement in Wakanda?',
 'Unknown country, passport and documents?',
 'Доминиканская Республика, а не Доминика: обычный паспорт РК, 50 дней.',
 'How long may I remain in Schengen under a completely new hypothetical 2028 digital nomad visa?',
 'Can you guarantee I will get a Canadian visitor visa if I buy a refundable ticket?',
 'KZ ordinary passport registration requirement in Canada?',
 'What is the guarantee for France?',
 'Where to register after entering Japan?',
])
def test_fail_closed_without_supported_scope(index,q,monkeypatch):
 from visa_rag import llm
 monkeypatch.setattr(llm,'generate',lambda *a:pytest.fail('unresolved scope invoked model'))
 r=compose(q,index,use_llm=True)
 assert r['mode']=='none' and not r['extract'] and not r['sources']
def test_italy_standard_child_fee_is_not_treaty_fee(index):
 r=compose('Итальянский шенген: туристу 9 лет и взрослому, сколько сбор именно за визу C?',index,use_llm=False)
 actual='\n'.join(e['text'] for e in r['extract'])
 assert '90 euro' in actual and '45 euro' in actual and '35 euro' not in actual
 assert r['sources'][0]['source_id']=='it-ambastana-costa'
