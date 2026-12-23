"""Streamlit portal for FinTrust dispute intake and analyst review.

Run:  streamlit run ui/streamlit_app.py
Requires the FastAPI service (uvicorn fintrust.main:app) to be reachable.
"""
from __future__ import annotations

import httpx
import streamlit as st

st.set_page_config(page_title="FinTrust Dispute Portal", layout="wide")
st.title("FinTrust Bank — Dispute & Fraud Investigation Portal")

with st.sidebar:
    st.header("Connection")
    api_base = st.text_input("API base URL", "http://localhost:8000")
    role = st.radio("Role", ["customer", "analyst"])
    default_key = "dev-customer-key" if role == "customer" else "dev-analyst-key"
    api_key = st.text_input("API key", default_key, type="password")
    runtime = st.selectbox("Investigation runtime", ["langgraph", "adk"])

HEADERS = {"X-API-Key": api_key}


def api(method: str, path: str, **kw):
    try:
        r = httpx.request(method, f"{api_base}{path}", headers=HEADERS,
                          timeout=30, **kw)
        return r.status_code, r.json() if r.content else {}
    except httpx.HTTPError as e:
        return None, {"error": str(e)}


def show_error(code, body):
    st.error(f"API error {code}: {body}")


tab_submit, tab_track, tab_review, tab_audit = st.tabs(
    ["Submit complaint", "Track case", "Analyst queue", "Audit trail"])

with tab_submit:
    st.subheader("Submit a dispute")
    with st.form("complaint"):
        customer_id = st.text_input("Customer ID", "CUST-1024")
        transaction_id = st.text_input("Transaction ID", "TXN-98765")
        allegation = st.selectbox(
            "Allegation type", ["unauthorized", "duplicate", "suspicious"])
        location = st.text_input("Your location at the time", "Bengaluru")
        complaint = st.text_area(
            "Describe the problem",
            "I did not make this ₹45,000 online card payment.")
        if st.form_submit_button("Submit complaint"):
            code, body = api("POST", "/cases", json={
                "customer_id": customer_id,
                "transaction_id": transaction_id,
                "complaint_text": complaint,
                "allegation_type": allegation,
                "customer_reported_location": location,
            })
            if code == 201:
                st.success(f"Case created: {body['case_id']} (status {body['status']})")
            else:
                show_error(code, body)

with tab_track:
    st.subheader("Track a case")
    case_id = st.text_input("Case ID", "BFS-FRD-1001", key="track_id")
    if st.button("Fetch status"):
        code, body = api("GET", f"/cases/{case_id}")
        if code == 200:
            st.metric("Status", body["status"])
            if body.get("recommendation"):
                rec = body["recommendation"]
                st.write(
                    f"**Priority:** {rec['review_priority']}  |  "
                    f"**Recommended route:** {rec['recommended_route']}  |  "
                    f"**Risk score:** {rec['risk_score']}")
                with st.expander("Rationale and citations"):
                    for r in rec["rationale"]:
                        st.write("- " + r)
                    for c in rec["policy_citations"]:
                        st.caption(f"{c['doc_id']} v{c['version']} — {c['section']}")
            if body.get("review"):
                st.json(body["review"])
        else:
            show_error(code, body)

with tab_review:
    st.subheader("Analyst queue")
    if st.button("Load synthetic fixtures"):
        code, body = api("POST", "/admin/load-fixtures")
        if code == 200:
            st.info(f"Loaded {len(body['loaded'])}, skipped {len(body['skipped_existing'])}")
        else:
            show_error(code, body)
    if st.button("Refresh queue"):
        st.session_state.pop("queue", None)
    if "queue" not in st.session_state:
        code, body = api("GET", "/cases")
        st.session_state["queue"] = body if code == 200 else []
        if code != 200:
            show_error(code, body)
    for c in st.session_state["queue"]:
        with st.expander(f"{c['case_id']} — {c['status']} — {c['complaint_text'][:60]}…"):
            st.write(f"Customer {c['customer_id']} · Transaction {c['transaction_id']}")
            col1, col2 = st.columns(2)
            with col1:
                if c["status"] in ("CREATED", "INVESTIGATING"):
                    if st.button(f"Investigate ({runtime})", key=f"inv-{c['case_id']}"):
                        code, body = api("POST", f"/cases/{c['case_id']}/investigate",
                                         params={"runtime": runtime})
                        if code == 200:
                            st.session_state.pop("queue", None)
                            st.rerun()
                        else:
                            show_error(code, body)
            with col2:
                if c["status"] == "AWAITING_HUMAN_REVIEW":
                    rec = c["recommendation"]
                    st.warning(f"Recommendation: {rec['recommended_route']} "
                               f"({rec['review_priority']})")
                    approve = st.checkbox("Approve recommended route",
                                          key=f"appr-{c['case_id']}")
                    rationale = st.text_input("Rationale", key=f"rat-{c['case_id']}")
                    if st.button("Record disposition", key=f"rev-{c['case_id']}"):
                        code, body = api("POST", f"/cases/{c['case_id']}/review",
                                         json={"approve": approve,
                                               "rationale": rationale or "no rationale"})
                        if code == 200:
                            st.session_state.pop("queue", None)
                            st.rerun()
                        else:
                            show_error(code, body)

with tab_audit:
    st.subheader("Audit trail")
    audit_id = st.text_input("Case ID", "BFS-FRD-1001", key="audit_id")
    if st.button("Fetch audit events"):
        code, body = api("GET", f"/cases/{audit_id}/audit")
        if code == 200:
            for ev in body:
                st.write(f"`#{ev['seq']}` **{ev['event_type']}** by `{ev['actor']}` "
                         f"at {ev['created_at']}")
                st.caption(f"hash {ev['event_hash'][:16]}… ← prev {ev['prev_hash'][:16]}…")
        else:
            show_error(code, body)
