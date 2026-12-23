# GEN-AI Case Study – Executive Summary Report

## Details of Submission

- Participant: GobiV
- Case Study: AI-Powered Banking Fraud Investigation and Dispute Resolution
- Date: 2026-12-23
- Overall Score: 90 / 100
- Grade: Excellent
- Status: Pass

## Submission Completeness Check

**Complete — evaluation proceeded.**

| Required component | Present | Evidence |
|---|---|---|
| Business understanding | Yes | `README.md` (architecture, objectives, governance) |
| Presentation layer | Yes | `ui/streamlit_app.py` (submit / track / analyst queue / audit tabs) |
| Microservice layer | Yes | `fintrust/main.py` — FastAPI, validation, API-key auth + role and customer-binding checks, SQLite persistence, audit views |
| GenAI knowledge layer | Yes | `fintrust/genai/llm.py`, `intake.py`, `embeddings.py`, `policy_rag.py`, `sanitize.py` — prompt templates, JSON-schema validation, embedding-based RAG, citations, abstention, injection mitigation |
| Orchestration layer (both runtimes) | Yes | `fintrust/runtime/langgraph_runtime.py`, `adk_runtime.py` behind common `InvestigationRuntime` interface |
| Agent and evidence layer | Yes | `fintrust/evidence/service.py` — 5 read-only tools. MCP/FastMCP not used (optional) |
| Review, audit, engineering layer | Yes | `fintrust/store.py` — hash-chained append-only audit; analyst gate; `DEVIN_WORKFLOW.md` |
| Same case on both runtimes | Yes | `tests/test_parity.py` — all 5 fixture cases run on LangGraph and ADK |
| All six expected agents | Yes | Stages: intake, transaction/device evidence, **customer history** (`stage_history`), risk, policy retrieval, report, human gate |
| ≥3 approved evidence tools | Yes | `get_transaction`, `get_device`, `get_customer`, `find_duplicate_candidates`, `customer_confirmed_transaction` |
| Policy citations + abstention | Yes | `PolicyCitation(doc_id, version, section, chunk_id, score, text)`; `abstained` status below threshold |
| Enforced human decision gate | Yes | `AWAITING_HUMAN_REVIEW` status gate (409 otherwise), LangGraph `interrupt()`, ADK app-level gate |
| Working API + pytest + audit history | Yes | 46 tests passing; live-verified lifecycle with 10+-event audit chain |
| Documented Devin assignment | Yes | `DEVIN_WORKFLOW.md` — task definition, scope constraints, commit-level review, test evidence |
| Framework comparison | Partial | Parity tests assert identical outputs; no written LangGraph-vs-ADK narrative comparison |
| Scenario tests (rubric list) | Yes | Unauthorized, duplicate, missing policy, tool outage (`_BrokenEvidence`), prompt injection, access control — all tested |

No critical failures: both runtimes implemented, human gate enforced and tested, no auto-refunds/freezes/fraud verdicts, ≥3 evidence tools.

## Evaluation Summary Table

| Submission Complete (Yes/No) | Business Understanding | Architecture Quality | Agent Design Quality | Workflow & Orchestration | GenAI & Policy RAG | Explainability, Audit & Human Governance | API, Security & Testing | Devin Workflow | Implementation Readiness | Score (out of 100) | Key Remarks |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Yes | 9/10 | 14/15 | 13/15 | 13/15 | 9/10 | 13/15 | 9/10 | 5/5 | 5/5 | **90** | Both runtimes verified on same fixtures; enforced gate; embedding RAG + abstention; injection sanitized; outage-resilient tools; hash-chained audit; residual nits: deterministic ADK agents, in-memory checkpoint/session stores, no MCP |

### Dimension rationale (evidence-based)

**1. Business Understanding & Alignment — 9/10.** The submission targets fragmented evidence and manual-review effort correctly. Objectives met end-to-end: intake acceleration (`genai/intake.py`), policy-grounded consistency (citations in `RecommendationOutput`), runtime comparison (parity tests), Devin in a controlled workflow (`DEVIN_WORKFLOW.md`), human governance throughout. Privacy via customer-bound API keys. Minor deduction for limited compliance documentation.

**2. Architecture & Layered Design — 14/15.** Six cleanly separated layers; `InvestigationRuntime` protocol makes LangGraph and ADK interchangeable; shared `pipeline.py` stages guarantee identical normalized outputs; Devin outside the runtime. Dedicated history stage improves separation of concerns. Deduction: LangGraph checkpoint is `InMemorySaver` (volatile across restarts; documented fallback) and no MCP adapter layer.

**3. Agent Design & Responsibilities — 13/15.** Each spec responsibility now maps to its own stage with the exact expected outputs (allegation category/flags; txn details/device/auth/source IDs; indicators/history/contradictions with `fraud_verdict: None`; versioned citations or abstention; normalized report + human-review flag; analyst identity/rationale/routing). Deductions: ADK agents are deterministic `BaseAgent` subclasses rather than LLM-driven `LlmAgent`s; no MCP tool adapters.

