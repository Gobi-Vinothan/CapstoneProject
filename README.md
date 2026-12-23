# FinTrust — AI-Powered Fraud Investigation & Dispute Resolution

An explainable, human-governed investigation system for card-payment and
digital-transfer disputes. It organizes fragmented evidence (transactions,
devices, history, policy), produces a cited, normalized **recommendation**,
and pauses in a human-review queue — only an authorized analyst can record a
disposition. The system **never** auto-refunds, freezes accounts, or decides
fraud.

Two alternative agentic runtimes implement the same workflow behind one
interface:

- **LangGraph** — explicit `StateGraph` with a checkpointed `interrupt()`
  human-review gate (`fintrust/runtime/langgraph_runtime.py`)
- **Google ADK** — `SequentialAgent` coordinator + specialized `BaseAgent`s
  writing to session state, with an application-level approval gate
  (`fintrust/runtime/adk_runtime.py`)

Both call the *same* shared pipeline (`fintrust/runtime/pipeline.py`) —
stages: intake → evidence (txn/device) → **history** (customer) → risk →
policy → report → human gate — and `tests/test_parity.py` asserts
byte-identical normalized outputs across runtimes for every fixture case.

## Architecture

```
Streamlit UI / portal ──► FastAPI ──► GenAI intake (constrained JSON schema)
                             │      Policy RAG (versioned citations / abstain)
                             │      Read-only evidence tools (txn, device, history)
                             ├─► LangGraph runtime ── state graph + interrupt ─┐
                             └─► ADK runtime ──────── coordinator + agents ───┤
                                                                             ▼
                                              AWAITING_HUMAN_REVIEW queue
                                                                             ▼
                                        Analyst approve/reject + rationale
                                                                             ▼
                                          Hash-chained append-only audit log
```

## Layout

| Path | Purpose |
|---|---|
| `fintrust/main.py` | FastAPI app: cases, investigate, review, audit |
| `fintrust/store.py` | SQLite case store + hash-chained audit events |
| `fintrust/genai/` | LLM client abstraction, intake extraction, embedding-backed policy RAG, injection sanitizer |
| `fintrust/evidence/service.py` | Read-only tools over fixture data |
| `fintrust/runtime/pipeline.py` | Shared specialist stages (intake → evidence → risk → policy → report → human gate) |
| `fintrust/runtime/` | `langgraph_runtime.py`, `adk_runtime.py` |
| `fintrust/data/` | Synthetic fixtures + versioned policy docs (all fictional) |
| `ui/streamlit_app.py` | Portal: submit, track, analyst queue, audit view |
| `tests/` | API, parity, intake, RAG, audit-chain tests |

## Run it

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

uvicorn fintrust.main:app --reload        # API on :8000
streamlit run ui/streamlit_app.py         # UI (separate terminal)
pytest                                    # 29 tests incl. LangGraph/ADK parity
```

Dev API keys (override via `FINTRUST_API_KEYS`):
`dev-customer-key` (submit/track), `dev-analyst-key` (investigate/review/audit).

## API flow

```bash
curl -X POST localhost:8000/admin/load-fixtures -H "X-API-Key: dev-analyst-key"
curl -X POST "localhost:8000/cases/BFS-FRD-1001/investigate?runtime=langgraph" \
     -H "X-API-Key: dev-analyst-key"
# case is now AWAITING_HUMAN_REVIEW with a cited recommendation
curl -X POST localhost:8000/cases/BFS-FRD-1001/review \
     -H "X-API-Key: dev-analyst-key" -H "Content-Type: application/json" \
     -d '{"approve": true, "rationale": "location/device mismatch corroborated"}'
curl localhost:8000/cases/BFS-FRD-1001/audit -H "X-API-Key: dev-analyst-key"
```

`runtime=` accepts `langgraph` or `adk` — same endpoints, same outputs.

## GenAI layer

Default provider is a **deterministic** rule-based extractor so everything runs
and tests offline. Set `FINTRUST_LLM_PROVIDER=openai` + `OPENAI_API_KEY` to use
a real model for complaint intake (same JSON schema). Complaint text is
sanitized for prompt-injection patterns (`genai/sanitize.py`) and wrapped in
untrusted-data delimiters in prompts; detections land in `validation_flags`.

Policy retrieval embeds section-level chunks and scores by cosine similarity
(`genai/policy_rag.py` + `genai/embeddings.py`). Backend selection via
`FINTRUST_EMBEDDINGS`: `sentence-transformers` (local `all-MiniLM-L6-v2`,
auto-selected when installed), `openai`, or `hashing` (deterministic offline
fallback used by the tests). Retrieval **abstains** when no passage clears the
relevance threshold, and evidence-tool outages degrade to `missing_evidence`
entries plus `evidence_tool_outage` audit events rather than 500s.

## Synthetic reference case

`BFS-FRD-1001 / CUST-1024 / TXN-98765`: disputed ₹45,000 online card payment.
Customer reports Bengaluru; transaction associated with Mumbai; device
unrecognized; authentication unconfirmed → HIGH priority,
`MANUAL_FRAUD_REVIEW` recommendation, cited to `POL-CARD-401 v3.2`.
All records are fictional training data.
