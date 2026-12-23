"""Section names: read from the text of a law, not fooled by footnotes, schedules or amendment notes."""
from app.retrieval.statutes import read_document, references, relabel

LAW = [
    "1. Short title and commencement.\u2014(1) This Act may be called the Example Act, 2020. (2) It shall come into force at once.",
    "2. Definitions.\u2014In this Act, unless there is anything repugnant in the subject, \"Authority\" means the Example Authority.",
    "3. Licence.\u2014(1) No person shall sell equipment without a licence. 1[3A. Exemptions.\u2014The Authority may exempt a class of equipment.] "
    "4. Substituted by the Finance Act, 2014. 5. Inserted by the Finance Act, 2015.",
    "4. Penalties.___(1) A person who contravenes section 3 shall be liable to a fine of ten thousand rupees.",
    "5. Appeals. A person aggrieved by an order may appeal within thirty days. Nothing here limits section 4.",
    "THE FIRST SCHEDULE (See section 3) Division II Rates of Fee for Companies The rate of fee shall be 5%. 1. Radio sets 2. Telephone sets",
]


def rows(texts=LAW):
    return [{"idx": i, "doc_id": "example_act_2020", "title": "Example Act, 2020", "page_start": i + 1, "page_end": i + 1, "text": t,
             "section": "old name", "header": ""} for i, t in enumerate(texts)]


def test_sections_are_found_in_order():
    assert [s.no for s in read_document(rows()).sections] == ["1", "2", "3", "3A", "4", "5", "First Schedule", "First Schedule, Division II"]


def test_amendment_footnotes_are_not_sections():
    assert not any("Substituted" in s.title or "Inserted" in s.title for s in read_document(rows()).sections)


def test_passage_is_named_after_the_section_that_fills_it():
    out = relabel("Example Act, 2020", rows())
    assert out[3]["section"] == "Section 4 - Penalties"
    assert "Section 3 - Licence" in out[2]["header"] and "Section 3A - Exemptions" in out[2]["header"]


def test_other_documents_keep_their_headings():
    assert relabel("Market report 2019", rows())[0]["section"] == "old name"


def test_references_leave_other_laws_out():
    assert references("as required by section 21 and section 22A, but not section 7 of the Companies Act") == ["21", "22A"]
