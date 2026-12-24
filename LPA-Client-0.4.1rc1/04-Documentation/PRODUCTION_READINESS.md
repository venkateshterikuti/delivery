# Deployment decision for the client pilot

**Decision — candidate for a controlled offline pilot. Production deployment remains blocked.** The toolkit can inspect source, propose bindings and prepare code changes for review. It includes a local simulator. The setup report intentionally returns `submission_ready: false`. There is no production transport or live authorization flow.

Review numbers are development checkpoints. Further releases should address demonstrated gaps. Use the acceptance evidence below to decide readiness separately for an offline onboarding tool and for a bank's deployed integration. No schedule can be inferred from the synthetic benchmark.

## 1. Client pilot and scope

**Pending.** Obtain authorization for an isolated copy of one representative client application, its target workflow, supported products, actual build commands and sanitized samples. Start with read-only inspection. Keep sensitive material inside the approved environment. Never use this machine for Freddie Mac network access.

- Record the repository revision, language and version, dependencies, selected entry point, supported loan scenarios, source evidence and expected field meanings. Have the client independently identify correct keys, units, conditions, relationship links and exclusions before seeing suggestions.
- Compare the blind draft separately from results obtained with extra declarations. Test missing fields, unfamiliar codes, primary and alternate names, multiple borrowers, multiple income sources, shared assets and out-of-scope products. Include rejected inputs and an over-limit household.
- Require a documented decision on every applicable field, exclusion, code translation and unresolved fact. Investigate any incorrect draft. Check final values and links against the independent reference. An unresolved required fact blocks the affected scenario.

## 2. Release of the offline tool to the client

**Pending.** The client engineering and security owners should approve the release candidate for the tested scope.

- Review the exact proposed diff and native code. Run the client's existing tests before and after in an isolated build environment. Compare outputs on approved, previously unseen fixtures and replay authorized saved exchanges. Exercise failure recovery and rollback on that revision. Keep the build results, diff and rollback receipt together.
- Review access to source, review files and private data, retention, redaction, signing keys, dependency provenance and the deployment package. Configure enterprise reviewer and build signatures. Verify that stale source, metadata, approvals and failed builds cannot authorize a change.
- Record residual limitations, named owners, a support and rollback procedure, artifact hashes and explicit client release approval. Reassess on a changed workflow, dependency, product scope or specification.

## 3. Production integration in the institution’s environment

**Pending and outside this offline toolkit.** An institution-approved implementation and environment are required for a deployed service integration. Keep the offline tool isolated.

- Obtain the authoritative service contract and review authentication, transport, responses, errors and supported product rules. Confirm the derived response wrapper's suitability and document any remaining limitations. Exclude unsupported counselor-specific or other unverified scenarios.
- Validate the institution's connector and operational controls in its authorized environment. Verify retry and resubmission behavior, duplicate prevention, credential handling, recovery, monitoring, auditability, data protection and rollback under representative load. Capture formal acceptance evidence required by the institution and service provider.
- The designated release owners should authorize the exact integration version and scope after closing identified issues. Passing local tests, high draft coverage and simulated approvals alone cannot establish production acceptance.

## Decision record

| Evidence | Owner | Reference or status |
|---|---|---|
| Offline tool checks, synthetic tests, catalog reconciliation | Toolkit maintainer | Local verification only |
| Approved client revision, product scope and independent expectations | Client application owner | Pending |
| Field decisions, approved changes, real build and rollback results | Client reviewer and build owner | Pending |
| Security, privacy and release review | Client security and release owners | Pending |
| Authoritative service contract and external acceptance | Institution integration owner | Pending |
| Operational readiness and deployment authorization | Institution release owner | Pending |
