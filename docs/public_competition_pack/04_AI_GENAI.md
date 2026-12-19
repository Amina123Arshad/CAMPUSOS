# AI and GenAI Architecture

## Local retrieval

The public campus assistant uses local TF-IDF retrieval over controlled,
fictional Markdown policy documents:

1. Read supported UTF-8 policy documents.
2. Normalize and chunk the text.
3. Store document and chunk records in SQLite.
4. Fit a local word and character TF-IDF index at startup.
5. Retrieve bounded chunks above a configured relevance threshold.
6. Report evidence strength and source metadata.
7. Abstain when evidence is insufficient.

The policy corpus is fictional demonstration material. It must not be
presented as official COMSATS policy or real university procedure.

## Evidence and abstention

Evidence strength is a retrieval-rule category, not a calibrated probability.
The assistant does not fabricate a policy answer when no chunk passes the
relevance threshold. It returns a stable insufficient-evidence response and
does not claim a source that was not retrieved.

## Optional Gemini

Gemini is disabled by default. It is used only when:

- `AI_PROVIDER=gemini`.
- A valid API key is configured.
- A model name is configured.

Gemini receives a bounded question/evidence payload and a strict prompt.
Responses are structurally validated and citations are restricted to retrieved
chunk IDs. Malformed or unsafe output falls back to a deterministic local
answer.

**Live Gemini operation has not been verified.** The repository does not claim
a live API call, paid-key behavior, external model accuracy, or formal
semantic correctness.

## Deterministic advisory features

Application summaries, reviewer assistance, and management insights are
deterministic and local:

- Application summaries are generated only from authorized stored fields and
  status history.
- Reviewer assistance is advisory and does not make decisions.
- Management explanations are generated from database-calculated metrics.
- No Gemini call is required for these features.

## Privacy and safety

- Authorization occurs before application context is loaded.
- The public assistant has no access to private application records.
- Gemini credentials remain server-side.
- Frontend code contains no provider key.
- Generated text is rendered as text, not executable HTML.
- AI output cannot change application status or create certificates.
- Prompt-injection and malformed-response controls are tested with mocks;
  these tests do not prove live provider behavior.
