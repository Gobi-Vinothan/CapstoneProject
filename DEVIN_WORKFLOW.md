# Devin AI Engineering Workflow

This document describes the Devin AI engineering assignment for the FinTrust
fraud-investigation system — task definition, scope, constraints, produced
changes, review steps, and test evidence. Devin operates **outside** the
investigation runtime: it builds and maintains the supporting banking API,
tests, and tooling, and never participates in runtime decision-making.

## Assignment

**Task:** Build a case-management REST API and supporting services for an
AI-assisted banking fraud/dispute investigation system, including:

- FastAPI endpoints for complaint intake, case status, investigation triggers,
  analyst review, and audit views (`fintrust/main.py`)
- Read-only evidence services over synthetic fixture data
  (`fintrust/evidence/service.py`)
- A shared investigation pipeline orchestrated by two interchangeable runtimes
  — LangGraph (checkpointed human-review interrupt) and Google ADK
  (coordinator + specialized agents + application-level approval gate)
- Hash-chained append-only audit logging (`fintrust/store.py`)
- Streamlit portal for complaint submission and analyst review (`ui/`)
- Pytest suites including cross-runtime parity tests (`tests/`)

**Scope constraints:**

- All data is synthetic (`fintrust/data/fixtures.json`, `data/policies/*.md`)
- No automatic refunds, account freezes, or final fraud verdicts — analysts
  make every consequential decision
- No secrets committed; dev API keys are placeholder strings only
- Read-only tool surface — agents cannot mutate transactions, devices, or
  customer records

## Changes produced and reviewed

| Commit | Change | Review evidence |
|---|---|---|
| `f86120f` | Initial implementation: API, pipeline, both runtimes, UI, fixtures, 29 tests | `pytest` — 29 passed; live API lifecycle verified end-to-end (create → investigate → review → 10-event audit chain) |
| `a7abed5` | Edge-case fixes: location-extraction ordering, analyst route override, duplicate-policy branch, evidence gap reporting, amount reconciliation, customer-bound access control, 409 on duplicate case IDs | `pytest` — 40 passed; regression tests added per fix |
| (this change) | Embeddings-based policy RAG, prompt-injection sanitization, evidence-tool outage resilience, dedicated customer-history agent stage, this document | `pytest` — see below; retrieval verified on hashing + sentence-transformers backends |

## Review process

1. **Requirements review** — changes traced back to the case-study spec and the
   evaluator rubric (agent responsibilities, enforced human gate, citations).
2. **Parity verification** — `tests/test_parity.py` asserts identical
   normalized artifacts from LangGraph and ADK on every fixture case; run
   after any pipeline change.
3. **Security review** — auth bindings, injection handling, absence of
   auto-decision paths re-checked on each change.
4. **Test evidence** — `pytest` output captured per commit; live `curl`
   smoke tests against the running API.
5. **Human review** — all Devin-produced changes were reviewed before commit;
   unreviewed output is never shipped.

## Reproduce

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
pytest                                     # full suite incl. parity
uvicorn fintrust.main:app --port 8000      # API
streamlit run ui/streamlit_app.py          # portal
```

Dev keys for local testing: `dev-customer-key` (bound to CUST-1024),
`dev-analyst-key` (analyst role). Override via `FINTRUST_API_KEYS`.
