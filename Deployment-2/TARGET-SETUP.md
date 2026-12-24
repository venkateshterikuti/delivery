# Target installation and acceptance

These steps belong to the authorized institution environment. Keep the deployment credentials, application data and signed authorization there. Do not enable this adapter on the original development computer. No production decision follows from the offline tests.

## Before activation

1. Obtain the institution's approved version of the API authentication guide, applicable service contract, approved environment hosts, actual paths and header requirements, per-operation routing, organization and service authorization, polling interval unit and approved client budgets. Verify the assessment resource paths in client.3 `integration_tools/protocol.py`. Confirm whether the provider requires a proxy, mutual TLS, a different grant, additional headers or other capabilities. Stop for adapter review if the contract differs.
2. Validate the release and the client.3 installation using the independently trusted release manifest digests. Install CPython 3.12 and the applicable runtime dependency lock in a protected environment. Require TLS 1.3 support, a verified trust store and correct system time. Java and C# bridges target JDK 21 and .NET 8 respectively. Compile, integrate and test the selected bridge in the institution's build environment.
3. Use a separate service directory outside client.3 and the customer repository. On the approved target, create `lpa_gateway.py` and `host.py` from the two `.py.in` sources without modifying their content. For native bridges adapt the matching source as part of the signed client change. Protect all executable files and module search paths. Keep Python caches outside client.3. The host uses isolated Python and disables bytecode writes.
4. Run the standard offline onboarding review for the actual client integration, including the workflow action, normalized application, context, stable lifecycle pointers, party identity, transformations, mappings, relationships, binding preview and exact code edits. Require enterprise mode, a signed review, independent signed build checks and the standard receipt after application. A capture-only demonstration is insufficient. Preserve the complete review evidence and approved checkout. Deploy on a controlled worker with access to the same verified paths. The current candidate rechecks the applied source inventory for each operation and is unsuitable for a source-free deployment without further design.
5. Have the institution designate the trusted deployment signer. Store the verification public key outside the editable deployment document. Configure an isolated state file outside the release and review. Preserve that database across upgrades. A fresh empty database loses duplicate-submission history.

## Configure a private deployment directory

Copy `deployment.template.json` into a new, private deployment directory as `deployment.json`. The template is intentionally incomplete. Enter no passwords, tokens or private signing keys in the JSON.

| Settings | Approved source |
|---|---|
| `purpose`, `enabled` | Retain the format marker. Set enabled to true only in a candidate being submitted for deployment authorization. An unsigned setting cannot authorize a request. |
| `environment`, `client_id` | `cte` or `production` and the approved profile's client_id. This identifies the application. The OAuth client identifier is separate. |
| `api_origin` | Approved HTTPS origin only, optionally with port. Paths come from the reviewed protocol. No user information, path prefix, query or fragment. |
| `auth_mode`, `token_endpoint`, `authentication_basis` | Select a confirmed mode below. Record the actual contract revision and approval reference. |
| `header_policy` | Require a matching environment, an approved basis and the operation choices below. |
| `authorization_basis`, `sponsorship` | Reference the approved account entitlements. Choose `direct` or `sponsored`. |
| `organizations`, `allowed_services` | Exact organization records and a nonempty list of approved service names. The signer verifies the complete combination for this account. |
| `interval_unit`, `polling_basis` | Confirm `seconds` or `milliseconds` from the current contract and record the supporting reference. Never infer from a sample number. |
| `max_retrievals`, `max_elapsed_seconds` | Positive local safety budgets approved by the client. Do not treat these as a provider allowance. A returned interval outside the allowed budget stops the transaction. |
| `request_timeout_seconds`, `token_timeout_seconds`, `token_skew_seconds`, `max_response_bytes` | Explicit local connection/read limits, token renewal margin and bounded response size. Set a nonnegative renewal margin and positive limits. A socket timeout does not cap total wall-clock time. |
| `valid_until_epoch` | Expiry of this deployment authorization in Unix seconds. |
| `project`, `repository`, `review_dir`, `state_file` | Absolute local paths to the verified enterprise project JSON, applied client checkout, original signed review directory and durable state file. Create the protected parent directory first. |

### Authorized organizations and service scope

Use one `organizations` entry per registered principal with exactly two fields, `role` and `identifier`. Identifiers are strings and preserve leading zeros. The signed values authorize a comparison only. They never populate the request. For a multi-party application, use a reviewed collection of role and identifier pairs. See the [binding notes](../Client-0.4.1rc1/RELEASE-NOTES.md). Confirm the workbook, generated XML and exact code diff before approval.

The gateway checks a single deal. It checks one role and identifier per separate top-level PARTY and compares every pair with the signed set irrespective of order. Missing, duplicate or unexpected pairs block credential acquisition. A sponsored profile requires a LoanSeller and a MortgageBroker or CorrespondentLender. Include ServiceProvider in the signed set whenever that party is involved. Other combinations need institution review. Configure a separate approved profile for a different set of submitting organizations.

