# Tadimetre assistant evaluation

> This page and the reports beside it describe earlier versions of the assistant. `local.py`, `independent.py` and `run-hosted.ps1` were removed with the code they tested, so only the `--live` command below still works. The current evaluation is in [v2](v2/README.md).

The benchmark uses seven published evaluations from the [public catalogue](https://tadimetre-backend.onrender.com/api/v1/places?limit=100). The application baseline was main at d5f5752. The production API does not expose a build ID. The live run used the public chat endpoint, and the local comparison used the Git revision above and the uncommitted branch. No production data was written.

## Expected outcomes

Frozen before the assistant edits

- `cases.txt` contains 50 Turkish turns. The columns are group, message, ordered venue IDs (or `-` for no cards), optional checks and optional parent turn number. Each turn starts a new conversation unless it names a parent. The runner passes that parent's returned conversation unchanged.
- `catalogue.json` captures names, districts, categories, ratings, sub-scores and published review text. No admin records or private reviews are used. The local fixture substitutes an address and visit date because neither is scored.
- `unseen.txt` contains 14 additional prompts, held apart from the production benchmark. These check wording variants, not statistical generalization.
- Checks require matching public metadata, ordered IDs, score or answer fragments, and review excerpts that occur verbatim in the source. A tilde requires a term in the excerpt. An ampersand joins checks. `!price` requires a price limitation, `!partial` permits only a disclosed category fallback with empty snippets, and `!missing` and `!unsupported` require specific abstentions.
- These are behavioral checks. They do not score fluency or establish that an entire subjective request is supported. In particular, a quiet-location excerpt does not establish dinner service. The original comparison of prices passed the no-fabrication check but incorrectly searched for an alternative. That issue is documented separately.

The public run verified catalogue equality before sending queries. The initial and final SHA-256 digests matched.

- cases.txt `d3b43f97e12b089c11b97a0e33a7f5414eafa9fcc11ab5ef526e866be58e3d4d`
- catalogue.json `dafe69498b4313f53f855cacb12d726412072f582761a86b198c2b0dd47b7389`

## Results

| Condition | Before | After |
|---|---:|---:|
| Live production, public API | 38/50 (76%) | Pending release |
| Local, no provider, common measurable turns | 35/39 (89.7%) | 39/39 (100%) |
| Local, simulated intent timeout, common measurable turns | 35/49 (71.4%) | 49/49 (100%) |
| Local, simulated intent timeout, all 50 turns | 35 pass, 14 fail, 1 unavailable | 50 pass |
| Unseen, simulated intent timeout, common measurable turns | 0/12 | 11/12 |
| Unseen, simulated intent timeout, all 14 turns | 0 pass, 12 fail, 2 unavailable | 13 pass, 1 fail |

The two local modes use the same PostgreSQL fixture and HTTP contract. One disables generation, the other makes hosted HTTP calls raise TimeoutError. Neither produces synthetic embeddings or model answers. Cases requiring an unavailable embedding are recorded as `requires_hosted`. The common denominator excludes such cases on either side. The local timeout score cannot be used as a hosted accuracy estimate.

The live run returned HTTP 200 for all 50 turns. Statuses were 31 retrieval-only, 12 insufficient-evidence, 6 no-match and 1 success. The 12 failures included five review searches (41, 43–46), three rankings (13, 14, 20), two partial comparisons (30, 32), one score follow-up (35) and one unsupported opening-hours question (49). Five review misses and the hours miss took 5.14–5.16 seconds, consistent with the intent deadline. The API does not reveal the underlying provider error.

- 13 now ranks Barto's Burger Place first by overall rating (4.5/5).
- 30 resolves both names and compares the published score fields. 34 tells users that menu prices are unavailable and both price scores are 3.5/5. 35 selects Barto's by taste score (4.5/5).
- 41 now quotes “Mekan Beşiktaş’ın üst tarafında, sakin bir yerde kalıyor.” and explicitly leaves other criteria unverified. 46 offers only a category alternative. 48 does not broaden an unavailable location.
- Unseen case 12, “Huzurlu bir ortamda akşam yemeği”, still asks for clarification during an outage. The literal fallback does not infer synonyms. This needs a real hosted run.

`baseline.jsonl` records live responses. `local-before.jsonl`, `local-after.jsonl`, `timeout-before.jsonl` and `timeout-after.jsonl` contain paired results. The unseen files use the same names with an `unseen-` prefix. Every record includes the question, expectation, HTTP status, latency, verdict and full response.

## Reproduction

From the worktree root, run the public production benchmark with Python 3.11 or later. It uses the public endpoint only, checks for catalogue drift and spaces requests at least 6.5 seconds apart. Use a new output path.

```powershell
python -B backend/evaluation/evaluate.py --live backend/evaluation/live-rerun.jsonl
```

For the undeployed branch, supply the existing Render RAG_HOSTED_* settings in the PowerShell process through a secure environment. Do not paste credentials into the repository. Docker Desktop must be running. This command uses a disposable pgvector database, the real hosted embedding and LLM endpoints, and the normal assistant API. It builds the index in a transaction that rolls back. It does not use production database credentials.

```powershell
.\backend\evaluation\run-hosted.ps1
```

To reproduce the local controlled comparison, use an empty migrated PostgreSQL container with alias `tadimetre-quality-db` on an isolated Docker network and the backend development image. Run from the backend directory in the container, with the same fixture directory mounted against each version. Use the evaluation files from this branch for the d5f5752 run as well.

```bash
python -m evaluation.local - --intent-timeout
python -m evaluation.local - --intent-timeout --cases unseen.txt
python -m evaluation.local -
```

The command writes JSONL to stdout and counts to stderr. Local hosted evaluation was not run because no Cloudflare credentials were available. The hosted rerun script was syntax-checked only.
