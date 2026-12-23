# POL-CARD-401 — Card Dispute Handling Policy
Version: 3.2
Effective: 2025-09-01
Owner: Fraud Operations

## Section 1 — Unauthorized card transactions
A card transaction is treated as potentially unauthorized when the customer denies initiating or
benefiting from the payment. Indicators that materially increase concern include a geographic
mismatch between the customer-reported location and the transaction-associated location, use of a
device not previously recognized for the customer, and absent or unconfirmed authentication
evidence. Cases exhibiting two or more of these indicators MUST be routed to manual fraud review
before any credit decision.

## Section 2 — Provisional credit and liability
Provisional credit is never granted automatically by the investigation system. Liability and any
credit outcome are decided solely by an authorized fraud analyst after review of the reconciled
evidence pack. The investigation system MUST NOT freeze cards, reverse transactions, or mark a
case as fraud.

## Section 3 — Authentication evidence requirements
Authentication evidence (3-D Secure, device-bound OTP, or equivalent) must be attached to the
evidence pack when available. Where authentication evidence is unconfirmed or unavailable, the
reviewer MUST treat authentication as an open question and the case remains eligible for manual
review escalation rather than automatic dismissal.
