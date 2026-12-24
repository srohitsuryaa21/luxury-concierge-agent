<img src="app/static/logo.svg" width="76" height="76" alt="">

# Luxury Concierge

**[Try the live demo](https://srohitsuryaa21.github.io/luxury-concierge-agent/)**

> GCC client wants a Phantom with a gallery commission, budget of 400k, ceremonial black.

The most useful answer to this brief is that even the base car costs too much.

In the [offline scenario](src/lca/evals/cases.json), the concierge tries twice. It drops the artwork and other extras, but the €520,000 base price still carries a 3% regional adjustment. The second quote comes to **€535,600**. At that point the client needs to consider a different model or a bigger budget.

All prices, availability and lead times come from an [illustrative catalogue](src/lca/data/seed.py). The prototype treats every budget as euros.

## Try three briefs

These are results from the rules-only path. A connected model may choose different finishes and options.

| Brief | Estimate | Proposals | Outcome |
|---|---:|---:|---|
| Electric car for London with sustainable materials | €505,000 | 1 | Spectre with a six to nine month lead time |
| Ghost for New York, €700,000 ceiling | €428,480 | 1 | Within budget |
| Phantom with artwork for the Gulf, €400,000 ceiling | €535,600 | 2 | Still €135,600 over |

With Python 3.11+ and `uv` installed, run these from the repository root.

```sh
uv sync --frozen --extra dev
uv run lca-eval
uv run pytest -q
uv run uvicorn app.server:app --reload --port 8000
```

Open [the configurator](http://127.0.0.1:8000) and paste the opening brief. The evaluation suite runs 20 cases offline, including budget revisions and material constraints. The [runner](src/lca/evals/runner.py) checks the chosen model, region and proposal count directly in the agent’s state.

## Who makes each decision?

The [LangGraph workflow](src/lca/agent/graph.py) extracts preferences, retrieves relevant notes and chooses a specification. An unknown core material triggers a fresh rules-based specification. If just one optional extra is unknown, the rest of the specification survives.

[Python prices the parts](src/lca/tools/catalog.py) using SQLite rows and the regional multiplier. An over-budget quote gets one more proposal. The budget check can drop expensive extras first, then restore standard finishes. The response names what changed.

[FastAPI](app/server.py) serves the interface and accepts a brief at `POST /api/brief`. Send the returned `conversation_id` with a follow-up to reuse the saved history. Rebuilding `data/catalog.db` leaves the conversation records in `data/conversations.db` alone.

<details>
<summary>Connect a model or switch retrieval backends</summary>

With no provider key configured, the app falls back to rules. To try a hosted model, put the following in a local `.env` and replace the placeholders with settings for the same provider.

```dotenv
LLM_API_KEY=your-provider-key
LCA_MODEL_PROVIDER=groq
LCA_LLM_BASE_URL=https://api.groq.com/openai/v1
LCA_LLM_MODEL=your-model-id
```

[The client](src/lca/llm.py) checks `LLM_API_KEY` before provider-specific keys. Check the endpoint and key together before sending any briefs. `uv run lca-eval --live` calls the configured model and can incur charges.

The default [retriever](src/lca/rag/retriever.py) uses TF-IDF over the catalogue notes. For semantic search, run `uv run lca-ingest`, set `LCA_RETRIEVER_BACKEND=chroma` in `.env` and restart the server. The local embedding model may need an initial download.

The [Streamlit version](app/streamlit_app.py) is also available via `uv run streamlit run app/streamlit_app.py`.

</details>

[Read the case study](https://rohitsuryaa.com/work/luxury-concierge/)
