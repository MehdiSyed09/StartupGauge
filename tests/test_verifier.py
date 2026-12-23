"""The fact check, without the AI models: numbers, tables, withholding."""
import pytest
from app.agents import verifier as v
from app.agents.calculator import fill_in

SOURCE = [{"title": "Income Tax Ordinance, 2001", "section": "Division II", "text": "The rate of tax for a small company shall be 20 percent.", "domain": "tax"}]


@pytest.fixture(autouse=True)
def no_model(monkeypatch):
    monkeypatch.setattr(v.models, "rerank_scores", lambda q, texts: [5.0] * len(texts))


def test_numbers_in_words_and_digits():
    assert v.numbers_in("within thirty days, Rs. 5,000 or 2 million") == {"30", "5000", "2000000"}


def test_a_wrong_number_is_caught_and_withheld():
    text = "A small company pays 20 percent [1]. It must file within 45 days [1]."
    ver = v.verify_local(text, SOURCE)
    assert not ver["numbers_ok"]
    left, removed = v.withhold_wrong_numbers(text, ver)
    assert left == "A small company pays 20 percent [1]." and len(removed) == 1


def test_a_sum_counts_only_when_its_inputs_are_known():
    asked = "How much tax on a profit of Rs 2,000,000?"
    text, sums = fill_in("On your profit you pay Rs {{2000000 * 20%}} [1].")
    assert v.verify_local(text, SOURCE, asked, sums=sums)["numbers_ok"]
    text, sums = fill_in("On your profit you pay Rs {{2000000 * 29%}} [1].")
    assert not v.verify_local(text, SOURCE, asked, sums=sums)["numbers_ok"]


def test_a_table_row_with_a_wrong_number_goes_as_a_whole():
    text = "Rates differ by company size here [1].\n\n| Company | Rate of tax |\n|---|---|\n| A small company | pays 20 percent [1] |\n| A large company | pays 77 percent [1] |"
    left, removed = v.withhold_wrong_numbers(text, v.verify_local(text, SOURCE))
    assert "20 percent" in left and "77" not in left and "|---|---|" in left and len(removed) == 1


def test_an_answer_that_only_says_what_is_missing_is_no_answer():
    from app.agents.drafting import says_nothing
    assert says_nothing("The documents do not contain rules on selling software abroad. The text covers services, but does not specifically address it [1].")
    assert not says_nothing("The documents do not state the yearly total. Exports were USD 286 million in the first month [1].")
