# POL-DEV-077 — Device and Authentication Evidence Standard
Version: 1.1
Effective: 2025-01-15
Owner: Security Engineering

## Section 1 — Device recognition
A device is recognized for a customer when it has been bound to the customer's profile and observed
in prior authenticated sessions. A device first observed at the time of the disputed transaction is
unrecognized and contributes to the risk indicator set.

## Section 2 — Authentication evidence status
Authentication evidence carries one of three statuses: confirmed, unconfirmed, or absent. Confirmed
evidence must reference the authentication event identifiers. Unconfirmed evidence means signals
were captured but not yet validated by the authentication service; it is not treated as exonerating
or incriminating on its own.

## Section 3 — Missing evidence handling
When transaction records, device records, or authentication events are missing, the evidence
service MUST report the gap rather than fabricate a result. Cases that cannot be reconciled to
transaction records are routed to insufficient-evidence handling.
