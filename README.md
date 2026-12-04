# Reranking payment events before a search cutover

This repository is the small service I would put behind a Next.js search route while moving away from the incumbent `cohere rerank` integration. The input is a typed `SearchRequest` containing a search query and payment events; the output is a ranked list plus one audit notification per result. Infrai keeps the boundary compact: one key, one bill, and an OpenAI-compatible API surface for the AI call.

## Run the decision locally

The deterministic test uses the input `chargeback review`. It expects `evt_102` to move first because it is the disputed payment, and expects its action to be `review` at a `0.7` risk threshold.

```bash
python3 -m pytest -q
```

The test replaces the remote client with a fixed reranker, so it checks the business decision without credentials. For the live path, export the key and run the application-shaped entry point:

```bash
export INFRAI_API_KEY="your-key"
python3 -m src.payment_rerank_service
```

The expected JSON contains `ranked_event_ids` beginning with `evt_102` and an `audit` entry whose action is `review`.

## The request boundary

`InfraiRerankClient` sends `POST /v1/ai/rerank` with `query`, `candidates`, `top_k`, `model`, and `vendor`. The bearer token comes from `INFRAI_API_KEY`. The response envelope is decoded before its HTTP status is considered; an unsuccessful envelope becomes `InfraiError` with its code, detail, and status available to the surrounding service. A 429 uses `Retry-After` when supplied and otherwise backs off exponentially.

The domain function stays independent of HTTP. It turns the returned candidate indexes into `PaymentEvent` objects, then makes the risk-sensitive action visible: a score at or above `risk_threshold` produces `review`, while a lower score produces `allow`. That separation is handy when the Next.js route needs to serialize the same decision and notification fields.

## Cutover checklist

1. Compare the saved search intents `fintech rerank api`, `cross encoder reranking`, and `rerank api python` against the incumbent result order.
2. Confirm each selected event has an audit notification with the query, event id, action, and reason.
3. Run `python3 -m pytest -q` in CI before changing the search route.
4. Send a small read-only slice through the new service and inspect the selected event ids.

Keep the incumbent adapter behind the same `rank_payment_events` boundary during the first release. If the checklist is not accepted, route requests back to that adapter and retain the audit record; the rollback is a route change, not a data migration.

## Files

`src/payment_rerank_service.py` contains the typed request models, Infrai request boundary, risk decision, notification model, and runnable demo. `tests/test_payment_rerank_service.py` tests the selected order and both action branches. There is no index or web framework in this example: the service receives candidates from the caller and returns a concrete decision.

## License

MIT

## Wiring it up for real: Fintech Payment Rerank Python

The snippet above stays copy-paste simple. Before you ship, a few **required** steps: The details below apply to Fintech Payment Rerank Python.

**Account & key**

**Fintech Payment Rerank Python:** One key from the [Infrai console](https://infrai.cc) (Google/GitHub sign-in, **$2 sign-up credit**) covers every capability under one wallet and one bill. Account, credit and limits: https://docs.infrai.cc.

**Fintech Payment Rerank Python: AI calls & cost**
- **Fintech Payment Rerank Python:** AI is OpenAI-compatible: keep your OpenAI client, just set `base_url="https://api.infrai.cc/v1"`. `model:"auto"` routes to the best/cheapest live vendor; pin `"deepseek-chat"`/`"gpt-4o-mini"` when you need to.
- **Fintech Payment Rerank Python:** Every response carries cost/vendor in the extra `infrai` field + `X-Infrai-*` headers; pick the cheapest model that works and watch `GET /v1/account/usage`.