`allowed_services` can authorize AutomatedUnderwritingSystem, Credit, Verification and DocumentPreparation. A request must have at least one service and may only use the approved subset. Credit-only requests are blocked. The institution must confirm actual entitlements for the account.

### Header decisions

Set `header_policy.environment` equal to the chosen deployment environment and record the source of the decisions in `header_policy.basis`. Configure each applicable operation separately. For each, choose `routing` as `send` with an approved ASCII `target_server` or `omit` with null `target_server`. Never assume CTE routing is appropriate for production. Arbitrary headers and unresolved choices are rejected.

| Entry | content_type | accept |
|---|---|---|
| token under cte_password | application/x-www-form-urlencoded | application/json or omit |
| token under institution_bearer | Set the entire token object to JSON null | Managed externally |
| submit | application/xml or text/xml | application/xml, text/xml or omit |
| result | omit | application/xml, text/xml or omit |

These choices describe the adapter's supported options. Only the approved service contract determines which options to sign. Use the literal string `omit` for an approved omission. No blank field counts as evidence. If an additional header or media type is required, stop and review the adapter.

### Authentication choices

**institution_bearer** works with an institution-supplied token in an authorized CTE or production deployment. Leave token_endpoint null. The institution's secret broker or Python callback provides a fresh token and expiry. For the host inject `LPA_ACCESS_TOKEN` and `LPA_EXPIRES_AT` into the protected service environment. The latter is an absolute Unix timestamp. Rotate protected worker credentials before expiry. The Python callback can instead use the institution’s existing renewal mechanism. No production password-grant fallback exists.

**cte_password** is an optional compatibility path derived from recorded code. Enable only after checking the actual authentication guide and confirming the grant is allowed in CTE. Specify the approved HTTPS token endpoint. Provision `LPA_CLIENT_ID`, `LPA_CLIENT_SECRET`, `LPA_USERNAME` and `LPA_PASSWORD` through the target secret manager. This path sends a form with grant_type first for acquisition and refresh. It requires access_token, a Bearer or BearerToken token_type, expires_in in seconds and optionally refresh_token. The outgoing authorization scheme is Bearer. It renews using the in-memory refresh token when available. A rejected refresh stops the exchange. The adapter never silently retries credentials. Production settings reject this mode. Use a long-lived service for token reuse.

## Local approval procedure on the target

Provision the following trusted service environment variables.

- `LPA_CLIENT_ROOT` points to the exact verified client.3 tree.
- `LPA_DEPLOYMENT_DIR` points to the private directory containing deployment.json.
- `LPA_RELEASE_PUBLIC_KEY` is the institution-provisioned Ed25519 deployment verification public key, encoded as 64 hex characters.

From the installed service directory run the local preparation operation using the institution's interpreter.

~~~text
python -I -B host.py prepare
~~~

This validates configuration and evidence without fetching credentials or checking connectivity. It writes `authorization.json` once, containing the proposed policy and evidence fingerprints. The release owner verifies the raw bytes, endpoints, tenant, application revision, build, mapped role, state location, adapter, host, bridge and signing authority. If authorized, sign the exact authorization.json bytes outside the toolkit and place the 64-byte raw Ed25519 signature in `authorization.sig` beside it. Keep the private key with the signer. Separately control and verify the installed host and bridge binaries. A signed JSON document cannot protect a compromised host.

~~~text
python -I -B host.py check
~~~

This verifies the signature, expiry, project, approval workbook, code and build evidence, receipt, current repository, configuration and state binding. It can initialize the local state database. It never checks external connectivity. The signed authorization.json is authoritative. Editing deployment.json after signing does not revoke or replace authorization. Revoke access by disabling the service and withdrawing the signed authorization and applicable credentials. Use a fresh authorization directory for changes.

The managed bridges use the explicit `stream` operation for multiple frames. The application worker’s separate `dispatch` operation reads one UTF-8 JSON message from standard input and returns one JSON object. Only a separately authorized business operation may issue a submit, resubmit or retrieval. There is no startup request, ping or health check. Protect the worker from untrusted local invocation. Never expose it as an unauthenticated endpoint.

## Acceptance and rollback

Verify the recorded assumptions against the authoritative documents. Run the institution's own isolated testing, then obtain separate authorization for any CTE acceptance on approved infrastructure. Validate token lifecycle, native serialization, response identity and schema, polling unit, load, timeout recovery, data protection and rollback. Obtain separate production sign-off. Production requires independently prepared settings, signing, institution token provisioning and a separate state database.

Version 1 state databases have a different deployment identity. They require a separately reviewed migration. Never start with an empty database to bypass a mismatch. Before changing versions, resolve pending or uncertain operations with the original state, review and authorization. Preserve the original adapter, matching release and state database. For a customer code rollback use the original approved plan and receipt. Never rerun a POST to investigate a timeout. A future toolkit release requires a reviewed host manifest update and new adapter verification.
