# End-to-end application integration

The toolkit connects a reference loan application to an in-process FM simulator and executes the complete local assessment cycle. It also provides repository inspection and reviewed change plans so an assistant can adapt the integration to another client's code. The shipped example uses Python. A live FM HTTP/authentication adapter is not included.

## Run it

Set CONFIG to the verified external configuration and run from the delivery root. Use a fresh output directory outside this tree.

```sh
python -B Run.py lpa --config "$CONFIG" demo --out ../outputs/my-demo
```

The output directory must not already exist. This command copies an initially unconnected example application, inventories its code, applies five reviewable file changes, runs the original application tests plus an integration test, exercises 11 service scenarios, and demonstrates a synthetic specification upgrade. Open `../outputs/my-demo/README.md` for links to the results and `changes.patch` for the actual application changes.

To exercise one assessment and an explicit resubmission:

```sh
python -B Run.py lpa --config "$CONFIG" mock-run 05-Examples-and-Tests/pilot/application.json --profile 05-Examples-and-Tests/pilot/profile.json --resubmit --out ../outputs/my-assessment
python -B Run.py lpa --config "$CONFIG" feedback-export ../outputs/my-assessment/assessment.json --out ../outputs/shareable-feedback.json
```

`mock-run` returns exit 0 for completion and 2 for an expected fault or required review. `demo` expects each fault to reach its correct state and returns 0 when every scenario behaves as specified. Neither command opens a port or contacts a service. A virtual clock advances instantly, so simulated waiting takes no wall-clock time.

## What happens, in ordinary language

1. A user selects the application's assessment action. The application passes its loan data and a stable submission identifier to the adapter.
2. The adapter translates the data using the reviewed mapping profile. It checks the XML structure and the implemented business rules before sending anything to the mock.
3. The mock checks its simulated credential and the request, assigns loan and transaction identifiers, and replies that processing is still underway.
4. The client saves those identifiers and the next permitted retrieval time. Calling it early returns a wait instruction without sending another request.
5. When retrieval is due, the client obtains headers from its credential provider and asks for the result. The mock changes the requested interval from 15 to 30 seconds. An expired mock token is refreshed before the next exchange.
6. A completed response is validated, interpreted and saved. Processing completion is separate from any underwriting decision; the mock's result is explicitly synthetic.
7. An explicit resubmission uses the saved loan identifiers. Repeating the same submission identifier does not automatically submit the loan again.
8. A specification change produces an impact report. A stale mapping profile is rejected until its changes are reviewed.

The demo proves the application action, mapping, client state, service interaction and result storage work together for this reference case. An assistant still needs the actual client's repository and data semantics to implement its own application entry point, scheduler, database/UI integration and product-specific mappings.

## Runtime interfaces

`integration_tools.client.AssessmentClient` takes a `Toolkit`, reviewed profile, `Transport`, `HeaderProvider`, `Clock`, `StateStore` and `PollPolicy`. The generated application adapter is in the demo's `client-application/integration.py`; its source template is packaged with the runtime.

| Interface | Responsibility |
| --- | --- |
| `Transport.exchange(Request) -> Response` | Accept a method, relative path, headers and XML; return an HTTP-style status and response bytes. The shipped implementation is `MockFMService`. No endpoint/base URL option exists. |
| `HeaderProvider.headers(now) -> dict` | Supply credentials per exchange. The mock provider refreshes its mock token. Real header names, grants and refresh rules are not invented. |
| `Clock.now() -> float` | Return consistent seconds for elapsed time and scheduling. A client scheduler calls `poll` when due; the runtime does not start a worker. A real deployment needs a time basis that survives process restarts. |
| `StateStore(path)` | Persist transaction intent, identifiers, validated results and metadata in SQLite. Revision checks reject competing state writes. |
| `PollPolicy` | Declare the interval unit and its evidence, plus local elapsed-time and retrieval limits. These limits are client choices, not claimed FM requirements. |

Public methods are `submit(key, data, operation_id, resubmit=False)`, `poll(key)`, `snapshot(key, include_values=False)` and `reconcile(key, response, expected_request_sha256, correlation_review)`.

Use a stable local loan key and persist a stable operation ID in the client application before submission. A new intentional submission needs a new operation ID. Do not generate a new ID for every retry. The local guard is not an FM idempotency guarantee and cannot deduplicate across unrelated state databases.

State is written before an exchange. If a POST may have arrived but its response is lost, the transaction becomes `submission_unknown`; no automatic POST retry occurs. An uncertain GET becomes `retrieval_unknown`. A restart returns the saved state instead of repeating the exchange. An intent left by a crash remains unresolved until reviewed.

A header-provider failure before submission is `credential_provider_error` and sends nothing. A failure before retrieval is `credential_refresh_error`: the existing service transaction is preserved and a replacement submission is blocked until it is resolved.

