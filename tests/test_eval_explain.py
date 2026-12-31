"""A miss has to say what kind of miss it is.

Three different problems look identical in a coverage number: the corpus never
had the fact, retrieval did not bring the passage that carries it, or the
passage was retrieved and something else was quoted. The eval names the class so
a miss becomes a work item instead of a percentage.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from visa_rag.eval import classify_miss

HITS = [{"text": "The standard fee is $185.00 for a visitor visa."}]
INDEX = {"passages": HITS + [{"text": "Interviews are held in Astana and Almaty."}]}


def test_a_fact_the_answer_quotes_is_answered():
    assert classify_miss("185", HITS, "the fee is $185.00", INDEX) == "answered"


def test_a_fact_in_a_retrieved_passage_that_was_not_quoted():
    assert classify_miss("185", HITS, "pay the visa application fee", INDEX) == "retrieved, not quoted"


def test_a_fact_the_corpus_has_but_retrieval_missed():
    assert classify_miss("almaty", HITS, "no answer", INDEX) == "in the corpus, not retrieved"


def test_a_fact_the_corpus_never_had():
    assert classify_miss("vfs", HITS, "no answer", INDEX) == "not in the corpus"


def test_matching_is_case_insensitive():
    assert classify_miss("ASTANA", [], "interviews are held in astana", INDEX) == "answered"


def test_an_index_without_passages_does_not_crash():
    assert classify_miss("185", [], "", {}) == "not in the corpus"
