# Deployment 2 verification record

**Status** — Offline candidate for institutional review. The combined release preserves the offline client and keeps the deployment templates disabled. No live TLS session, external authentication, production request or provider acceptance test was performed.

## Evidence and test scope

| Area | Evidence |
|---|---|
| Client.3 | The source tests cover Python, Java and C# workflow selection, preview, approval gates and organization scope. The input-dependent checks also exercise borrower counts one through five, excess borrowers, loan ownership, employers, missing links, separate incomes and omitted fields. |
| Earlier regressions | 384 tests passed in an isolated copy of the Review 17 test harness with the five changed application modules and a refreshed temporary source manifest. This suite overlaps the client checks. |
| Repository versions | Static onboarding inspected V1–V13, including the TypeScript and mixed-language examples. Eight yielded proposals and five required explicit workflow selection. No inspected repository changed. |
| Signed lab | Separate synthetic V8 trials used a single submitting party and a sponsored set of broker, seller and service provider. Both carried five borrowers with three income items each. Test-only review and build keys are disposable. |
| Authorization | Changed workbook, build signature, review signature, application, receipt or deployment blocked. Missing seller, duplicate party, wrong provider, unauthorized service and wrong organization failed before authentication. |
| Scheduling | Changing seconds and milliseconds, duplicate operations, early calls, provider codes PLP0002 and PLP0004, local budget exhaustion, unknown delivery, restart, retrieval and intentional resubmission were checked against test doubles. |
| Credentials | Form ordering, special characters, recognized token types, rejected unknown types, two refreshes, stale credentials, environment isolation and reuse across five framed messages were checked. No simulated secrets were found in the tested transaction databases. |
| Header policy | Tested independent token, submission and retrieval choices, routing omission, incompatible content, missing evidence, environment mismatch, forbidden header injection and changed-route state isolation. |
| Managed bridges | Java and C# source, generated organization XML routines and native probe syntax passed parsing. The Python frame handler and synthetic echo process ran locally. Native compilation, execution and Windows behavior remain unverified here. |

## Native smoke tests on approved build systems

After verifying the package, use an isolated build directory with a local JDK 21 or .NET 8 SDK and installed framework packs. Run the applicable command from this component. No additional package sources are configured by the probe.

~~~text
python -B bridge_checks.py java
python -B bridge_checks.py dotnet
~~~

The probe builds only the chosen bridge and a synthetic driver in a temporary directory. A separate echo process checks UTF-8 framing, process reuse, and a failed worker followed by a refused second call. It never loads the gateway or deployment configuration. A passing probe still requires a signed build of the integrated application.

## Open evidence

The response workbook distinguishes the polling value from the asynchronous identifier. Neither its field definition nor the reviewed schema supplies a unit. Confirm that unit and per-operation header requirements for each environment. The provider enforces a maximum. No numeric maximum field has been established in the reviewed response. Client budgets remain independent.

The reconstructed response wrapper, incomplete business rule coverage, institution token provisioning, current authorization contract, native deployment, protected storage, rollback and acceptance still require institutional review. No mock result certifies service acceptance.
