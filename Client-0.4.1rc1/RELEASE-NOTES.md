# Client pilot 0.4.1rc1-client.3

Client.3 updates the repository layout and Python import path to `integration_tools`. The CLI remains `lpa`. Use a fresh environment and review regenerated bridges before applying changes.

Delivery 2 adds a separate organization collection to the signed application graph. If exactly one collection contains both role and identifier names, the tool can propose it for review. For aliases supply the reviewed `application_graph.organizations` pointer, for example `$/partners`. Review the two fields in that same collection. Each organization renders as its own top-level PARTY. A borrower, employer or asset cannot stand in for a submitting organization. A single organization can keep its existing scalar mapping.

Polling now reports provider exhaustion and early polling separately from local budgets. Both outcomes stop polling and require review. Existing profiles must pass the same signed approval and change checks. Recreate the review for new mappings, new code or changed evidence.

## Retained pilot capabilities

One offline release of toolkit 0.4.1rc1. The client suffix identifies the delivery layout. All application modules and templates are included. The pilot locates its bundled example independently of the external specification directory. Diagnostics point to local setup guidance.

The workflow supports static repository inspection, language-specific proposals, capture previews, relationship recovery, candidate scoring, explicit mapping and code review, enterprise signatures, offline build evidence, local validation, simulation and rollback. Review the [approval guide](04-Documentation/CLIENT_REVIEW.md) for supported patterns and limitations.

First-contact examples cover Python, Java and C#. Repeated groups support up to five borrowers, multiple employers and income records, including non-employment income and shared asset ownership when evidence establishes the links. Unsupported cases, ambiguous evidence and fields without matches require review.

The package includes a precheck, dependency lists, local catalog and feedback generation, file integrity checks and side-by-side updates. Source documents, generated reference data, dependencies, credentials, customer information and historical releases are excluded. The pilot includes only fabricated data and approvals.

This candidate requires institution-specific testing. The response wrapper is a reviewed reconstruction. Counselor-specific policies and complete response business definitions remain outside verified coverage. Local validation cannot establish underwriting eligibility or service acceptance. No live connector is supplied.
