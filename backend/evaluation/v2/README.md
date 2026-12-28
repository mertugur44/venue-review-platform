# Hosted assistant evaluation

`development.json` guides prompt changes. `holdout.json` was frozen before the assistant was rewritten and is run once per candidate. If a holdout failure leads to a change, the set becomes development data and a new holdout is needed. Both sets were written by the author of the new assistant, so they are unseen by the model and the prompt, not independent of the author. `owner.json` (untracked) holds questions the venue owner writes in the same format.

SHA-256 before implementation

- development.json `bc1699a4948df4a60b5147e797c41ae9d136cd5ce0fe8e902d6eb7ed5920797a`
- holdout.json `372a4c290da72bb5eec173fc3e073ccadb90e3ef92791cdce5d452462c983ee2`

`run.ps1` builds the backend, starts a disposable PostgreSQL container and sends every question through the chat API to the real hosted model. There is no simulated mode. The published fixture is in `catalogue.json`. Provider errors count as failures.

```powershell
.\run.ps1 -Cases development
.\run.ps1 -Cases holdout -Repeat 2
.\run.ps1 -Cases holdout -Label baseline -Backend <d582d48 worktree>\backend -Embeddings -Workers 1 -Pause 2 -MaxTokens 256
```

## Results, 27 December 2026

Real `@cf/qwen/qwen3.8-27b`, low reasoning effort, `json_object`, 1,024 completion tokens, seven published venues, three parallel conversations.

| Set | Passed | HTTP errors | Median | P95 | Longest |
|---|---|---|---|---|---|
| Development, one run | 24/24 | 0 | 4.6 s | 10.4 s | 12.2 s |
| Holdout, two runs of the same 24 questions | 48/48 | 0 | 5.5 s | 12.9 s | 27.0 s |

No assistant code or prompt changed between the two sets. The longest holdout completion used 589 tokens, so a 256-token limit would cut off some plans. Twenty-four questions on seven venues are a small sample.

A back-to-back run of d582d48 passed 4/24, but that figure is not a fair baseline. After a timeout the old version still held its only model slot for a moment, so the next question could fail without reaching the model. Use `-Pause` to repeat it. The paced production evaluation of that version passed 8/20.

The holdout answers led to no change in the code or prompt, so the same holdout can still validate another model. Choose new questions after any change to the prompt.

## Comparing models on the free allowance

The Workers Free plan gives 10,000 Neurons a day. Cloudflare documents a reset at 00:00 UTC, but on 28 December 2026 this account still got error 4006 at 01:01 UTC while its dashboard showed 0. Others [report the same](https://github.com/cloudflare/cloudflare-docs/issues/34137), so the runner counts a rolling 24 hours plus a margin. `compare-models.ps1` works in stages: `screen`, `complete`, then `validate` for the chosen model. The runner estimates Neurons from the reported token counts, keeps a record in `results/neurons.txt`, and stops before `-Limit` (8,500 by default). Pass the real use of the last 24 hours with `-Used` when it is higher. The live site may share the same allowance.

### Screening, 28 and 29 December 2026

Eight development questions, one run each, three parallel conversations. A model needs at most one failure to go on. Times include the whole chat request from the test computer, not from Render. Neurons are estimates from the reported token counts and the published prices.

| Model | Thinking | Passed | Median | Longest | Neurons per message | Messages per 10,000 Neurons |
|---|---|---|---|---|---|---|
| Qwen 3.8 27B | low | 8/8 | 4.8 s | 7.5 s | about 204 at most | at least 49 |
| Qwen 3.8 27B | off | 8/8 | 1.9 s | 2.6 s | 145 | 69 |
| Gemma 4 26B | on, 2,048 tokens | 8/8 | 16.2 s | 27.3 s | 49 | 203 |
| Gemma 4 26B | off | 6/8 | 1.0 s | 2.6 s | 29 | 345 |
| GLM 4.7 Flash | off | 3/8 | 1.2 s | 5.5 s | 23 | 444 |

The Qwen low row takes the same eight questions from the development run of 27 December. Its Neurons are an upper bound: the dashboard total for that day, 14,710, divided by the 72 messages it answered, although the total also covers a run of the old version. Every failure was a wrong plan from the model. With thinking off, Qwen gave the same eight answers as with low effort, word for word.

### Holdout with thinking off, 29 December 2026

Qwen 3.8 27B with thinking off, one run of the 24 holdout questions, three parallel conversations. The limit set before the run was 23/24 with no invented facts and no excluded venue.

| Qwen 3.8 27B | Passed | HTTP errors | Median | P95 | Longest | Neurons per message |
|---|---|---|---|---|---|---|
| Thinking off, one run | 22/24, not accepted | 0 | 2.0 s | 16.7 s | 23.8 s | 145 |
| Low effort, two runs | 48/48 | 0 | 5.5 s | 12.9 s | 27.0 s | about 204 at most |

- h04: the user cannot cross to the European side. The plan listed Beşiktaş among the Asian districts, so a venue on the wrong side was offered. Low effort chose Kadıköy and Üsküdar in both runs.
- h05 follows h04 and asks which of "the two" has the better price score. Three venues had been shown, and the plan said the records do not hold the answer, although they do. The wrong list may have caused this. One run cannot show it.
- Two replies were slow: h06 (23.8 s) and h14 (16.7 s). Neither was a retry, a provider error or a long completion: there were 24 completions for 24 questions, and none used more than 93 tokens. Other questions finished in one to three seconds while h06 was waiting. That points to a delay at the provider, but the runner times the whole request, so it is not proven. Low effort had a similar case, 27.0 s against 4.9 s for the same question.

Requests on 28 and 29 December also carried an `x-session-affinity` header, meant to help prompt caching. Qwen reported no cached tokens, so the header was removed. The request now matches the one behind the 48/48 result.

**Decision: Qwen 3.8 27B with low effort.** It is the only configuration that met the limits on both sets. Its known costs are speed and about 49 messages a day on the free allowance.

Checks in `expect`: `ids` exact set of venue cards, `top` first card, `has` required text (`|` separates alternatives), `no` forbidden words, `abstain` no cards. A pass means these checks held. Read the replies as well, because fluency and relevance beyond them are not scored.

The files one level up belong to earlier versions. Their 100% results came from runs in which every model call was made to fail.
