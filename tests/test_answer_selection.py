"""Selection rules that keep an extractive answer quotable.

These tests pin the three ways the answerer used to quote the wrong thing:
page furniture, sources about a different country, and a currency name that
reads like a destination.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from visa_rag.answer import MAX_PER_PASSAGE, compose
from visa_rag.index import build_index

FILLER = "Applications are made online and the decision is sent by email. " * 4


def _write(directory: pathlib.Path, name: str, meta: dict, body: str) -> None:
    front = "\n".join(f"{k}: {v}" for k, v in meta.items())
    (directory / name).write_text(f"---\n{front}\n---\n\n{body}")


def _index(tmp_path, pages):
    d = tmp_path / "snap"
    d.mkdir()
    for name, meta, body in pages:
        _write(d, name, meta, body)
    return build_index(d)


UK = (
    "uk-page.md",
    {"source_id": "uk-page", "title": "\"UK visitor visa\"", "url": "https://gov.example/uk",
     "organisation": "\"UK Gov\"", "country": "\"United Kingdom\"", "language": "en",
     "fetched": "2026-12-01"},
    "# Visitor visa\n\nA Standard Visitor visa costs 115 GBP for a visit of up to 6 months. "
    "You can apply online before you travel. " + FILLER +
    "\n\n# Page furniture\n\n!Woman at the train station, holding travel documents. "
    "This website uses cookies to improve your experience. See the options below: "
    "Follow us on social media for visa updates and news. " + FILLER,
)

INDIA = (
    "in-page.md",
    {"source_id": "in-page", "title": "\"India e-Visa\"", "url": "https://ind.example/evisa",
     "organisation": "\"Indian Embassy\"", "country": "\"India\"", "language": "en",
     "fetched": "2026-12-01"},
    "# e-Visa fees\n\nДля граждан Казахстана оплата составляет 80 долларов США за электронную визу. "
    "The India e-Visa application is filed online and approved by email. " + FILLER,
)

AGGREGATOR = (
    "kz-page.md",
    {"source_id": "kz-page", "title": "\"Kazakhstan outbound rules\"", "url": "https://mfa.example/list",
     "organisation": "\"Kazakhstan MFA\"", "country": "\"Kazakhstan (outbound)\"", "language": "en",
     "fetched": "2026-12-01"},
    "# Visa-free travel\n\nGeorgia allows Kazakhstan citizens to stay visa-free for up to 90 days. "
    "The same list names Serbia and Oman with shorter stays. " + FILLER,
)


US_FEES = (
    "us-fees.md",
    {"source_id": "us-fees", "title": "\"Visa fees\"", "url": "https://state.example/fees",
     "organisation": "\"U.S. Department of State\"", "country": "\"United States\"",
     "language": "en", "fetched": "2026-12-01"},
    "# Fees\n\nNonimmigrant visa application processing fee (non-refundable):\n$185.00\n\n"
    "Petition based visa categories:\n$205.00\n\n" + FILLER,
)


def test_an_amount_on_its_own_line_is_quoted_with_what_it_pays_for(tmp_path):
    """A fee table puts the figure on its own line; quoting "$185.00" alone says nothing."""
    index = _index(tmp_path, [US_FEES])
    result = compose("How much does a US visa cost?", index, use_llm=False)
    quoted = " ".join(e["text"] for e in result["extract"])
    assert "185" in quoted
    assert any("processing fee" in e["text"] and "185" in e["text"] for e in result["extract"])


def test_a_bare_amount_is_not_promoted_into_an_answer_by_itself(tmp_path):
    index = _index(tmp_path, [US_FEES])
    result = compose("How much does a US visa cost?", index, use_llm=False)
    assert all(e["text"].strip() not in ("$185.00", "$205.00") for e in result["extract"])


ITALY = (
    "it-fees.md",
    {"source_id": "it-fees", "title": "\"Visti Schengen\"", "url": "https://amb.example/costi",
     "organisation": "\"Ambasciata d'Italia\"", "country": "\"Italy\"", "language": "it",
     "fetched": "2026-12-01"},
    "# Costi\n\nVISTI SCHENGEN (TIPO C): 90 euro\n\nMODALITA DI PAGAMENTO\n\n"
    "Il pagamento avviene presso gli uffici del fornitore. " + FILLER,
)


def test_a_price_row_in_capitals_is_an_answer(tmp_path):
    """An ALL-CAPS line with a figure is a fee row, not a heading."""
    index = _index(tmp_path, [ITALY])
    result = compose("How much does an Italian Schengen visa type C cost?", index, use_llm=False)
    quoted = " ".join(e["text"] for e in result["extract"])
    assert "90 euro" in quoted


def test_a_heading_in_capitals_is_still_skipped(tmp_path):
    index = _index(tmp_path, [ITALY])
    result = compose("How much does an Italian Schengen visa type C cost?", index, use_llm=False)
    assert all("MODALITA DI PAGAMENTO" not in e["text"] for e in result["extract"])


def test_page_furniture_is_never_quoted(tmp_path):
    index = _index(tmp_path, [UK])
    result = compose("how much is a UK visitor visa", index, use_llm=False)
    texts = " ".join(e["text"] for e in result["extract"]).lower()
    assert "115 gbp" in texts
    for junk in ("!woman", "cookies", "follow us", "see the options"):
        assert junk not in texts


def test_source_about_another_country_is_not_quoted(tmp_path):
    index = _index(tmp_path, [UK, INDIA])
    result = compose("how much is a UK visitor visa", index, use_llm=False)
    cited = {s["source_id"] for e in result["extract"]
             for s in result["sources"] if s["n"] == e["cite"]}
    assert "uk-page" in cited
    assert "in-page" not in cited


def test_currency_name_is_not_a_destination(tmp_path):
    # "долларов США" (US dollars) must not make an Indian page a US source
    index = _index(tmp_path, [UK, INDIA])
    result = compose("Сколько стоит виза США для гражданина Казахстана?", index, use_llm=False)
    cited = {s["source_id"] for e in result["extract"]
             for s in result["sources"] if s["n"] == e["cite"]}
    assert "in-page" not in cited


def test_aggregator_page_may_answer_any_destination(tmp_path):
    index = _index(tmp_path, [UK, AGGREGATOR])
    result = compose("Do citizens of Kazakhstan need a visa for Georgia?", index, use_llm=False)
    texts = " ".join(e["text"] for e in result["extract"]).lower()
    assert "georgia" in texts


def test_at_most_two_sentences_per_passage(tmp_path):
    body = ("# Fees\n\nA Standard Visitor visa costs 115 GBP for up to 6 months. "
            "The fee is paid online when the application is submitted. "
            "A long-stay visitor visa costs 1279 GBP and is decided in three weeks. "
            + FILLER)
    index = _index(tmp_path, [UK[:2] + (body,)])
    result = compose("how much is a UK visitor visa", index, use_llm=False)
    per_cite = {}
    for e in result["extract"]:
        per_cite[e["cite"]] = per_cite.get(e["cite"], 0) + 1
    assert per_cite, "expected an extract"
    assert max(per_cite.values()) <= MAX_PER_PASSAGE


ITALY_CENTRES = (
    "it-page.md",
    {"source_id": "it-page", "title": "\"Italy visa application centre\"",
     "url": "https://it.example/vac", "organisation": "\"Italian Embassy\"",
     "country": "\"Italy\"", "language": "en", "fetched": "2026-12-01"},
    "# Visa application centres\n\nThe VFS offices are located at:\n\n**Almaty**\n\n"
    "Address: Office 03-33, 4th floor Forum Mall, Seifullin ave. 617\n\n"
    "**Astana**\n\nAddress: Kabanbay Batyr avenue 6/1, Business Centre Kaskad, Office 52\n\n"
    "**Atyrau**\n\nAddress: Ground floor Business Center Avangard, Kurmangazy str.12B\n\n"
    "The centre is open from Monday to Friday and appointments are made online. " + FILLER,
)


def test_an_address_under_another_city_heading_is_not_quoted(tmp_path):
    """The page lists one address per city; the Astana question gets the Astana one."""
    index = _index(tmp_path, [ITALY_CENTRES])
    extract = " ".join(e["text"] for e in
                       compose("Where is the Italy visa application centre in Astana?",
                               index, k=5, use_llm=False)["extract"])
    assert "Kabanbay" in extract
    assert "Avangard" not in extract  # the Atyrau address
    assert "Seifullin" not in extract  # the Almaty address