`reconcile` applies a separately obtained saved response without another submit. It requires the expected request hash and an explicit reviewed correlation basis. The runtime cannot prove that an operator supplied the correct external response. Headers/tokens and that review's text are not stored; its digest is retained. Non-200 responses stop automatic polling. Schema or identity conflicts require review. A local polling limit requires an explicit recovery decision.

Loan identifiers are preserved when later responses omit them; conflicting replacements are rejected. For resubmission, the runtime injects reserved `__lpa.lpa` and `__lpa.aus` arrays into the mapping context and rejects caller-supplied `__lpa`. The pilot profile maps them to the SubjectLoan's Loan Product Advisor identifier and AUS case identifier. A profile that fails to serialize known IDs cannot resubmit.

## Documented behavior and simulation assumptions

| Behavior | Basis and limit |
| --- | --- |
| POST assessment and GET response by async identifier | Relative paths defined in the Technical User Guide, sections IV.C.1 and IV.C.4. No domain is contacted. |
| Partial / Completed / Error; returned interval before retrieval | Technical User Guide and configured response XSD. New intervals are applied after each Partial response. |
| Non-200 stops use of that async transaction | Supplied guide's HTTP-status handling. The runtime does not invent retry-after or token-retry rules. |
| Valid, unexpired authentication token; client handles renewal | Supplied guide refers to a separate authentication guide. The exact authentication contract is still unavailable. |
| `X-Mock-LPA-Token`, token lifetime 20 seconds | Simulation only. This is not a real FM header, OAuth grant or token service. |
| Intervals 15 then 30 seconds; polling budgets | Explicit simulation and client policy. The service's interval unit remains unconfirmed in the available evidence. |
| Generated IDs, results, fault timing and test loans | Synthetic. The mock is not an underwriting engine or a complete FM acceptance validator. |
| Response schema | Reviewed derived wrapper plus unchanged native dependencies; original response-wrapper byte identity is unverified. |
| Request rules | Native request XSD, all 404 field contracts, container and relationship checks. The mock enforces XML-observable failures; the client must resolve external facts before submitting. It does not simulate the provider's underwriting model. |

The source references are the LPA S2S Technical User Guide (submission, retrieval, HTTP handling and authentication guidance) and request-workbook UIDs 424, 425, 425.5 and 433 for loan identifiers. Specifications, reference JSON files and schema manifests are supplied separately; see [local input requirements](../02-Specification-Pack/README.md).

## Scenarios and expected outcomes

| Scenario | Expected client state |
| --- | --- |
| `happy` | `completed`; the demo also resubmits with preserved loan identity |
| `processing_error` | `processing_error` |
| `http_400`, `unauthorized`, `rate_limit`, `server_error` | `transport_error`; polling stops |
| `malformed`, `identifier_conflict` | `review_required` |
| `timeout_submit` | `submission_unknown`; no automatic duplicate POST |
| `timeout_get` | `retrieval_unknown` |
| `partial_forever` | `client_limit_reached` |

The test suite additionally covers rejected input before transport, early retrieval, state recovery, concurrent updates, saved-response reconciliation, blank identifiers, runtime/profile/policy drift, repository rollback and diagnostic filtering.

## Use with a real client's repository

See [client review](CLIENT_REVIEW.md). Inventory first with `repo-inspect`. Develop application-specific changes using the established architecture and a reviewed profile. `repo-plan` accepts a JSON array of `{ "path": "relative/file.py", "content": "complete new content" }`, captures original text and hashes, and emits a unified diff. `repo-apply` rejects source changes made after planning, confines destinations to the repository and rolls back its own writes on failure. Inspect the plan before applying it; the hashes detect drift, not who authored the plan. Plans contain source code and should stay local.

The repository tools do not choose a framework or infer business semantics. The assistant does that work with the client's evidence. The complete reference demo is a repeatable implementation example, not a universal automatic patcher. Python/Java/C# generated CLI bridges can run `mock INPUT NEW_DIRECTORY`; Java/C# compilation and individual AI-provider activation still need client-side checks.

## Feedback and live testing boundary

`assessment.json` omits payloads and result values. `feedback-export` creates an allowlisted structured diagnostic report with statuses, checks and known-format processing codes. Unrecognized error codes become hashes. It is not an arbitrary raw-log scrubber. Review the export before sharing; raw XML, state databases, saved mapping constants and repository change plans are separate local artifacts and can contain client data. `snapshot(..., include_values=True)` is the explicit application API for stored result values.

For real service testing in a separately authorized client environment, an application-specific HTTP adapter, actual authentication integration, confirmed interval unit, credentials configured there, and reviewed product mappings are still required. The client team performs those tests and provides reviewed structured diagnostics. Implementing the adapter means translating this runtime's relative requests into that environment's approved network/authentication stack; it is not a base-URL switch in this pack. The prohibition on FM API access from this machine remains in force. Do not add or run executable FM calls here.

