# Assistant quality audit

## Root causes and changes

- The API replayed three recent messages to reconstruct the search. Facts and failed lookups could displace the original query, rating threshold, exact scores, and pending clarification. The browser now returns the latest resolved search, contextual card IDs, and shown venue identities from the API. Informational replies leave the search intact.
- Alternatives excluded evaluation IDs from recent turns. The new path excludes physical venue identities before ranking or limiting results. A sibling evaluation cannot reintroduce a shown venue when the original evaluation is deleted. Exhaustion preserves the active filters.
- Exact names could reach category parsing first, and partial lookup missed unique interior tokens. Lookup now prefers an exact public identity, then a unique contiguous token match, then a unique one-edit match. Ties ask for clarification.
- Category and district exclusions use catalogue values and the same SQL eligibility predicates as structured and semantic retrieval. Explicitly selecting an excluded value replaces that exclusion. Unsupported negative review criteria ask for a positive criterion to avoid treating similarity as proof of absence.
- Category browsing, district and rating filters, and venue facts use live public data. The assistant reads addresses and scores directly and requires a public review for cleanliness. Semantic search handles subjective criteria. The existing pgvector model, fingerprint, and live-evidence checks still apply, and the backend validates any model-generated plan before rendering a reply.

- Unrecognized phrasing previously fell through to semantic search and could reset active constraints. Clear catalogue requests still go straight to SQL. Unresolved turns in the browser chat can now call the existing hosted LLM for one bounded, validated intent. It returns an action and requested edits, while the backend resolves public venue names, validates catalogue values and numeric filters, and returns evidence. If hosted interpretation fails or returns an invalid plan, the assistant asks for clarification and keeps the active search. Exact published names and explicit rating validation run before hosted interpretation. Model edits cannot override filters explicitly resolved from the current turn.
- Active search constraints carry forward when a turn omits an edit. The last successful recommendation has its own snapshot, so an exhausted alternative or unanswered fact cannot erase the basis for an explanation.
- The qualitative score tests previously ran two overlapping HTTP matrices. One shared parameterized test now covers representative language variants, public eligibility, the score boundary, metadata cards, and zero provider calls. Separate tests still cover ambiguity, state transitions, stale reviews, failure handling, and malformed provider replies.

## Local published-catalogue evaluation

The HTTP audit copied all 11 published venues across seven categories from local development into disposable PostgreSQL with pgvector. It used the actual public fields and short reviews. There were no additional visit reviews in that snapshot. The source database was queried read-only.

| Check | Passed |
| --- | ---: |
| Public short-review fixture checks | 11 / 11 |
| Exact venue names | 11 / 11 |
| Unique partial names and a typo | 9 / 9 |
| Category coverage | 7 / 7 |
| Price, place, rating, and exclusion queries | 5 / 5 |
| Verified price, taste, atmosphere, and location scores | 44 / 44 |
| Verified district, address, and overall rating | 33 / 33 |
| Cleanliness answers backed by a review or an abstention | 11 / 11 |
| Alternatives after a name lookup | 1 / 1 |
| Multi-turn retention, missing facts, filter removal, and exhaustion | 10 / 10 |
| No embedding calls for deterministic scenarios | 1 / 1 |
| Three labelled semantic queries and their source excerpts | 6 / 6 |
| No unsupported valet claim | 1 / 1 |
| User-correctable invalid ratings | 3 / 3 |
| Venue results for recorded intent conversations | 9 / 9 |
| Response text for recorded intent conversations | 6 / 6 |
| **Total** | **168 / 168** |

| Query | Response recorded from the HTTP endpoint |
| --- | --- |
| `Beşiktaş'ta fiyatı 3 olan pizza öner` | “Senin için fiyat puanı 3 olan bir pizzacı buldum” with Pizza Krema Akaretler. |
| `Şişli hariç hamburger göster` | “Senin için birkaç hamburgerci buldum” with Barto’s Burger Place and Zula. |
| `En az 5,5 puan pizza` | HTTP 422 with “Genel puanı 1 ile 5 arasında belirtir misin? Örneğin 4 veya 4,5.” |
| `Bunların haricinde aynı ayarda ne çıkar?` after a pizza with Bakırköy excluded | “Bu ölçütlerle gösterebileceğim başka bir mekan kalmadı.” The following explanation still returned Pizza Krema Akaretler and its verified category, district and rating. |
| `Masadan kalkınca iki kişilik hesap kaç lira olur?` | “Bu bilgiyi yayınlanmış mekan verilerinden doğrulayamıyorum.” |
| `Böreğin yanında sos da olsa güzel olur, Beşiktaş tarafı` | ÇiÇi Beşiktaş, with an excerpt present in its published review. |

The last three rows used recorded intent plans through the production completion adapter. The semantic checks used real pgvector retrieval with mocked labelled vectors. They verified filter enforcement, excerpt membership, ranking against those labels, and the unsupported-criterion fallback. Hosted Cloudflare credentials and endpoint settings were absent in the available environment, so live intent accuracy, latency, and embedding recall remain unverified.

The prior local index audit found 13 indexed chunks with matching source fingerprints and excerpts still present in the live text. The current audit did not measure production index freshness or queue delay.

## Release readiness

The local catalogue and targeted integration coverage support staging. Production validation still needs a smoke test with the deployed catalogue, Cloudflare model, and index. History-only clients keep the three-turn deterministic path. Browser state lasts for the current chat. Alternatives stop at the 500-identity limit. Hosted interpretation has a five-second budget and a bounded catalogue vocabulary. Name lookup scans the public catalogue. The application can report price scores, while current menu prices and other unrecorded facts require evidence the catalogue lacks.
