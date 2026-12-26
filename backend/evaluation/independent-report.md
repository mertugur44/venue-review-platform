# Tadimetre hosted assistant reliability

Base 52792d4 (PR #62), branch fix/assistant-hosted-reliability. The public API was tested before changing the assistant. The candidate was tested in a disposable PostgreSQL/pgvector database. No production records were edited. The public endpoint does not expose a build identifier.

## Comparable results

| Dataset and condition | Passes | Generic clarification | HTTP 429 | Median | Mean | Range |
|---|---:|---:|---:|---:|---:|---:|
| Independent report, live | 3/15 | 12 | 11 initial | 5.107 s | 3.654 s | 0.079–5.246 s |
| Independent paced replay, live | 3/15 | 11 | 0 | 5.151 s | 4.024 s | 0.124–5.691 s |
| Independent, base with simulated timeout | 2/15 | 12 | 0 | 0.012 s | 0.015 s | 0.008–0.039 s |
| Independent, candidate with simulated timeout | 15/15 | 0 | 0 | 0.011 s | 0.013 s | 0.005–0.046 s |

The live replay used [the frozen prompts and expectations](independent.txt) via https://tadimetre.com/api/v1/assistant/chat. Each turn started fresh except 05, 06, 08 and 13, which used the exact state from 04, 05, 07 and 12 respectively. Starts were at least 6.5 seconds apart. The seven names and IDs matched on the site and all [catalogue fields](catalogue.json) matched the direct backend snapshot. All 15 replies were HTTP 200. Timing covers each full HTTP response and excludes pacing. The original report's first-attempt 429s were excluded from scored latency. The local runs raise TimeoutError immediately at the hosted HTTP boundary, so local latency cannot predict production latency.

The local improvement was 13 additional passes on the same 15 turns. Two passes in both local runs were appropriate requests for a missing referent. The candidate returned six factual replies with verifiable sources (6/6), three no-match replies, two requests for missing context, two explicit evidence gaps and two unsupported-action explanations. The live runs returned zero factual replies, so groundedness was undefined. Scoring used the independent criteria and manual inspection of actual replies, with programmatic checks of metadata, review substrings, ranking, exclusions, retained filters and price scores.

| Original regression set | Base | Candidate |
|---|---:|---:|
| 50 original turns, simulated timeout | 50/50 | 50/50 |
| 14 unseen turns, simulated timeout | 13/14 | 13/14 |

The original 49/50 live result measured a different distribution. The first 40 turns were catalogue, rating, lookup, comparison and follow-up cases with established deterministic routes. The original scorer checks ordered IDs, selected response fragments and evidence substrings. The independent set also requires explicit explanations for missing evidence, failed actions and exhausted searches. It exercises longer requests, more complicated comparisons and dependent turns. Neither score estimates general accuracy. The prior live miss on portion size returned the right venue without a supporting excerpt. The candidate now also attempts scoped literal review evidence when semantic retrieval produces no hits on a structured request. The unseen request for a peaceful setting still lacks a reliable literal match during a provider outage.

## Diagnosis

- **Rate limiting.** The assistant checks per-client and global quotas before invoking the service. Defaults are 10 per 60 seconds and 1,000 per day. Redis uses atomic fixed windows. A rejection returns 429 with Retry-After. The independent report recorded 11 rejected attempts followed by successful HTTP retries. The paced replay reproduced the same failures with zero rejections. Neither the live quota configuration nor the exact upstream source of the original 429s is established. Redis integration tests verified the application's behavior. Quotas and trusted proxy settings were left intact.
- **Hosted intent.** All 11 generic replies in the live replay took over five seconds. The application caps intent at min(configured timeout, 5 seconds). The immediate local timeout reproduced 11 identical clarifications plus one additional clarification on 04. A busy generation slot, provider exceptions, incomplete output, invalid plans and an explicit clarify action can converge on the same reply. The timing supports a deadline hypothesis. It cannot distinguish slow inference, network delay, a late valid plan or a provider failure. The 2.746-second no-match on 04 is consistent with a different route. No provider credentials or production logs were available. There is no direct evidence of a Cloudflare outage or of a provider-side 429.
- **Routing.** The service previously treated leftover conversational words as an unresolved review query even when category, district, exclusions and score were already complete. A known but empty category disappeared from the vocabulary. The hosted unmatched route returned no active search, leaving the subsequent alternative without its constraints. The ranking path selected only tied winners. The comparison parser handled names and one shared category but lacked independent category scopes. The rating guard mistook an inclusive lower bound and a rejection of price scores for unresolved thresholds. These defects were reproduced before the changes.
- **Evidence.** Explicit requests for a review mention can use published sentence matches. The follow-up rechecks the saved venue IDs, criteria and current reviews. Literal matches preserve the exact text and do not infer a positive sentiment. Missing evidence is disclosed. The normal hosted intent and semantic paths remain for subjective searches. The assistant now distinguishes bookings, current monetary amounts and price scores. Invalid numeric thresholds still fail validation before retrieval.
- **Diagnostics.** The new logs distinguish intent elapsed time, busy slot, invalid output, rejected plans, accepted actions, provider HTTP status and application throttling. They omit prompts, keys, provider bodies and client addresses. Inspect these events after an approved deployment to separate provider failures from classifications and local rate limits.

## Scored replay

Times in seconds. The last column describes the candidate's actual answer. The independent live replay passed 04, 05 and 08. The base timeout run passed 05 and 08.

| ID | Live | Base timeout | Candidate timeout | Candidate evidence |
|---|---:|---:|---:|---|
| 01 | 5.155 | .039 | .046 | Bronzo Pizza, Kadıköy, 4.5 |
| 02 | 5.152 | .012 | .014 | Barto's Burger Place, Üsküdar, outside Şişli |
| 03 | 5.151 | .012 | .011 | Bronzo 4.5, Barto's 4.5, Coffeetopia 4.0 |
| 04 | 2.746 | .022 | .010 | No pide venue, taste floor 4 retained |
| 05 | 5.166 | .020 | .009 | Asked which venue, no cards after 04 |
| 06 | 5.169 | .016 | .008 | Exhausted the same category and taste floor |
| 07 | .129 | .008 | .011 | No café meets 4.5, comparison shortfall |
| 08 | 5.133 | .012 | .006 | Requested two venues, no pair after 07 |
| 09 | 5.149 | .011 | .015 | Bronzo price score 4 leads Barto's 3.5 |
| 10 | 5.159 | .011 | .015 | No supporting thin-dough statement |
| 11 | 5.148 | .013 | .011 | No crowding statement, queue alone insufficient |
| 12 | 5.152 | .012 | .014 | Coffeetopia, “Kahvesi lezzetli, fiyatı da normaldi.” |
| 13 | 5.691 | .014 | .010 | Same venue and verbatim sentence |
| 14 | .140 | .008 | .005 | Booking unavailable, no reservation number |
| 15 | .124 | .008 | .005 | Current menu prices unavailable, no TL conversion |

## Reproduction and limits

[Live replay](independent-live.jsonl) · [Base timeout](independent-before.jsonl) · [Candidate timeout](independent-after.jsonl) · [Original 50](original-after.jsonl) · [Unseen 14](unseen-reliability-after.jsonl)

Use the disposable database setup in [README](README.md) from the backend directory. Mount the same evaluation directory for both versions.

```bash
python -m evaluation.independent - --intent-timeout
python -m evaluation.local - --intent-timeout
python -m evaluation.local - --intent-timeout --cases unseen.txt
```

The assistant contract, hosted RAG and rate-limit suites passed 469 tests with PostgreSQL and Redis. The controlled results establish recovery for these cases. They do not establish post-deployment accuracy or provider health. Literal matching is bounded to 100 current public sources and can miss paraphrases. The next release check is a paced replay on both sets with the production diagnostics available. Keep initial HTTP failures separate from scored replies and report the actual provider timings.
