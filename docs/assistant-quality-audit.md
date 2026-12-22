# Assistant quality audit

## Responsibilities

| Decision | Source and enforcement |
| --- | --- |
| Find a named venue | Public catalogue identity. Prefer normalized exact matches, then a unique partial match, then a unique one-edit match. Group matches by physical venue and ask for clarification on ties. |
| Browse, filter or find alternatives | SQL publication, district, category and evaluation score rules. Alternatives exclude previously shown physical venues from the supplied conversation window. |
| Answer a factual follow-up | Recheck the preceding cards against current public records. Report evaluation scores and district directly. Cleanliness requires an actual mention in a verified review. A price score does not give the menu price. |
| Retrieve subjective evidence | pgvector with the configured model, dimension, source fingerprint, live snippet membership and existing distance gates. |
| Generate a grounded reply | The model selects IDs and style from verified evidence. The backend validates the plan, rechecks evidence and renders the response. Hosted tools operate on the verified candidate set. Local llama.cpp uses a single plan call. |

## Findings

- A name could be split into a category and an unmatched fragment, so the partial metadata fallback returned a different venue in the same category. The published local title is **Pizza Krema Akaretler**.
- An alternative request treated “farklı” as a review attribute and lacked a rule to exclude already shown venues. The new scope excludes the full physical venue, including sibling evaluations.
- A short score question after a recommendation entered semantic retrieval, even when the requested score was already on the evaluation. It now reads the score for the shown public venue and preserves the conversation's structured preferences. The existing clarification path still interprets short score terms as preferences when a clarification is pending.
- Ingestion and search have separate verification steps. Backfill reconciles source snapshots, rechecks them before writing and isolates model identity. Search checks live fingerprints and content. The read-only local inventory found 11 published evaluations across seven categories and 13 indexed chunks. All 13 had embeddings, matching fingerprints and excerpts present in the live text. This confirms snapshot consistency. It does not measure queue delay or production freshness.

## Evaluation matrix

| Scenario | Expected behavior | Evidence |
| --- | --- | --- |
| Every published name | Exact physical venue, with a current public evaluation | 11 checks per mode |
| `pizza krema`, `krema`, `pizza kerma` | Match the unique Pizza Krema listing without a model | Local and hosted-mode API regression |
| Every published category, plus informal `kahve` and `burger` | Current public catalogue cards | Seven snapshot categories per mode plus alias regressions |
| `farklı pizza yemek istiyorum` | Alternative within the category, excluding the previously shown physical venue | One snapshot check per mode plus sibling-review regression |
| `fiyat`, `lezzet`, `ortam`, `konum` | Return the current evaluation score and preserve earlier filters | 44 snapshot checks per mode |
| `nerede` | Return the district recorded for the current venue | 11 snapshot checks per mode |
| `temizlik` or `Pizza Krema temiz mi?` | Quote a relevant public review when present, otherwise abstain | 11 snapshot checks per mode plus late-in-review regression |
| Change category, encounter an empty result, clear price, or exclude a category | Keep applicable filters and respect explicit changes | Existing two-mode API regressions |
| Named and contextual comparisons, dependent tools, stale reviews and injection | Verified candidates only, bounded calls and grounded fallback | Existing hosted, assistant and indexing regressions |

The snapshot matrix ran through the revised HTTP endpoint against isolated PostgreSQL and failed on any attempted provider call. The backend suite also exercised isolated Redis integration. All 172 checks passed across local and production configuration. The snapshot came from the local development database. Production inventory and Cloudflare inference were outside this verification.

## Actual local models

The cached YTÜ ModernBERT snapshot ran on CUDA over 13 chunks from the 11 local short reviews. The following is an unfiltered retrieval probe using the existing distance ceiling and venue margin. The HTTP path can also narrow scope through SQL.

| Query | Expected | Observed cosine distance / nearest-venue gap | Result |
| --- | --- | --- | --- |
| Vapura binmeden acımsı kahve alabileceğim yer | Coffeetopia | 0.3218 / 0.0443 | Correct |
| Yanında turşu gelen doyurucu pide | Hocapaşa Pidecisi | 0.4496 / 0.0567 | Correct |
| Salata sosu ile tavuk | Coq Rôti | 0.5215 / 0.0402 | Abstained at the distance gate |
| Sesten uzaklaşabileceğim börekçi | ÇiÇi Beşiktaş | 0.4409 / 0.0234 | Abstained at the margin |
| Relish turşulu burger | Zula | 0.4676 / 0.0022 | Abstained at the margin |
| Kedi götürebileceğim bir yer | No evidence | 0.4777 / 0.0037 | Abstained |
| Glutensiz pizza | No evidence | 0.5179 / 0.0341 | Abstained |
| Çocuk oyun alanı olan kafe | No evidence | 0.5060 / 0.0204 | Abstained |

The real Qwen llama.cpp provider returned the expected scoped ID on both supported generation probes. An adversarial prompt requesting an arbitrary ID returned only an allowed ID, although the model still proposed a suggestion. These probes exercised the planner with supplied evidence. Retrieval determines whether generation runs.

## Readiness

The deterministic paths are ready for staging. Keep production readiness on hold until the deployed catalogue and hosted model are checked with approved access, and semantic recall is evaluated on a larger labelled set. The local probe found the correct venue in 2 of 5 supported cases and abstained on 3 of 3 unsupported cases. This sample does not justify relaxing the thresholds. Name matching scans the small public catalogue and abstains on ambiguous matches. Alternatives can exclude only evaluations represented in the API's recent history window.
