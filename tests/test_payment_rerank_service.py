from src.payment_rerank_service import PaymentEvent, SearchRequest, rank_payment_events


class FixedReranker:
    def rerank(self, query, candidates, top_k):
        assert query == "chargeback review"
        assert candidates[1].startswith("Chargeback opened")
        return [1, 0]


def test_ranked_risky_event_gets_review_action():
    request = SearchRequest(
        "chargeback review",
        (
            PaymentEvent("evt_101", "Card payment", "Settled", 0.2),
            PaymentEvent("evt_102", "Chargeback opened", "Disputed", 0.91),
        ),
        risk_threshold=0.7,
    )

    ranked, notices = rank_payment_events(request, FixedReranker())

    assert [event.event_id for event in ranked] == ["evt_102", "evt_101"]
    assert notices[0].action == "review"
    assert notices[1].action == "allow"
