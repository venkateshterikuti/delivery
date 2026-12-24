# LPA deployment adapter · candidate 2

**For an institution-authorized deployment only.** Keep the verified client.2 toolkit offline and unchanged. This separate source package supplies transport and authentication for a target application. The template ships disabled, with no endpoint, customer settings or secret. Never activate it on the development computer. There is no network test, automatic probe or startup submission.

## What the team gets

| File | Purpose |
|---|---|
| `lpa_gateway.py.in` | Python deployment adapter for the existing validated XML, signed reviews, durable state, submission, retrieval and resubmission |
| `host.py.in` | One-message or persistent process for service workers, with separate preparation and approval checks |
| `LpaBridge.java.in` and `LpaBridge.cs.in` | Java and C# process bridges for a trusted backend |
| `deployment.template.json` | Empty deployment policy. All values come from the approved environment |
| [Target installation](TARGET-SETUP.md) | Configuration, signing, credentials, evidence and release procedure |
| [Verification record](VERIFICATION.md) | Offline tests, evidence limitations and remaining acceptance work |

The Python runtime implements the wire protocol. Java and C# changes stay in the application's language and invoke a local Python service worker. This approach needs a client-approved Python runtime and process boundary. The bridges are reference source for review. Integrate them into the selected business workflow through a new reviewed code plan. No customer repository has been patched.

## Application contract

A trusted, authorized backend constructs one JSON message per operation using its actual normalized application. Keep credentials, deployment settings and environment selection out of the message. Do not expose the host to arbitrary callers. Enforce application permissions for each loan, including permission to read results. Keep all message bodies and results out of logs.

| Operation | Message fields | Effect |
|---|---|---|
| `submit` | `operation`, `application` and optionally `context` | Read the stable loan and operation IDs from approved lifecycle pointers. Validate the application and XML, check the full organization list and authorized services in that XML, acquire credentials, then issue one assessment POST. |
| `poll` | `operation`, `application_id` | Retrieve only if pending and due. Use the returned `next_poll_at` as a Unix time in seconds. A scheduler owned by the institution calls again when due. |
| `status` | `operation`, `application_id` | Read local status without contacting a service. |
| `result` | `operation`, `application_id` | Return stored results and identifiers for completed or processing-error transactions. Treat output as sensitive. |
| `resubmit` | Same fields as submit | Require prior state and a new intentional operation ID. Preserve stored loan identifiers. A mapped resubmission flag must agree with the selected action. |

A completed assessment means processing has finished. It does not imply an underwriting approval. Persist the operation ID in the application before the call. Never create another identifier on a timeout. When delivery is uncertain, check the existing state and reconcile using independently reviewed evidence. No background retries, automatic POST replay or HTTP redirects are implemented.

### Python service

In an authorized installation, import the reviewed adapter with the client.2 `01-Application` directory on the trusted module path. Construct a separate `Gateway` per deployment. The caller supplies trusted paths and an independently provisioned deployment verification public key. An optional `token_provider` takes no arguments and returns a pair containing a valid token string and its absolute expiry in Unix seconds. The bank's provider owns token acquisition and renewal in institution mode.

~~~python
from lpa_gateway import Gateway

gateway = Gateway(authorization_path, release_public_key, token_provider=bank_access_token)
message = {"operation": "submit", "application": normalized_application, "context": reviewed_context}
# Pass the message to gateway.dispatch only from an authorized business action.
~~~

Calling `gateway.dispatch(message)` returns a dictionary. `validation_failed`, `credential_provider_error`, `credential_refresh_error`, `review_required`, `transport_error`, `submission_unknown`, `retrieval_unknown` and `client_limit_reached` all require the application's defined handling. Do not treat an exception or process exit as permission to resend.

### Java and .NET backend workers

Adapt the matching bridge in the client's native code plan. Construct it with trusted absolute paths to the deployment environment's Python interpreter and host, plus a client-defined process deadline. Supply a JSON message via `dispatch` or `DispatchAsync` using the existing serializer. Parse the returned JSON and check its status even on exit 0. Handle cancellation, process failure and nonzero exit as uncertain outcomes. Use a single instance per authorized deployment and serialize calls on its private process. Close the Java bridge or asynchronously dispose of the .NET bridge when the deployment ends. A failed exchange closes the bridge. Before creating a new instance reconcile any unknown outcome. No bridge automatically retries a message.

The bridges use a persistent stdin/stdout worker. Each UTF-8 JSON message is base64-encoded on its own line to preserve formatting. A response occupies one JSON line. Framing provides no confidentiality. Protect process access and never log frames. Each operation rechecks signatures, applied changes, review evidence and expiry before using the in-memory token. An authorization change invalidates the cache. The signed routing and identity settings also bind the state database. A worker restart clears credentials and retains transaction state. Institution-supplied environment credentials require controlled worker rotation before expiry.

### Polling and error handling

Use the latest returned `next_poll_at` for a pending transaction. A premature local poll sends nothing. The gateway uses only the signed `seconds` or `milliseconds` interpretation. It does not infer units from the token expiry, elapsed time or a typical interval.

| Status | Handling |
|---|---|
| `poll_too_early` | The service reported PLP0002. Review timing, clock and unit evidence. |
| `provider_poll_limit` | The service reported PLP0004. Do not retrieve again for this transaction. |
| `client_limit_reached` | A local count or time budget stopped retrieval. No provider limit is inferred. |

Each of these states blocks resubmission until an operator reconciles the transaction using independently correlated evidence. The host exposes no remote reconciliation command. A scheduler must treat every status except pending as a stop signal. An ordinary non-200 or malformed response also ends automatic retrieval.

## Operator boundaries

The authorization signature covers a named deployment and supporting evidence. Keep policy, verifier key, application source, toolkit, adapter code, Python environment and state storage under institution control. Maintain one isolated persistent database per institution and environment. Prevent multiple unsynchronized state stores, workstation copies of customer state, unapproved exports and automatic process retries. Protect the SQLite data and backups with institution-managed storage controls. The adapter itself does not encrypt the state database.

For local source inspection, mock runs or tool updates, continue using the original client.2 instructions. Its CLI never selects this component. The offline agent must never attempt a live call.