**4. Orchestration & Workflow Quality — 13/15.** Full 8-step workflow verified live. LangGraph: explicit `StateGraph` + checkpoint + `interrupt()`. ADK: `SequentialAgent` coordinator + specialized agents + application-level approval gate. Tool outages degrade to `*_unavailable` missing-evidence markers + `evidence_tool_outage` audit events (tested); policy-retrieval failure abstains. Deductions: synchronous orchestration; no retry/backoff for flaky tools.

**5. GenAI, Prompting & Policy RAG Quality — 9/10.** Real embedding retrieval: pluggable backend (`sentence-transformers` all-MiniLM-L6-v2 verified working — cosine 0.65 on the suspicious-transfer query, gibberish abstains — plus OpenAI and offline hashing fallback), citations carry doc/version/section/chunk, abstention implemented and tested. Prompt injection: `sanitize.py` redacts instruction-shaped spans, prompts delimit untrusted input, detections surface in `validation_flags` (regression-tested). Deduction: default LLM provider is rule-based (OpenAI path exists but unexercised without a key).

**6. Explainability, Auditability & Human Governance — 13/15.** Recommendations carry evidence IDs, rationale, policy citations. Append-only SHA-256 hash-chained audit with verifier + tamper test. Gate enforced at three levels (interrupt, app gate, status machine); no refunds/freezes/verdicts anywhere. Contradictions and missing evidence surfaced explicitly. Deductions: review payload lacks `decided_at`/audit event IDs (both exist on the audit event itself); no escalation SLA or dual-control for high-risk routes.

**7. API, Security & Testing — 9/10.** Working REST API (verified live); Pydantic validation; API-key auth with role + customer-binding; 46 tests covering every rubric scenario — unauthorized, duplicate, missing policy, tool outage, prompt injection, access control — plus cross-runtime parity and audit tamper. Deductions: API-key-only auth (no rotation/rate limiting); no negative-load or concurrency tests.

**8. Devin AI Engineering Workflow — 5/5.** `DEVIN_WORKFLOW.md` documents the assignment (task, scope, constraints), commit-level changes (`f86120f`, `a7abed5`, `8edb15d`), the review process, and test evidence. Devin is demonstrably outside the runtime decision path.

**9. Technology Stack & Implementation Readiness — 5/5.** All stack elements are real and meaningful: Python 3.12, FastAPI, Streamlit, LangGraph, Google ADK, SQLite case/audit store, embedding-based policy index, pytest. Design is implementable and walkthrough-ready; MCP remains legitimately optional.

## Final Recommendations for Participant

### Strengths to Highlight

- **Genuine dual-runtime parity** — LangGraph (checkpointed `interrupt()`) and ADK (`SequentialAgent` + approval gate) produce byte-identical artifacts on all fixture cases; asserted by `tests/test_parity.py`.
- **Production-shaped safety posture** — prompt-injection sanitization with untrusted-input delimiters, outage-degrading evidence tools, and an abstaining RAG layer: the system fails safe rather than guessing.
- **Real embedding RAG** — pluggable backends (verified `all-MiniLM-L6-v2`) with doc/version/section/chunk citations and explicit abstention.
- **Immutable, verifiable audit** — SHA-256 hash chain with tamper detection; analyst identity recorded on dispositions.
- **One-agent-per-responsibility** — dedicated intake, transaction/device evidence, customer history, risk, policy, report, and human-gate stages in both runtimes.

### Areas for Improvement

1. **Durable orchestration state** — swap `InMemorySaver`/in-memory ADK sessions for `SqliteSaver` and a persistent session service so review gates survive restarts.
2. **LLM-driven ADK agents** — upgrade the deterministic `BaseAgent` subclasses to `LlmAgent`s with the approved model for narrative reasoning where appropriate.
3. **Written framework comparison** — add a short LangGraph-vs-ADK analysis (state model, checkpoint semantics, approval-gate style, ops complexity) to complement the parity tests.
4. **Richer review record** — include `decided_at` timestamp and resulting audit event IDs in the case `review` payload.
5. **Optional MCP/FastMCP adapters** — wrap evidence tools for MCP-compatible consumers to demonstrate the interoperability path.
6. **Auth hardening** — key rotation/rate limiting and per-endpoint audit of auth failures for production posture.

### Learning Outcomes Demonstrated

- Building a layered, human-governed agentic system for a regulated domain with defense-in-depth enforcement.
- Equivalent orchestrations in two frameworks behind one interface, proven by parity tests.
- Schema-constrained GenAI extraction, embedding-based cited RAG with abstention, and prompt-injection mitigation.
- Resilient tool design: outages degrade to evidence gaps with auditability instead of crashes.
- Append-only verifiable audit trails and role/customer-bound access control in FastAPI.
- A documented, reviewable AI-engineering workflow (`DEVIN_WORKFLOW.md`).

### Final Verdict on Solution Quality

An **excellent, genuinely working** submission (90/100, Pass). Every rubric requirement is implemented and evidenced: both runtimes run the same cases end-to-end with identical outputs, the human gate is technically enforced and unbypassable through the API, retrieval is embedding-based with citations and abstention, injection and outage scenarios are handled and tested, and the Devin workflow is documented. The remaining deductions are refinements — durable checkpointing, LLM-driven ADK agents, and MCP adapters — not gaps in the required functionality.
