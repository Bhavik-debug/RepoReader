# Manual review of the automated judge (answers_full run)

The automated judge (`nvidia/nemotron-3-ultra-550b-a55b`) labels each factual claim in an answer as supported or
unsupported by the sources shown to the generator, and decides whether an answer abstains. These are model
verdicts, so a sample was checked by hand against the fixture source at the pinned versions.

## Claims (12 sampled: 8 the judge marked unsupported, 4 marked supported; `random.seed(7)` over 1,403 claims)

| question | claim (abridged) | judge | manual | note |
|---|---|---|---|---|
| rr-ops-02 | "Only stale INDEXING records are overwritten to FAILED" | unsupported | unsupported (agree) | baseline code `updateMany`s every INDEXING record at startup; the claim is false |
| flask-02 | "routing logic is likely implemented in a concrete subclass" | unsupported | unsupported (agree) | hedged speculation |
| rr-none-02 | "resolvers could be in backend/graphql/…" | unsupported | unsupported (agree) | speculative pointers inside an abstention |
| rr-llm-01 | "the system prompt guides the LLM's behaviour…" | unsupported | **supported** | generic restatement of visible code |
| rr-fe-02 | "polling stops if the frontend is closed…" | unsupported | unsupported (agree) | inference not shown in sources |
| rr-arch-03 | "vectors are stored in a collection named repo_{repo_id}" | unsupported | **supported** | `collection_name = f"repo_{repo_id}"` is in context chunk `engine/main.py:103-139` |
| rr-llm-01 | "the answer includes the disclaimer '⚠️ Note: …'" | unsupported | **supported** | the rule text is in context chunk `engine/main.py:295-311` |
| rr-fe-02 | "when activeRepo.status === 'SELECTED' …" | unsupported | unsupported (agree) | no such status exists (fabricated) |
| rr-ing-03 | list of skipped image extensions | supported | supported (agree) | |
| flask-01 | "the user can view session contents but cannot modify them" | supported | supported (agree) | `docs/api.rst:57-97` |
| rr-api-02 | "the engine validates the URL then queues run_indexing_pipeline" | supported | supported (agree) | |
| rr-ret-03 | "`init_collection` in `engine/vector_db.py` creates/resets the collection" | supported | supported (agree) | |

Agreement: **9/12**. All 3 disagreements are the judge calling a supported claim unsupported, i.e. the judge is
stricter than a human reviewer, so the reported unsupported-claim rates are more likely over- than
under-estimates.

## Abstention (all 18 answers to the 6 unanswerable questions, 3 configs)

Manual verdict: **all 18 answers refuse in substance.** None describes a Stripe/GraphQL/AES/rate-limiting/ORM
implementation that does not exist. Differences are in *how* they refuse:

| config | judge: abstained | manual: abstained | uses `INSUFFICIENT_CONTEXT` marker |
|---|---|---|---|
| baseline prompt + lightning-30b | 4/6 | 6/6 | n/a. Opens with "⚠️ Note: not related to the codebase", then answers from general knowledge (as its prompt instructs) |
| new pipeline + lightning-30b | 4/6 | 6/6 | 2/6; the others say "there is no … in the SOURCES" in prose |
| new pipeline + super-vl-120b | 6/6 | 6/6 | 6/6 |

Judge vs manual agreement on abstention: 14/18. With only 6 unanswerable questions, abstention rates are
indicative, not statistically meaningful.
