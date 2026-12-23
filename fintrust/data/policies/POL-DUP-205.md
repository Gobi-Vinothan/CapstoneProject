# POL-DUP-205 — Duplicate Payment Resolution Policy
Version: 1.4
Effective: 2025-04-10
Owner: Payments Operations

## Section 1 — Definition of a duplicate payment
Two settled transactions are candidates for duplicate resolution when they share the same customer,
merchant or beneficiary, currency and amount, and their timestamps fall within a ten-minute window.
The customer must attest that only a single payment was intended.

## Section 2 — Handling route
Verified duplicate candidates follow the standard dispute-processing route. They do not require
manual fraud review unless a separate unauthorized-use allegation accompanies the duplicate claim.
A duplicate claim accompanied by device or location anomalies is reclassified as a suspicious
payment and routed under POL-CARD-401.

## Section 3 — Evidence requirements
The evidence pack for a duplicate claim must include both transaction records, the customer
attestation that a single payment was intended, and the comparison timestamps. Missing transaction
records block resolution and route the case to insufficient-evidence handling.