Useful iteration evidence is the pack version, language/runtime, scenario and operation, structured client feedback, expected versus observed result, and sanitized request/response fixtures where needed. Do not put credentials in the pack or feedback. A passing mock run establishes local behavior only; all reports retain `submission_ready: false` until broader requirements can be assessed.

The client accepts per-request facts through `submit(..., context=reviewed_context)`. Duplicate operation IDs must retain the same data and context. See [Request requirements](REQUEST_REQUIREMENTS.md) for context templates and version 0.4 status changes.

## Native workflow changes

Inspect an authorized repository first. `repo-inspect` reports languages by file extension without executing the application. An ambiguous or truncated inventory needs a specific existing workflow file. Confirm the actual data flow, adapter signature and return type in source. Generated bridges use the shared local Python runtime. A bridge alone does not wire the application's assessment action.

The following example uses an existing TypeScript adapter. Replace the path, identifiers and exact return line with evidence from the application. Keep the plan outside the application tree.

```sh
python -B Run.py lpa --config "$CONFIG" repo-inspect "$CLIENT" --out "$OUT/inventory.json"
python -B Run.py lpa --config "$CONFIG" workflow-plan "$CLIENT" --workflow-file src/assessment.ts \
  --replace-line 'return pending;' --application loan.application \
  --submit adapter.submit --out "$OUT/change.json"
```

Supply `--workflow-file src/assessment.ts --plan "$OUT/change.json"` on both [onboarding runs](CLIENT_REVIEW.md). Review the diff and obtain separate approval on the Workflow change sheet. When `can_apply` is true, apply to the authorized target with `lpa repo-apply "$CLIENT" --review-dir "$REVIEW_DIR"`. The helper replaces exactly one matching return line. It cannot resolve types, inject missing dependencies or verify the semantics of the selected function. Use `repo-plan --workflow-file` with reviewed full source changes for complex workflows, asynchronous code, adapter creation and native tests. Plans reject code in another language and stale source content.

Use `client-generate --repository "$CLIENT" --workflow-file src/assessment.ts --profile "$PROFILE" --out "$OUT/bridge"` with a reviewed client profile for a separate local CLI bridge. Python, Java, C#, JavaScript and TypeScript are supported. Use Node 24+ for the last two. The application must supply its own data and runtime paths. Keep test data and hardcoded business values out of client code.

## Applicant mapping

Use [the pilot input](../05-Examples-and-Tests/pilot/application.json) and [its template](../05-Examples-and-Tests/pilot/profile.json) to see the expected nesting. The profile contains synthetic review facts that apply only to that input. For a client, start with a fresh profile and use the client's actual field names, units and evidence. Never copy the pilot's answers. Request a fresh context with `request-build --context-out` and supply reviewed facts with `--context` when the application changes.

The optional `application_graph` section maps application pointers to records. It expects the following inputs.

| Setting | Source and behavior |
| --- | --- |
| `borrowers`, `borrower_id` | Root pointer to one through five applicants and a relative unique ID per applicant. Use the same root pointer on the borrower PARTY repeat. |
| `incomes`, `employers` | Relative arrays on each applicant. Repeat CURRENT_INCOME_ITEM and EMPLOYER with these pointers. Use explicit empty arrays for no entries. |
| `employer_id`, `income_employer_id`, `employment_indicator` | Relative employer ID, income's employer reference and boolean employment flag. Job IDs are local to the applicant. Multiple income records may reference the same employer. Non-employment income has no employer link. |
| `ownership` | Groups with a `type`, root collection `source` and relative `owners` ID array. Each listed applicant gets one link. Use eligible ASSET, LIABILITY, EXPENSE or SERVICE records only. Each group needs its own reviewed entity template. The pilot demonstrates ASSET. |

Each income record supplies its own type, amount in monthly units and employment flag. The pilot rejects amounts requiring rounding. Enter self-employment amounts on the corresponding current employer when applicable. Keep any conversion, classification and required declarations traceable to application evidence. Other product-specific fields and employment history need reviewed bindings.

Use `@/__link/label` and `@/__link/sequence` for the marked records' structural attributes. The engine derives them on a private copy. Repeat RELATIONSHIP over `$/__relationships` with relative `@/sequence`, `@/from`, `@/to` and `@/arcrole` bindings. The engine checks emitted records and links. Set `omit_empty` to true on optional ancestor containers that would otherwise be empty. Missing arrays, ambiguous identifiers and unknown owners block generation. Keep `__link`, `__relationships` and `__lpa` reserved for the toolkit.

Only the in-process simulator is supported. Passing local checks does not establish service acceptance.
