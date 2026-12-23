"""The confidence score: weak evidence, unsupported sentences and wrong numbers must each lower it."""
from app.agents import result

GOOD = [{"rerank": 6.0, "dense_sim": 0.9, "bm25_rank": 1}, {"rerank": 4.0, "dense_sim": 0.88, "bm25_rank": 2}]
WEAK = [{"rerank": -4.0, "dense_sim": 0.8, "bm25_rank": None}]
CHECKED = {"support_ratio": 1.0, "citation_coverage": 1.0, "numbers_ok": True}


def test_strong_evidence_beats_weak_evidence():
    assert result.evidence_strength(GOOD) > 0.7 > 0.4 > result.evidence_strength(WEAK)


def test_no_passages_means_no_confidence():
    assert result.evidence_strength([]) < 0.1


def test_unsupported_sentences_lower_it():
    half = {**CHECKED, "support_ratio": 0.5}
    assert result.confidence(GOOD, half, False) < result.confidence(GOOD, CHECKED, False)


def test_a_wrong_number_caps_it():
    assert result.confidence(GOOD, {**CHECKED, "numbers_ok": False}, False) <= 0.45


def test_a_section_the_question_named_is_certain_evidence():
    assert result.evidence_strength([{"rerank": 6.0, "looked_up": True}]) > 0.9


def test_works_without_the_calibration_file(monkeypatch):
    monkeypatch.setattr(result, "_calibration", lambda: None)
    assert result.evidence_strength(GOOD) > result.evidence_strength(WEAK)
