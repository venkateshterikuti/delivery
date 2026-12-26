# Offline reference review 01

This standalone add-on is for delivery commit `435a001`. The original 154 release files are unchanged. This folder has its own integrity list and is outside the release manifest. Keep it separate from the verified application. No private reference tables, source documents, loan records or service configuration are included.

## What to use

| File | Recommended source |
|---|---|
| rules.json | Use the release copy in 02-Specification-Pack. The application module name in its review note was updated. |
| catalog.json | Regenerate with the packaged prepare.py using the approved request workbook and matching request schemas. |
| feedback-messages.json | Regenerate via prepare.py with the optional --feedback switch and the exact reviewed workbook. Without that workbook omit the switch and mark feedback unavailable. |
| errors.json | Use this helper on the local dictionary. It preserves comments and descriptions and checks both lists of code identifiers. Descriptions and coverage still require review. |
| credit-vendors.json | Use this helper to translate the legacy column layout, preserve additional evidence and check the primary tables. |
| response-fields.json | Optional. Pass the matching response extension to add structural metadata to a local inventory. This cannot establish field semantics or polling units. |

## Run in an approved private workspace

Use CPython 3.12. Verify this branch commit and the SHA-256 of the add-on manifest through a trusted channel. Check the listed files before running them. The two runtime files are review.py and review-profile.json. The test suite uses only synthetic data and the standard library. Keep all candidate data outside Git and outside both source and release directories.

In PowerShell, start inside Reference-Review. Set the variables to approved local paths. Use an existing private parent and a fresh output directory. The old toolkit is the directory containing kb and schemas.

~~~powershell
$Source = Read-Host 'Local toolkit directory'
$Private = Read-Host 'Separate private output parent'
$KB = Join-Path $Source 'kb/lpa_v6.1'
$Extension = Join-Path $Source 'schemas/response_v6.1/lpa/common/LPA_ExtensionV3_4.xsd'
$Out = Join-Path $Private 'candidate-01'
py -3.12 -B test_review.py
if ($LASTEXITCODE -ne 0) { throw 'Review tests failed' }
py -3.12 -B review.py --kb $KB --extension $Extension --out $Out
if ($LASTEXITCODE -ne 0) { throw 'Stop for source review' }
Get-Content (Join-Path $Out 'review.json')
~~~

If the optional inventory or extension is unavailable, omit both the --extension flag and its value. An existing response-fields.json will still be checked and preserved. If an approved copy of the original two baseline references is also available, append `--baseline PATH_TO_BASELINE_KB` to the review command in a fresh run. Only the two pinned baseline files are accepted. The helper matches by stable code and retains alternate source values under baseline_evidence for human comparison. Without them, the helper checks the selected groups against the reviewed fingerprints and retains the local text. It cannot supply absent dictionaries or recover absent comments.

## Interpret results

- The versioned profile checks normalized company names, product codes, affiliate names, explicit primary combinations including blanks, and both error code lists. The helper accepts either company identifiers or the reviewed positional layout. Leading zeroes are significant. A changed name, code, layout, duplicate key or contradictory alias stops the conversion. Investigate the source version. Do not edit expected fingerprints to force a match.
- Secondary columns remain unverified evidence, separate from the primary lookup. No vendor is activated. Review update sheets and effective dates before operational use. Error comments are preserved in JSON. The existing lookup displays a summary.
- The optional extension must match the reviewed hash. Only direct service-detail children are added. Each requires review. The workbook row stays unresolved. No XML import is followed. No entry point, wrapper, manifest or provenance record is regenerated.
- review.json records source and candidate hashes and any baseline disagreements. It grants no approval. Treat any directory left after an error as incomplete. Never merge it into the application.

## Release decision

The original 24-input check still requires its original bytes. These candidates can differ from that baseline. Keep the old manifest and all source copies. The release owner must review any changed references and original response schema set, verify the dependencies and wrapper locally, and issue a separate approved input inventory and matching configuration before use. A missing reconstruction record must never be fabricated for a native wrapper. The client must approve mappings, relationships and exact code changes separately. Keep deployment disabled.

After input approval follow the release precheck, prepare a fresh pack, then run doctor, configured tests and the offline demo. The original prepare.py does not attach the optional response inventory automatically. The approved configuration must explicitly point response_field_reference at that file. Never use a successful mock result as permission to submit.

## Follow-up regression plan

1. Quarantine a completed transaction with no usable loan identity. Preserve prior identifiers and block a new submission until reconciliation. Check the persisted state after restart and verify the mock submit count stays unchanged.
2. Keep unexpected identifiers from an error response out of reusable state. Preserve verified values, error diagnostics and poll-limit handling. Exercise initial and subsequent errors and ambiguous loan roles.
3. Test neither identifier, each alone and both, plus blanks and conflicts. Preserve valid response evidence independently of the request validation rules. Keep the conditional request requirement in force until the source owner confirms any exception.
4. Keep undated vendor combinations under review. Exercise blank cells, leading zeroes, product separation and eligibility before and after confirmed effective dates.
5. Require documented polling units and limits and the per-operation header contract before deployment. Exercise the regression suite, synthetic clients, mock scenarios and independent acceptance checks before issuing an update.
