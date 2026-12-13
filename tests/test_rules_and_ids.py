"""Deterministic rule tests: context-aware vague words (D3), modal policy (D4), requirement IDs (ID-01..05)."""
from reqcheck.checkers.requirement_ids import assign_ids, check_ids, split_source_id
from reqcheck.models import Requirement
from reqcheck.rules import classify_modal, find_vague_terms_in_context


# ---------------------------------------------------------------- D3 vague words
def test_numeric_context_exempts_maximum_and_realtime():
    assert find_vague_terms_in_context("The system shall support a maximum of 100 concurrent users.") == []
    assert find_vague_terms_in_context("The system shall refresh real-time prices every 5 seconds.") == []


def test_vague_words_still_flagged_without_numbers():
    assert "maximum" in find_vague_terms_in_context("The system shall support a maximum number of users.")
    assert "fast" in find_vague_terms_in_context("The system shall be fast.")          # never exempt
    assert "fast" in find_vague_terms_in_context("The system shall be fast for 100 users.")


# ---------------------------------------------------------------- D4 modal policy
def test_modal_policy():
    assert classify_modal("The system shall log in users.") == ["mandatory"]
    assert classify_modal("The system should export reports.") == ["recommended"]
    assert classify_modal("The system may send emails.") == ["optional"]
    assert classify_modal("The system will be hosted on a server.") == ["statement-of-fact"]
    assert classify_modal("Users log in.") == []


# ---------------------------------------------------------------- IDs
def mk(texts):
    reqs = [Requirement(id=f"R{i + 1}", text=t, block_id=f"B{i + 1}") for i, t in enumerate(texts)]
    assign_ids(reqs)
    return reqs


def rules(findings):
    return sorted({f.rule_id for f in findings})


def test_split_source_id_preserves_original():
    assert split_source_id("FR-3: The system shall x.") == ("FR-3", "The system shall x.")
    assert split_source_id("NFR_02 - The system shall y.")[0] == "NFR_02"
    assert split_source_id("The system shall z.")[0] == ""
    assert split_source_id("Section 4 describes the thing.")[0] == ""          # stop-prefix, not an ID


def test_original_ids_kept_and_generated_ids_labelled():
    reqs = mk(["FR-1: The system shall a.", "The system shall b."])
    assert (reqs[0].source_id, reqs[0].id_origin) == ("FR-1", "source")
    assert (reqs[1].source_id, reqs[1].id_origin) == ("GEN-1", "generated")


def test_clean_document_has_no_id_findings():
    reqs = mk([f"FR-{i}: The system shall do thing {i}." for i in range(1, 5)])
    assert check_ids(reqs) == []


def test_duplicate_ids_detected():
    reqs = mk(["FR-1: The system shall a.", "FR-2: The system shall b.", "fr-1: The system shall c."])
    assert "ID-01" in rules(check_ids(reqs))


def test_missing_id_detected_only_when_document_uses_ids():
    assert "ID-02" in rules(check_ids(mk(["FR-1: The system shall a.", "The system shall b."])))
    assert check_ids(mk(["The system shall a.", "The system shall b."])) == []     # no ID scheme at all


def test_inconsistent_format_detected():
    assert "ID-03" in rules(check_ids(mk(["FR-1: The system shall a.", "FR_2: The system shall b."])))


def test_numbering_gap_is_a_warning_not_a_failure():
    found = [f for f in check_ids(mk(["FR-1: The system shall a.", "FR-4: The system shall b."])) if f.rule_id == "ID-04"]
    assert found and all(f.status == "warning" for f in found)


def test_broken_cross_reference_detected_and_valid_reference_passes():
    bad = mk(["FR-1: The system shall a.", "FR-2: The system shall b, as required by FR-9."])
    assert "ID-05" in rules(check_ids(bad))
    ok = mk(["FR-1: The system shall a.", "FR-2: The system shall b, as required by FR-1."])
    assert "ID-05" not in rules(check_ids(ok))


def test_non_id_tokens_are_not_treated_as_references():
    reqs = mk(["FR-1: The system shall comply with ISO 29148 and use UTF-8 per RFC 2119."])
    assert "ID-05" not in rules(check_ids(reqs))
