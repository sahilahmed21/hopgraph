# C1. LLM and embedding gateway

## Responsibility
Single exit to model providers. Implements SelfGraph's `LLMClient.generate(system, user, output)` and `Embedder.embed`, plus a plain `chat()` for the reader. Provides caching, backoff, a spend cap and token accounting.

## Owned state
- Response cache on disk, keyed by content.
- `llm_calls` ledger (table lives in the C5 results database, written by the gateway).

## Interface
```
generate(system, user, output: PydanticModel) -> output     # SelfGraph LLMClient
embed(texts: list[str]) -> list[vector]                      # SelfGraph Embedder
chat(system, user, params) -> text                           # reader
```
Errors: `BudgetExceeded`, `ProviderError(retriable)`, `SchemaError`.

## Decisions
1. **Content-addressed cache.** Key is `sha256(provider, model, system, user, schema, params)`.
   - Why: a rerun costs nothing and needs no keys, so judges can run `make eval`.
   - Trade-off: stale cache can hide a change, but the prompt is part of the key.
   - Rejected: no cache.
2. **REST clients only** (Azure OpenAI, Gemini). litellm is blocked by Windows Application Control (executed). Rejected: litellm.
3. **Backpressure.** Semaphore per provider. On 429 or 5xx, exponential backoff with jitter, honour `Retry-After`, bounded retries. An exhausted item is recorded as an error, never dropped.
4. **Spend cap.** Check estimated spend before each call; over the cap raise `BudgetExceeded` and stop cleanly. Written results stay valid.
5. **Temperature 0 for the reader.** SelfGraph passes no temperature to Gemini (`llm/base.py:63`), so extraction may vary between runs; the cache fixes it once recorded.
6. **Secrets** come from environment variables only. Never logged, never in the cache key, never committed. Employer credentials are not used.

## Failure handling
| Failure | Response |
|---|---|
| 429 storm | Lower semaphore, retry; after the limit record an error row |
| Invalid structured output | One retry with the validation error appended; then fail the item |
| Missing key | Fail at startup, name the variable, never print the value |
| Cache file corrupt | Treat as a miss, rewrite atomically (temp file + rename) |

## Acceptance test
Run 50 calls twice. Second run makes zero network calls. Ledger sums match provider usage.

## TBD
- Provider and model for extraction.
- Provider and model for the reader.
- Embedding model.
- Azure endpoint, deployment names, API version.
- Concurrency limits per provider.
- Spend cap in dollars.
- Whether an LLM judge is used.
