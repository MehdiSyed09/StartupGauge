"""House style, question splitting, library questions, section references in questions."""
import pytest
from app.agents.library import is_about_library
from app.agents.lookup import asked_section
from app.agents.wording import clean_output, evidence_spans
from app.retrieval.authority import kind_of, year_of
from app.retrieval.multiquery import split_question


def test_house_style():
    assert clean_output("A \u2014 B \U0001F600 [1, 2] \u30103\u2020L1\u3011") == "A, B  [1][2] [3]"


@pytest.mark.parametrize("q, no", [("What does section 21 of the Companies Act say?", "21"), ("Explain sec. 37A of the Sales Tax Act", "37A"),
                                   ("What is Section 8?", "8"), ("Which section covers penalties?", None), ("How do I register?", None)])
def test_asked_section(q, no):
    assert asked_section(q) == no


@pytest.mark.parametrize("q, yes", [("Which documents do you have about tax?", True), ("What laws do you cover?", True),
                                    ("What documents do I need to register a company?", False), ("Which laws apply to my startup?", False),
                                    ("List the documents SECP needs", False)])
def test_library_questions(q, yes):
    assert is_about_library(q) is yes


def test_two_questions_are_split_and_follow_ups_are_not():
    assert len(split_question("How do I register a company, and what is the sales tax rate on goods?")) == 2
    assert len(split_question("When is the first annual meeting, and when after that?")) == 1


def test_source_kinds_and_years():
    assert kind_of("Companies Act, 2017") == "law" and year_of("Companies Act, 2017") is None
    assert year_of("Pakistan Startup Ecosystem Report 2019 (i2i and World Bank)") == 2019


def test_evidence_span_points_at_the_sentence():
    text = "The board shall meet. A company shall notify the registrar within thirty days of incorporation. Fees apply."
    (a, b), = evidence_spans(text, ["You must notify the registrar within thirty days of incorporation"])
    assert text[a:b].startswith("A company shall notify")


def test_a_us_guide_is_marked_as_one():
    from app.retrieval.authority import label_of
    assert label_of("SBA Business Guide: Manage Your Business (marketing, sales, finances)").startswith("US guide")
    assert label_of("Companies Act, 2017", "legal") == "Law or regulation"
