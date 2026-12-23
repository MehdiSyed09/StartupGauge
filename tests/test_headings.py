from app.retrieval.headings import tidy

REPORT = "Pakistan Startup Ecosystem Report 2019"


def test_the_names_of_a_law_are_never_touched():
    name = "Section 29 - Terminal equipment and approval of the"
    assert tidy("Pakistan Telecommunication (Re-organization) Act, 1996", name) == name


def test_pieces_of_sentences_are_left_out():
    for piece in ("Board (PSEB) and will apply to the follo", "Another important aspect of taxation is", "For the purpose of this study, which",
                  "Section 8 - Providing any other relevant", "A deeper look into the growth patterns of countries", "Octek provides standalone, web, and"):
        assert tidy(REPORT, piece) == "", piece


def test_real_headings_stay():
    assert tidy(REPORT, "Executive Summary") == "Executive Summary"
    assert tidy("SBA Business Guide: Manage Your Business", "Close or sell your business", 1) == "Close or sell your business"
