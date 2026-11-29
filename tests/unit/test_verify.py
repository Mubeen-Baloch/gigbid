from rag.models import Evidence
from rag.verify import is_claim, verify

EV = [Evidence(item_id="cs:1", type="case_study", source="x", title="Fintech Q&A assistant",
               snippet="The team needed a RAG chatbot over 20,000 internal documents. The project cut latency by 40%.", score=1)]


def test_forward_looking_and_client_sentences_are_not_claims():
    assert not is_claim("You need a RAG chatbot for your team.")
    assert not is_claim("For the MVP, I would start with a short spike.")
    assert is_claim("I built a RAG chatbot over 20,000 internal documents [E1].")


def test_invented_numbers_and_employers_are_removed():
    r = verify("I built a RAG chatbot over 20,000 internal documents [E1]. It cut latency by 90%. "
               "I have 12 years at Google.", EV)
    assert r.unsupported_before == 2
    assert "90%" not in r.text_after and "Google" not in r.text_after and "20,000" in r.text_after
