# Retrieval-first assistant

Branch `feat/assistant-retrieval-first`, based on `38ee998`. The backend keeps the existing chat contract, published catalogue, PostgreSQL/pgvector index, hosted providers and Redis limits.

## Routing and evidence

1. Resolve venue identities, filters and references before calling a provider. Named score questions use public records and the requested score dimensions. Address terms below district level are matched against public address tokens within the existing SQL scope. A named neighbourhood is resolved again from the saved query on later turns. This checks the address text and cannot establish walking distance.
2. Explicit review requests can return a verbatim sentence from a unique eligible venue. The bounded text lookup considers Turkish inflections and adjacent terms. A partial match supports a quotation only. When no such passage is found, eligible review requests can use the original wording for hosted embedding search. The existing model, fingerprint, visibility, filter, distance and runner-up checks still apply.
3. A clear retrieval result can be returned without hosted intent classification. Responses quote the published evidence and disclose that additional criteria remain unverified. The assistant still uses hosted intent for ambiguous requests and refinements. An unchanged query and scope are not embedded twice. A tied or weak result cannot turn into an unrestricted recommendation after intent failure. Unsupported facts, including allergen guarantees and live opening status, require verified sources.
4. The application enables INFO on the assistant and hosted HTTP logger namespaces, with a stream handler when none exists. Uvicorn access logging remains separate. Diagnostics record durations, candidate counts, outcomes and failure types. No prompt, review text, API credential or provider response body is added to logs.

## Verification

The comparison used disposable PostgreSQL with pgvector, Redis and the existing FastAPI HTTP test harness. Both revisions used the frozen seven-venue catalogue. The ten-turn replay used the published addresses from the public review endpoints, matched to the saved venue names and review text. The linked turns reused the returned conversation objects. The test process disabled hosted embeddings and raised an immediate timeout for intent calls. It did not run a local AI model.

| Fixed dataset | Main | Candidate |
|---|---:|---:|
| Original 50, existing scorer | 50/50 | 50/50 |
| Earlier independent 15, written criteria | 15/15 | 15/15 |
| Latest independent 10, written criteria | 3/10 | 10/10 |

The 50 original verdicts, HTTP statuses and venue IDs matched. On the 15 turns, only the missing-pair clarification changed wording. The new ten-turn run returned eight factual answers with supporting public records and two explicit abstentions. The base passed only the three missing-reference turns. The separately observed production score of 4/10 on the same ten prompts included an appropriate opening-status abstention. The production and simulated results measure different conditions.

| Latest turn | Candidate evidence |
|---|---|
| 01–03 | Barto's Burger Place, published meat-flavour excerpt, atmosphere 4.5/5 and the same venue's full public address |
| 04 | Coq Rôti, “Porsiyon olarak da gayet doyurucuydu.” |
| 05 | Coffeetopia, the published sentence mentioning coffee on the ferry |
| 06–07 | Bronzo Pizza versus Pizza Krema, taste 5 vs 3, price 4 vs 2.5, atmosphere tied at 4 |
| 08 | ÇiÇi Beşiktaş, the reviewer's explicit preference for the vegetable filling |
| 09–10 | Unverified opening status and allergen information, no invented facts |

The assistant contract, hosted RAG, rate-limit, semantic-search and health suites passed **494 tests**. Provider-boundary fixtures tested query order, exclusions, competing matches and failed intent calls. A separate check loaded Uvicorn's default logging configuration, imported the app, and confirmed that both an app diagnostic and an HTTP access line were emitted with the original access handlers intact.

```bash
python -m pytest -q tests/test_hosted_rag.py tests/test_assistant_contract.py tests/test_assistant_rate_limit.py tests/test_semantic_search.py tests/test_health.py
python -m evaluation.local - --intent-timeout
python -m evaluation.independent - --intent-timeout
```

Use the isolated database setup in [evaluation README](README.md), with PostgreSQL tests enabled and a disposable Redis instance. The latest ten prompts and scoring criteria are in the independent production report supplied alongside the main checkout. The ten-turn comparison used a temporary harness with the same fixture and live public addresses.

## Limits and release verification

The branch has no live provider measurements. The controlled results establish behavior on these datasets under failure, not a general accuracy estimate. Semantic similarity does not establish entailment. Literal retrieval is bounded to 100 current public sources and may miss inflections, paraphrases or later reviews. Address matching is lexical and can miss multiword or ambiguous locations. The extra lookup may cost an embedding request before intent refinement. Explicit source matches avoid that request. Actual latency, cost and provider availability require an authorized hosted run. Recheck live logs and use fresh Turkish holdouts after approval.

## CV and ATS terminology

**CV wording** — Implemented retrieval-first hybrid RAG for a Turkish venue assistant using Python, FastAPI, PostgreSQL and pgvector. Improved task success from 3/10 to 10/10 on a fixed ten-turn evaluation with hosted providers unavailable, while retaining 65/65 on two earlier regression sets. Verified evidence scope and privacy-safe diagnostics with 494 passing tests.

**Project stack** — Python, FastAPI, REST API, PostgreSQL, Supabase, pgvector, cosine similarity search, retrieval-augmented generation (RAG), semantic retrieval, Cloudflare Workers AI, BGE-M3 embeddings, hosted LLMs, structured intent classification, multi-turn conversation state, Redis rate limiting, Uvicorn, Render, pytest, integration testing, evidence grounding and failure injection. Provider names describe the documented production stack. The tests used controlled provider failures and fixtures.
