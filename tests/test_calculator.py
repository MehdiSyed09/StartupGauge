"""Sums are worked out by the program, and nothing but a sum is accepted."""
import pytest
from app.agents.calculator import calculate, fill_in


@pytest.mark.parametrize("expression, result", [
    ("2000000 * 20%", "400,000"), ("2,000,000 * 20 / 100", "400,000"), ("(1200 + 300) / 7", "214.29"), ("100 - 250", "-150")])
def test_sums(expression, result):
    assert calculate(expression).result == result


@pytest.mark.parametrize("expression", ["__import__('os')", "9**9**9", "1/0", "2 +", "a * 3", "1e999", "10000000000 * 10000000000"])
def test_anything_else_is_refused(expression):
    with pytest.raises(ValueError):
        calculate(expression)


def test_fill_in_keeps_the_text():
    text, sums = fill_in("You pay Rs {{2000000 * 20%}} [1].")
    assert text == "You pay Rs 400,000 [1]." and sums[0].inputs == ["2000000", "20"]


def test_a_percentage_written_as_a_decimal_is_recognised():
    from app.agents.calculator import calculate
    from app.agents.verifier import _trusted_sums
    law = [{"text": "The rate of tax is 29 % of taxable income of 200,000", "title": "", "section": ""}]
    assert _trusted_sums([calculate("200000 * 0.29")], law, set()) == {"58000"}
    assert not _trusted_sums([calculate("200000 * 0.31")], law, set())


def test_the_same_sum_is_listed_once():
    text, sums = fill_in("The tax is {{2000000 * 20%}}. So you pay {{2000000*20%}}, and {{100 * 2}} more.")
    assert text == "The tax is 400,000. So you pay 400,000, and 200 more." and [c.result for c in sums] == ["400,000", "200"]
