from fintrust.genai.intake import extract_intake
from fintrust.genai.llm import DeterministicLLM
from fintrust.schemas import CaseRecord


def _case(text: str, allegation: str | None = None, **kw) -> CaseRecord:
    return CaseRecord(
        case_id="T-1", customer_id="CUST-1024", transaction_id="TXN-98765",
        complaint_text=text, allegation_type=allegation, **kw)


def test_extracts_unauthorized_with_amount_and_location():
    out = extract_intake(
        _case("I did not make this ₹45,000 online card payment to QuickMart. "
              "I was in Bengaluru."),
        DeterministicLLM())
    assert out.allegation_category == "unauthorized"
    assert out.facts["claimed_amount"] == 45000
    assert out.facts["customer_claimed_location"] == "Bengaluru"
    assert out.facts["customer_denies_transaction"] is True
    assert out.unknown_fields == []


def test_extracts_duplicate():
    out = extract_intake(
        _case("I was charged twice for the same ₹3,250 transfer."),
        DeterministicLLM())
    assert out.allegation_category == "duplicate"


def test_declared_type_wins_and_mismatch_is_flagged():
    out = extract_intake(
        _case("I was charged twice for the same ₹3,250 transfer.",
              allegation="unauthorized"),
        DeterministicLLM())
    assert out.allegation_category == "unauthorized"
    # declared type wins; the text-vs-form mismatch is recorded
    assert "allegation_mismatch_with_form_value" in out.validation_flags


def test_missing_fields_reported_as_unknown_not_guessed():
    out = extract_intake(
        _case("Something is wrong with my account."), DeterministicLLM())
    assert "claimed_amount" in out.unknown_fields
    assert "customer_claimed_location" in out.unknown_fields


def test_customer_location_wins_over_transaction_city():
    # Transaction city is mentioned first; the customer's own location must
    # still be extracted correctly or the location_mismatch signal is lost.
    out = extract_intake(
        _case("The transaction happened in Mumbai but I was in Bengaluru "
              "and I did not make this payment."),
        DeterministicLLM())
    assert out.facts["customer_claimed_location"] == "Bengaluru"


def test_customer_location_first_position_also_works():
    out = extract_intake(
        _case("I was in Bengaluru the whole evening but the charge "
              "happened in Mumbai. I did not make it."),
        DeterministicLLM())
    assert out.facts["customer_claimed_location"] == "Bengaluru"
