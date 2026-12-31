"""A snapshot that exists is not automatically a snapshot that can answer."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from visa_rag.health import source_health, summary
from visa_rag.index import build_index

GOOD_BODY = (
    "# Visitor visa\n\nA Standard Visitor visa costs 115 GBP for up to 6 months. "
    "You can apply online before you travel and you need a valid passport. "
    "The decision usually arrives within three weeks of the appointment. "
    "Applications are made through the official government website only.\n"
)

SHELL_BODY = (
    "Skip to navigation\nSkip to main content\nLoading\nSelect language\nEnglish\n"
    "Menu\nHome\nSearch\nBack\nCancel\nNeed a hand?\nPortfolio\nPopular searches\n"
    "Visa Entitlement Verification Online (VEVO)\n"
)


def _index(tmp_path):
    d = tmp_path / "snap"
    d.mkdir()
    for sid, country, body in (("good", "United Kingdom", GOOD_BODY),
                               ("shell", "Australia", SHELL_BODY)):
        (d / f"{sid}.md").write_text(
            f"---\nsource_id: {sid}\ntitle: \"{sid}\"\nurl: https://e.example/{sid}\n"
            f"organisation: \"Org\"\ncountry: \"{country}\"\nlanguage: en\n"
            f"fetched: 2026-12-01\n---\n\n{body}"
        )
    return build_index(d)


def test_navigation_shell_is_flagged_unusable(tmp_path):
    rows = {r["source_id"]: r for r in source_health(_index(tmp_path))}
    assert rows["good"]["status"] == "ok"
    assert rows["shell"]["status"] == "unusable"
    assert rows["shell"]["chrome_share"] > 0.75


def test_summary_counts_and_orders_worst_first(tmp_path):
    rows = source_health(_index(tmp_path))
    s = summary(rows)
    assert s["sources"] == 2 and s["ok"] == 1 and len(s["flagged"]) == 1
    assert rows[0]["source_id"] == "shell"
