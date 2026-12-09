# Explainer topic ideas: research procedure (Claude Code with the Gmail connector)

Turns technical newsletter issues into TOPIC ideas for Create → Explainer. Only the topic is borrowed: the app's
Explainer drafts its own script from the topic (`draft_script`), and the user checks every fact.

## Rules
- Read only: search the Gmail label **"AI News & Info"**; never change the mail.
- Never copy newsletter text. `topic` and `angle` are your own words; `sender` (display name) and `subject` (the
  issue's subject line) are kept only so the user can find the issue again.
- Good topics explain HOW something works and stay true for months (inference, KV cache, quantisation, RAG,
  distillation, agents, embeddings…), fit 45-75 seconds, and can be drawn as a few steps or a comparison. Skip news,
  opinion, interview prep, listicles of tools and anything that needs the newsletter's own data or charts.

## Steps
1. In `backend/`: `python -m app.create.explainer_ideas --list` (don't suggest a topic already there, any status).
2. Search `label:"AI News & Info" newer_than:14d` (subjects and snippets; open an issue only when the subject is unclear).
3. Pick 3-8 ideas. Write them to `backend/data/explainers/ideas-new.json`:

```json
[{"topic": "≤ 90: How LLM inference works at scale",
  "angle": "≤ 240: what the 60-second explainer shows, e.g. prefill vs decode, batching, the KV cache as one flow diagram",
  "sender": "ByteByteGo", "subject": "How LLM Inference Works at Scale"}]
```

4. `python -m app.create.explainer_ideas --add data/explainers/ideas-new.json`, then delete `ideas-new.json`.
5. Tell the user the ideas added (topic + angle) and that they are under Create → Explainer → Topic ideas.
