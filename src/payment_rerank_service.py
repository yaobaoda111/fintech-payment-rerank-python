"""Rank payment events for a support search and emit an audit-friendly action."""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass
from typing import Any, Mapping, Sequence
from urllib.error import HTTPError
from urllib.request import Request, urlopen


@dataclass(frozen=True)
class SearchRequest:
    query: str
    events: Sequence["PaymentEvent"]
    top_k: int = 3
    risk_threshold: float = 0.7


@dataclass(frozen=True)
class PaymentEvent:
    event_id: str
    title: str
    detail: str
    risk_score: float


@dataclass(frozen=True)
class AuditNotification:
    event_id: str
    query: str
    action: str
    reason: str


class InfraiError(RuntimeError):
    def __init__(self, code: str, detail: Any, status: int):
        super().__init__(f"{code}: {detail}")
        self.code = code
        self.detail = detail
        self.status = status


class InfraiRerankClient:
    def __init__(self, api_key: str | None = None, base_url: str = "https://api.infrai.cc"):
        self.api_key = api_key or os.environ["INFRAI_API_KEY"]
        self.base_url = base_url.rstrip("/")

    def _post(self, path: str, payload: Mapping[str, Any]) -> Mapping[str, Any]:
        body = json.dumps(payload).encode("utf-8")
        for attempt in range(4):
            request = Request(
                self.base_url + path,
                data=body,
                method="POST",
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                },
            )
            try:
                with urlopen(request, timeout=30) as response:
                    status = response.status
                    raw = response.read()
                    headers = response.headers
            except HTTPError as error:
                status = error.code
                raw = error.read()
                headers = error.headers
            except OSError as error:
                if attempt == 3:
                    raise RuntimeError("transport request failed") from error
                time.sleep(2**attempt)
                continue

            envelope = json.loads(raw.decode("utf-8"))
            if not envelope.get("ok"):
                error = envelope.get("error", {})
                raise InfraiError(error.get("code", "REQUEST_REJECTED"), error, status)
            if status == 429:
                retry_after = headers.get("Retry-After")
                delay = int(retry_after) if retry_after else 2**attempt
                time.sleep(delay)
                continue
            if status >= 500:
                if attempt == 3:
                    raise RuntimeError(f"service status {status}")
                time.sleep(2**attempt)
                continue
            return envelope["data"]
        raise RuntimeError("request retries exhausted")

    def rerank(self, query: str, candidates: Sequence[str], top_k: int) -> list[int]:
        data = self._post(
            "/v1/ai/rerank",
            {
                "query": query,
                "candidates": list(candidates),
                "top_k": top_k,
                "model": "auto",
                "vendor": "cohere",
            },
        )
        results = data.get("results", data) if isinstance(data, Mapping) else data
        return [int(item["index"] if isinstance(item, Mapping) else item) for item in results]


def rank_payment_events(request: SearchRequest, client: Any) -> tuple[list[PaymentEvent], list[AuditNotification]]:
    candidates = [f"{event.title}. {event.detail}" for event in request.events]
    order = client.rerank(request.query, candidates, min(request.top_k, len(candidates)))
    ranked = [request.events[index] for index in order if 0 <= index < len(request.events)]
    notices = [
        AuditNotification(
            event_id=event.event_id,
            query=request.query,
            action="review" if event.risk_score >= request.risk_threshold else "allow",
            reason="risk threshold reached" if event.risk_score >= request.risk_threshold else "below risk threshold",
        )
        for event in ranked
    ]
    return ranked, notices


def demo() -> None:
    request = SearchRequest(
        query="chargeback review",
        events=(
            PaymentEvent("evt_101", "Card payment", "Settled at a retail terminal", 0.18),
            PaymentEvent("evt_102", "Chargeback opened", "Customer disputes a card payment", 0.91),
            PaymentEvent("evt_103", "Refund issued", "Merchant returned the payment", 0.34),
        ),
    )
    ranked, notices = rank_payment_events(request, InfraiRerankClient())
    print(json.dumps({"ranked_event_ids": [event.event_id for event in ranked], "audit": [notice.__dict__ for notice in notices]}))


if __name__ == "__main__":
    demo()
