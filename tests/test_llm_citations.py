"""No provider network call: test actual source numbering and fail-closed response validation."""
import pathlib,sys
import pytest
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent.parent))
from visa_rag import llm

def passages():
    return [dict(source_id=s,organisation='Authority',fetched='2026-12-01',url=f'https://example.gov/{s}',text=f'Passage {i}') for i,s in enumerate(['a','a','b'])]

@pytest.mark.parametrize('raw', [None,{},'', 'uncited answer', 'Wrong source [3]', 'Bad [0]', 'Bad [-1]', 'Bad [1,2]', 'Bad [1', 'Bad [1]]'])
def test_malformed_llm_citations_fallback(raw,monkeypatch):
    monkeypatch.setenv('OPENAI_API_KEY','test')
    monkeypatch.delenv('GEMINI_API_KEY',raising=False)
    monkeypatch.setattr(llm,'_post',lambda *a:{'choices':[{'message':{'content':raw}}]})
    assert llm.generate('Question',passages()) is None

@pytest.mark.parametrize('provider',['gemini','openai'])
def test_duplicate_source_citation_matches_display(provider,monkeypatch):
    monkeypatch.delenv('GEMINI_API_KEY',raising=False)
    monkeypatch.delenv('OPENAI_API_KEY',raising=False)
    monkeypatch.setenv(provider.upper()+'_API_KEY','test')
    def fake_post(url,payload,headers):
        prompt=payload['contents'][0]['parts'][0]['text'] if provider=='gemini' else payload['messages'][0]['content']
        assert prompt.count('[1] (Authority') == 2
        assert prompt.count('[2] (Authority') == 1
        assert '[3] (Authority' not in prompt
        if provider=='gemini':
            return {'candidates':[{'content':{'parts':[{'text':'Source A [1]; source B [2]'}]}}]}
        return {'choices':[{'message':{'content':'Source A [1]; source B [2]'}}]}
    monkeypatch.setattr(llm,'_post',fake_post)
    assert llm.generate('Question',passages()) == 'Source A [1]; source B [2]'
