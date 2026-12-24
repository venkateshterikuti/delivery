# Client onboarding and approval

Start with [agent setup](../03-Installation/AGENT-PRECHECK.md). Commands use shell variables for actual private paths. Run from the extracted folder. Set CONFIG to the external configuration verified by doctor. For a first read without a pack, follow [first contact](../05-Examples-and-Tests/README.md). For a real repository, establish [enterprise change control](#enterprise-change-control) before review.

Use a repository containing the application code and a separate private directory for review files. Run `lpa doctor` first. Keep the native specifications read-only. Operate offline with synthetic or authorized local samples. Use the interpreter that contains this toolkit version.

## Start with the repository

Run this from the configured toolkit. Only the local path is needed for a read-only scan.

```sh
python -B Run.py lpa --config "$CONFIG" onboard "$CLIENT"
```

Review the language, file, function, return line, application variable, inputs and adapter in the result. No application script or test runs. A unique supported site yields a proposal. Incomplete or ambiguous evidence stops selection. Supply `--workflow-file` to select an inspected handler. For complex changes, prepare a same-language `repo-plan` or `workflow-plan` with that handler and pass `--plan "$PLAN"` on both review runs. See [native changes](MOCK_INTEGRATION.md#native-workflow-changes).

## Select the workflow and language

The runtime installation includes Java and C# parsers. A missing parser appears in `diagnostics` and blocks automatic selection. The toolkit does not run Maven, Gradle, MSBuild, application scripts, annotation processors or database queries when inspecting a repository.

Multiple eligible methods are common. Start with `onboard` and read the candidates, then supply both the relative path and exact function name from the chosen row. Keep those arguments on all subsequent onboarding runs. An example from the synthetic C# client follows.

```sh
python -B Run.py lpa --config "$CONFIG" onboard "$CLIENT" --workflow-file Coop.cs --workflow-method Desk.Review
```

The tool uses the selected source language, receiver and variable names. It proposes replacing one return statement, preserving the surrounding application code. Inspect the method, line, gateway and declaration on **Workflow change**, then compare the actual diff. After approval only that plan is eligible. Use `client-generate --repository` before applying the plan when a separate bridge is needed. The standalone `--language` option accepts `java`, `python`, `csharp`, `dotnet`, `.NET` and `C#`, as well as the existing Node languages.

| Language | Automatic proposal evidence |
|---|---|
| Python | Syntax tree with a direct workflow parameter and a declared or locally constructed adapter. Sync and async functions use matching submit declarations. |
| Java | Parsed classes, records and interfaces in local packages. A parameter or constructor-injected interface has a unique matching single-argument `submit` method. |
| C# | Parsed classes, records and interfaces in local namespaces. The adapter declares a compatible `Submit` or `SubmitAsync`. A supported async return uses `await` and a compatible Task or ValueTask result. |
| JavaScript and TypeScript | Simple synchronous function and adapter patterns. These are lexical checks. |

Java and C# proposals require an object constructed or projected from workflow arguments and returned on its own line. The scanner follows local method declarations. Implicitly typed local variables need a locally resolved producer. Inspect the actual framework configuration and method contract. Alternative adapter names, overloaded interfaces, generic dispatch, external libraries, reflection, cross-project visibility, aliases, conditional compilation and complex ORM queries can require a manual plan. The scanner is not a compiler. Use the client's normal approved offline build and test procedure before deployment. Never execute a discovered script automatically.

The inventory excludes hidden, generated and dependency directories, symbolic links and unsupported extensions. Files larger than 1 MiB and detected parse failures are reported for source files. Review a smaller scope for repositories over 20,000 inventoried files. The source fingerprint covers inspected language files and SQL declarations. Client configuration and files outside this inventory need separate review.

Read `workflow-evidence.json` for local calls reachable from the selected function and simple SQL foreign keys. The detailed module index in `repository.json` includes Python annotations, JavaScript and TypeScript declarations, local imports, methods and accessible field names. Use the Source evidence sheet, when present, to locate matching identifiers. A field may have many unrelated uses. The sheet limits examples to five per name. These references never select a catalog key. A partially indexed repository may still contain undiscovered entry points. Review dynamic dispatch, ORM behavior, external packages and unsupported languages separately.

### Routes and data sources

Read `evidence.routes` in the repository scan. A route marked eligible still needs a supported return statement, compatible declared adapter and an unambiguous workflow. The tool recognizes a narrow set of explicit POST handlers.

| Framework | Evidence checked |
|---|---|
| FastAPI | A local FastAPI or APIRouter instance from an import and a single post decorator |
| Django | A single imported require_POST decorator on a function view |
| Spring MVC | PostMapping on a parsed method with a matching import or fully qualified annotation |
| ASP.NET Core | HttpPost on a parsed method with a matching import or fully qualified attribute |

GET, mixed and unsupported recognized routes are withheld. A controller method without an explicit supported POST annotation needs manual review. The scanner can miss inherited routes, aliases, dynamic registration, custom filters, helpers used from several paths and external dependency injection. Check every caller before authorizing an edit. Ordinary functions can still qualify without any web framework.

**Field traces** links direct Python dictionary fields, expression inputs, explicit SQL aliases and simple Java or C# member assignments to source locations. Column evidence can come from a Django db_column, a SQLAlchemy mapped column, a Java Column annotation or a C# Column attribute. A declared table and column must match a unique parsed SQL definition to show its schema file. An expression input can be transformed, filtered or combined. Confirm record ownership, joins and units in the actual application. These traces describe static references and never grant approval. The toolkit executes no SQL or application code during inspection.

## Start and resume

```sh
python -B Run.py lpa --config "$CONFIG" onboard "$CLIENT" --input "$APPLICATION" --out "$REVIEW_DIR"
```

The first run creates a new directory. The client ID defaults to the repository directory name. Use `--client-id` to supply a stable identifier. The optional workflow file is a relative path inside the client repository. The input is a JSON object shaped like the data submitted by that workflow. Do not include runtime-managed identifiers. The command inspects files without executing the application. It identifies the workflow language, writes the repository inventory and discovered types, compares fields against the local catalog, creates a draft and exports `review.xlsx`. Review status is pending and the exit code is 2.

### Compare independent application samples

Use a representative primary workflow output with the expected collections and optional fields. Supply additional normalized workflow outputs using repeated `--sample` arguments.

```sh
python -B Run.py lpa --config "$CONFIG" onboard "$CLIENT" --input "$APPLICATION" --sample "$SECOND" --sample "$THIRD" --out "$REVIEW_DIR"
```

Use the same files in the same order on resume. The comparison binds the ordered sample set by digest. Duplicate samples are rejected. Keep the session private. Optional `--source` and `--origins` describe only the primary input. The secondary samples must stand on their own. The configured graph must work for every household. Each sample is validated separately and the five-borrower limit applies to each application.

Review **Sample comparison**. Fields present in only some samples, type changes, conflicting keys, weak scores or blocked matches are withheld from automatic drafting. Stable proposals use the lowest observed confidence. The workbook retains every observed path for review. An existing client-authored mapping may remain visible for verification. Confirm optionality and missing-value behavior explicitly. The tool does not train a model or retain samples as training data.

Every sample must pass local XML and implemented rule checks before code approval. A failed sample is numbered starting with 1 for the primary input. Use a single reviewed set of validation facts only where it really applies. If client scenarios need different facts or request-specific evidence, keep separate reviews. Never reuse approval between product scopes.

### Generate an ordered XML template

Without a supplied profile, the tool creates an unapproved partial template from eligible high-confidence candidates. It uses catalog paths, request order, selector contexts and the observed collection structure. Inspect `draft.json` and `binding-options.json`. The latter records proposed graph and lifecycle pointers. Null-only fields still need decisions. Empty arrays cannot show item structure. Use representative, authorized samples.

1. Copy `binding-options.json` outside the review directory. Enter the client's `scope_description`. Verify `application_graph` and `lifecycle_sources`. Both client operation and application identifiers are required. If inference cannot distinguish collections, supply the actual pointers following [applicant mapping](MOCK_INTEGRATION.md#applicant-mapping).
2. Supply any required `validation_context` from client evidence. Review applicability for each loan. Do not reuse fixture answers. Under `transforms`, key each rule by its absolute observed JSON path. Only `identity`, `decimal2`, and reviewed `enum` translations with `enum_map` are supported. Missing values fail unless a reviewed optional field specifies `on_missing` as `omit`. The generator never inserts business constants or guesses rounding, units, optionality or enum translations.
3. Start a fresh session with the reviewed options. If the application has both a raw and a workflow shape, supply corresponding sample files from the same application. Omit `--source` if there is only one shape.

```sh
python -B Run.py lpa --config "$CONFIG" onboard "$CLIENT" --input "$APPLICATION" --source "$RAW_SAMPLE" \
  --binding-options "$OPTIONS" --out "$NEW_REVIEW_DIR"
```

With `--source`, the tool compares paths, typed values and record positions in memory. It can compare flat child tables to collections nested under a parent, including duplicate records, using candidate owner keys. The origin report contains paths. The draft records joins and any observed format changes. With generated or existing profiles, the paired-sample check can recognize lossless two-decimal formatting and compact calendar dates reformatted to ISO. This requires a unique same-name column, at least two distinct values of one input type, and a match across the entire column with positions or joined records verified. No extra conversion is applied to the already formatted workflow output. Verify the transformation in the application. Rounding, unit changes, inferred lookup tables and other changes need explicit review. Check `origins.json`, the inferred joins in `draft.json` and the actual projection code. Coinciding sample values cannot prove a transformation. Ambiguous origins require explicit `--origins "$ORIGINS"` alongside `--source`. This JSON maps every observed workflow scalar path to a list of contributing raw paths. The coverage check verifies the listed paths. The client verifies their meaning and the joins.

4. Resolve all workbook rows. Run the same command again to compile the selected keys into `binding-preview.json`. Inspect the generated profile, repeat placement, identifiers, transforms and reviewed decisions. A conflicting scope, repeated target or incomplete graph must be resolved. Inspect `audit-after.json` for missing required catalog entries. Unsupported collection layouts require a custom profile.
5. Only after review, the client copies the verified SHA-256 of the exact preview into **Binding review B1**. The command reports this digest and it can be checked locally with `shasum -a 256` or PowerShell `Get-FileHash`. This extra step binds the approval to the assembled XML design. Complete the named mapping and separate code decisions and resume. Changed selections require another preview. Keep the preview beside the workbook. The generator runs the local sample checks even for mapping-only approval.

### Existing binding profile

Use `--profile "$BINDINGS"` instead of `--binding-options` for an existing client-authored template, with `--client-id` matching its client. See the [synthetic profile](../05-Examples-and-Tests/pilot/profile.json) for structure only. This route preserves the template and requires the named mapping review and any applicable code approval. The additional preview step applies to generated templates.

Repeat **the same command** after the client saves the workbook. The tool preserves the workbook on resume. It compares client, source footprint, field types, origins, seed profile, policy, candidate evidence and catalog. Changes to the code or binding contract require a fresh export. The program does not edit the client repository during these seven steps.

## Read the score

Scores rank candidates. An 85 does not mean an 85 percent probability of correctness. Inspect column H, the candidate details in `suggestions.json` and the workbook's Catalog tab for the source row. All decisions remain blank until the reviewer fills them in.

### Generated onboarding with a collection graph

First, the general suggestions identify possible collections. A second pass uses the reviewed catalog, local request schema audit, graph and application sample. Check the graph yourself. Misidentified collection roles can still point to a plausible field. Start a fresh session after upgrading or changing the evidence.

Filter **Binding evidence** by Action. **No match** needs a manual catalog search or an explained exclusion. **Resolve conflict** needs a check of the source, transformation or target. **Select key** identifies a choice the tool cannot make. **Verify draft** still requires your decision. Use **Mapping review** for answers. A confirmation for a blocked field or an override requires an explanation in column K. An altered or missing evidence table invalidates the workbook.

| Candidate evidence | Points |
|---|---|
| Exact workflow name, exact single upstream name, or a name completed by record context | 60, 54 or 52 respectively |
| Partial overlap | Up to 35, never sufficient for a draft |
| Compatible representation and observed sample passes contract checks | 25 |
| Matching collection or parent | 5 |
| Matching local selector fields, such as the identifier type | 10 in total |

The high threshold is 80. Only fields in the same record scope compete. Matching a selector requires consistent values and record positions, using a unique matching name in the same object. The tool checks observed dates, scale, length and codes against the compiled workbook contract. Code translations come from client options. A valid decimal cannot establish currency, time basis or units.

The generator checks all candidates before displaying the top five. Ambiguous keys, competing source claims, conflicts, a lead under ten points, unsupported formats and unresolved optionality prevent drafting. Displayed scores on blocked candidates are capped at 79. The absence of a graph prevents automatic drafts. Internal lifecycle and relationship paths are reviewed separately. The generated session's `no_candidates` list omits those internal uses.

`schema_exceptions` comes from the configured local request XSDs. The audit reports declaration and parent mismatches and any evidence-backed resolutions. Unresolved findings block onboarding. Reconcile those findings with the source owner before use. Local XML generation and validation remain mandatory. Do not modify the supplied documents to suppress a finding.

### Standalone suggestions and existing binding profiles

The initial name and type comparison uses the following scoring rules.

| Evidence | Points |
|---|---|
| Same set of name tokens | 60 |
| Partial overlap | 39 times the fraction of distinct tokens shared, rounded |
| Strict JSON type match | 25 |
| Conversion or date format needs review | 4 |
| Unknown or incompatible type | 0 |
| Nearest parent matches catalog context or XPath, nearest parent matches term, or ancestor matches context | 15, 10 or 5 respectively, taking one |
| Repeated exact catalog term | Subtract 21 so a repeated term stays below 80 |

A high score starts at 80, medium at 50. A lead under ten points or competing exact source claims caps the best score at 79. The scorer evaluates ambiguity before cutting the candidate list for display. Repeated terms, close scores, competing sources, incompatible types and uncertain conversions block drafting even when the requested score cutoff is lower. This initial comparison leaves units, codes, applicability and business meaning to review. The selected key in J may come from a template even when the first suggestion in C differs. Review both.

## Resolve every field

Use the Mapping review sheet. A 100 score never sets a decision. Review source and origin paths in B and M. Look at the existing mapping inventory and filter the Catalog sheet by term, UID, context or XPath. Use a full key to distinguish repeated terms.

| Column I | Column J | Column K |
|---|---|---|
| confirm | Verify or paste the exact catalog key | Explain manual matches outside the suggested list |
| relationship | Clear | Confirm a borrower, job or ownership reference derived from the application graph |
| lifecycle | Clear | Confirm an identifier configured in lifecycle_sources |
| exclude | Clear | Explain why the field is unused |

With a generated template, select the exact catalog key for each XML field, even when there is no suggested key. Explain manual choices. The compiler builds the target nodes from the reviewed selections.

With an existing client-authored profile, a manually selected key can fill an empty binding when the template already references one unique unreviewed mapping for that field, with a rationale, no source, override or constant, and a compatible enclosing collection. The importer derives the relative pointer from that scope. It never inserts XML nodes or guesses between competing scopes. A decision with no usable target remains unbound. Resolve the template or source conflict and obtain a fresh review.

For a client with two application identifiers, an example profile section is `"lifecycle_sources": {"application_id": "$/loan/key", "submission_id": "$/operation/key"}`. Configure real pointers from the application. See [applicant mapping](MOCK_INTEGRATION.md#applicant-mapping) for structural relationships.

## Approval and downstream use

The client enters their name in D1 and sets B1 to APPROVED or REJECTED. Each required row needs its own decision. Keep source paths, reference sheets, the review ID and other evidence unchanged. The client name is a local attestation. It does not authenticate a person or provide a digital signature.

Review `review-state.json` and `audit-after.json`. A pending, rejected, incomplete, inconsistent or unbound review cannot issue approval. The command returns exit code 0 and `approved.json` only when the complete audit and profile checks pass. A fresh export is required for earlier workbook formats. Keep approved profiles with their exact saved workbook at its original path. Reimport after any workbook edit. Old files may still exist on disk, so rely on the current status and verification.

XML generation, mock submission and bridge generation check approval for client profiles. A changed profile, changed or missing workbook, or a new input path or type blocks reuse. The client review covers the mapping contract. Per-loan evidence and schema checks still apply. Only isolated bundled synthetic workflows can run without client review. They cannot authorize client changes.

## Approve and apply the code change

When a plan is available, compare `workflow.diff` against the original and proposed file contents in `plan.json`. Review all destinations. The **Workflow change** sheet lists the plan identity, diff hash and affected files. Record a separate decision in B1. Approval on **Mapping review** alone permits no edits. A pending or rejected code decision leaves `can_apply` false even if the mapping is ready. If there is no plan, start a new review with a plan to request code approval.

Repeat the same onboarding command. When both approvals are present, the tool builds XML for the provided sample in memory and checks it locally. Correct failed checks before applying. Inspect `review-state.json` and any `sample-validation.json`. Keep the review directory intact. Local checks cover only implemented rules. They cannot establish service acceptance.

When `can_apply` is true and the client has authorized the repository edit, run this command once.

```sh
python -B Run.py lpa --config "$CONFIG" repo-apply "$CLIENT" --review-dir "$REVIEW_DIR"
```

This verifies the repository, saved workbook, approval, plan and diff, then applies the exact changes and writes `receipt.json`. The original file contents remain in the plan. Inspect the diff on disk and run the client's reviewed offline tests. The tool does not run arbitrary project commands, supply missing adapters or contact a service. A changed source tree needs fresh review for subsequent changes. Older sessions need a fresh export for this flow.

The standalone `map-review-export` and `map-review-import` commands support workbook-only reviews with the same decision rules. They cannot approve a repository change. For repository-bound drafts use `onboard` throughout. A command-line yes cannot replace client review. Treat the workbook, profile, source inventory, plans and review artifacts as private local material.


## Optional signed code approval

By default the named workbook attestation and binding checks remain mandatory. For an additional identity check, install the `signing` extra from an authorized wheelhouse. An administrator can set `code_reviewers` in the trusted local toolkit configuration to a JSON object mapping each exact reviewer name to their 32-byte Ed25519 public key as 64 hexadecimal characters. Never put a private key in a configuration file or a review directory. Empty or malformed lists stop the operation. Never let the application under review select the trusted configuration, keys or executable.

After workbook approval, binding review and successful local validation, a configured session reports `SIGNATURE_REQUIRED`. The reviewer checks the proposed files, plan ID, workbook, digest and both authorized actions in `approval-request.json`. Using the institution's external signer, sign the exact file bytes with Ed25519. Keep the raw 64-byte detached signature in `approval.sig` beside the request. Do not reformat the request or encode the signature as text. Repeat the same onboarding command. Verification runs again for application and rollback. A changed trust list, workbook, request or signature blocks code changes.

This policy protects toolkit code edits. It does not authenticate workbook-only decisions, establish a person's identity independently of key provisioning, or prevent a local administrator from replacing the software or configuration. Keep configuration and artifact permissions under separate administrative control. The policy is optional and this distribution contains no trusted client keys.

## Preview and reverse a change

The application receipt records the reviewer, verification method, plan and approval IDs, UTC time, file modes and hashes. Preserve it with the original plan, review state and signed artifacts. Run the following command to check a rollback without changing files.

```sh
python -B Run.py lpa --config "$CONFIG" repo-rollback "$CLIENT" --review-dir "$REVIEW_DIR"
```

Review both the files to restore and the files to remove. Only when authorized to reverse that exact change, use the returned plan ID.

```sh
python -B Run.py lpa --config "$CONFIG" repo-rollback "$CLIENT" --review-dir "$REVIEW_DIR" --confirm "$PLAN_ID"
```

For a custom apply receipt, add `--receipt "$RECEIPT"` to both rollback commands. Source changes or missing review evidence block reversal. Preserve later work and reconcile manually if needed. Successful rollback restores the prior contents, removes only unchanged files added by the plan, and links `rollback.json` to the original receipt. A new application requires a fresh session. Empty directories may remain. File modes are checked on POSIX systems. Receipt publication needs local hard-link support. A failed publication attempts to restore the source changes under the repository lock.

Local receipts detect accidental changes. They are not an immutable audit service. Archive them using the institution's access-controlled retention process. Keep backups for machine crashes, concurrent writes, unsupported filesystems and failures during restoration.

## Evidence and dashboard

Start a fresh session when upgrading. Open `dashboard.html` from your private review directory. It is a local snapshot refreshed by onboarding. Search paths and definitions, filter unresolved items, and expand rows for evidence. The displayed score belongs to the suggested key even when the reviewer selects a different key. A reviewed row means the tool recorded a decision. Authorization still depends on the complete workbook, binding preview, plan, samples and any configured signature. Rerun onboarding after saving the workbook. Use the latest receipts for apply and rollback status. Never use an old snapshot as approval.

The **Definition matches** sheet uses the local catalog's workbook terms, definitions and context for unresolved fields when a borrower graph is available. It ranks shared terms by frequency, limits results to the same collection and excludes known schema conflicts. Check the original workbook row. A lead never fills a decision or increases the binding score. If a match is missing, use a reviewed catalog key and rationale or document a valid exclusion. Resolve missing required data upstream.

**Field traces** lists operations and column reads when visible in supported Python expressions, including simple local assignments and conditional expressions. Java and C# also retain parameter reads through single-write locals, calls, arithmetic and conditional expressions. This is static analysis. Verify branches, helper functions, units, rate sources and rounding with the client. For a raw export paired with a normalized workflow capture, use `--source` and supply `--origins` when transformations prevent an exact match. The origins JSON maps each workflow pointer to a list of raw pointers and must account for all observed raw fields. For one or two inputs at matching indices, the tool checks exact proportional changes, sums, differences, products and quotients with at least three different results. See **Binding evidence**. These observations cannot prove a join, infer a production exchange rate or authorize a formula. The reviewed application remains responsible for business calculations.

## Native field extraction and request XML

After client approval and successful sample validation, before applying the plan, run the following from the toolkit with your approved paths. Include the same configuration used for onboarding.

```sh
python -B Run.py lpa --config "$CONFIG" client-generate --native \
  --repository "$CLIENT" --workflow-file "$WORKFLOW_FILE" \
  --profile "$REVIEW_DIR/approved.json" --out "$FRESH_EXTERNAL_DIRECTORY"
```

This produces a source library and hash manifest outside the repository. Review the generated source and manifest through normal client change control before adding them to a build. This command does not install files or edit the application. For Java 21 use `ApprovedProjection.project(Map<String,Object> data, Path review)` with lists for arrays. For .NET 8 use `ApprovedProjection.Project(JsonElement data, string review)`. Supply the captured workflow object and the protected review directory. Neither method launches Python. Return rows contain catalog key, concrete JSON pointer including record indices, and formatted value. Treat them as sensitive. Keep the review files private and intact. Encoded binding strings in source are reversible.

The library checks file fingerprints, reviewed shapes, borrower count and links, ownership, and approved identity, enum and exact decimal conversions. Supply amounts as strings or integers. Native decimal formatting supports plain decimal notation with up to 26 digits per part and refuses rounding. The library rejects unsupported floating-point shapes. A rollback marker or changed review file blocks projection. The library cannot detect a replaced application binary or a stale copy of the entire review directory. Protect deployment artifacts and use the current session.

The same source library now includes Java `ApprovedProjection.buildXml(data, review, storedLoan, storedCase)` and C# `ApprovedProjection.BuildXml(data, review, storedLoan, storedCase)`. These produce UTF-8 XML bytes from the approved ordered tree and current application. Pass nulls for the initial request. For resubmission use only identifiers retrieved from the protected transaction state for that same application. The caller is responsible for this lookup. Never copy values from a sample into client code.

Treat the result as **unvalidated**. The native builders check their pinned review files and use the same projection checks. They cannot independently verify the deployed application, an external live service contract, or ownership of stored transaction identifiers. Use the shared Python runtime for state, local XSD and business checks, mock submission and response handling. Check the actual XML bytes with the local validator and approved per-loan context before use. Keep the full workflow object available for the shared runtime. The default bridge is unchanged. No service connector or connectivity test is generated.

## Service evidence

Use a fresh review after upgrading. The scan reports `evidence.service_candidates` and writes `service-candidates.json` in a new review if it finds leads. The managed scanner looks for one reachable method writing the returned object and another reading the same member from a parameter of the same resolved local type. This is a suggestion. It does not establish message delivery. Inspect the code, actual contracts and data ownership before accepting any links. Overloads, reflection, service containers and generated models may need manual inspection.

To include a declared connection, provide `--service-map "$CONTRACT"` with the scan or throughout a fresh review. Use a client-controlled JSON array with one object per connection. Each producer is an array of repository-relative file, qualified function and projected output. Each consumer is an array of repository-relative file, qualified function, parameter and read member. The following is a format example for a fictional client.

```json
[
  {
    "producer": ["Ledger.java", "Ledger.convert", "net"],
    "consumer": ["Intake.java", "Intake.prepare", "balance", "net"]
  }
]
```

Both endpoints must have unique local declarations in the inventory. The consumer must be reachable from the selected workflow, either locally or through another declared connection. The producer must have one visible projection for that output. Cycles, missing projections, unused links and competing producers block the declaration. No service, broker, database or client process is queried. A declaration can bridge different field names or languages. Verify the transport contract separately.

Inspect **Service lineage** in the workbook and expand the corresponding field in the dashboard. Hop numbers start at the named output. The report lists contributing members, operations, and unambiguous local SQL evidence where present. An operation list does not establish order of evaluation or rounding. Keep the source contract and its `service-contract.json` review snapshot available. Edits to the declared connections require a new review. Neither a declaration nor a candidate authorizes a mapping or code change.

## Compare an approved baseline

Use the same repository location and trusted configuration. Run the following command after changes or from an authorized local build step. It can also run before applying a plan. A verified apply receipt accounts for the exact approved edits.

```sh
python -B Run.py lpa --config "$CONFIG" repo-compare "$CLIENT" \
  --review-dir "$PRIOR_REVIEW" --input "$CAPTURE_ONE" --input "$CAPTURE_TWO"
```

Supply `--receipt` for a custom apply receipt. Each optional input is a complete workflow capture. The comparison checks source and SQL hashes, catalog identity, the service contract if declared, and supplied samples against the old reviewed bindings and local validation. It reports paths and findings without retaining sample values. Without samples it only checks the baseline files and review evidence. Untracked data files, runtime state and behavior outside the scanned source cannot be compared. Exit 0 means no drift detected in the checks run. Exit 2 requires investigation. Correct unavailable evidence before interpreting a result.

To include the comparison automatically while onboarding a changed workflow, add `--baseline-review "$PRIOR_REVIEW"` to the normal onboarding command with a separate fresh output directory. Use the same flags when resuming. See `regression.json` and the **Regression** sheet. Resolve issues and repeat approval for the new plan. Prior reviewer decisions never carry forward. Comparison never edits client files or grants permission to apply. There is no background watcher.

## Framework and database evidence

Start a fresh review after updating the scanner. The **Injected services** sheet lists statically visible dependencies, including imported Spring Autowired fields, ASP.NET Core controller primary constructor parameters and FastAPI Depends annotations. Confirm the selected implementation, scope and registration in the client application. Routing and adapter checks still apply. The scanner never creates a service instance or loads the application.

The **SQL joins** sheet covers simple unquoted SQL files with explicit equality predicates and aliases. Each join is compared with locally declared foreign keys, including composite keys in either direction. Investigate missing predicates, ambiguous references and unverified joins before accepting a mapping. Matching all columns in a declared key does not establish uniqueness, business intent or runtime behavior. Dynamic SQL, nested queries, quoted names and arbitrary expressions need separate inspection. No SQL runs during discovery.

## Optional confidence calibration

Use distinct client groups for training and holdout. Obtain independent labels before looking at suggestions. Supply a JSON object with arrays named `train` and `holdout`. Each case has a distinct `group`, a normalized workflow object in `sample`, and a `labels` dictionary mapping each nonstructural source pointer to a string workbook UID or null if no catalog field applies. An optional `options` object can supply reviewed graph and lifecycle pointers. Keep the dataset private.

```sh
python -B Run.py lpa --config "$CONFIG" confidence-fit --client-id "$CLIENT_ID" --dataset "$DATASET" --out "$NEW_MODEL"
```

The fitter reruns the scoped mapper, pools adjacent score groups into monotone estimated match rates and adds one success and one failure per distinct training score before pooling. Fields with no candidate are counted separately. The Brier score measures squared error on held-out top choices. The comparison uses the original rank divided by 100 as a baseline. Lower is better. Add `--calibration "$NEW_MODEL"` to a new onboarding session and repeat it on resume. Use the same client ID during onboarding. Refit older models. Review rejects a different client, a changed model fingerprint, an overlapping sample, a different policy or catalog, and a model without observed holdout improvement.

The **Calibration** sheet and dashboard display estimates for the closest fitted score band alongside its training count. They never modify candidate ordering, blockers, prefilled keys or approval requirements. A fingerprint detects accidental changes. Verify the dataset, model origin and sample independence separately. Retrain for the target client population and mapper version. Small or unrepresentative samples cannot establish a production probability.

## Interactive signed review

Configure trusted Ed25519 public keys as described above before creating a generated-binding review with a workflow plan. The local dashboard then includes a decision panel. Workbook-only sessions continue to use the workbook. Avoid mixing direct workbook edits and staged exports in the same session.

1. Expand each field, choose a decision, select the exact catalog key where applicable and explain exclusions or overrides. A blank decision stays unresolved. Review both the mapping and `workflow.diff`. Enter the configured reviewer name. Export decisions to a protected location. This file is an unsigned proposal.
2. Stage the proposal with the command below. It updates the decision cells of `review.xlsx` and appends a hash-linked event in `review-history.json`. A stale export, unauthorized reviewer name or missing field blocks staging. Repeat the original onboarding command to validate and refresh.
3. After reviewing `binding-preview.json`, enter its exact SHA-256 in the refreshed panel. Export again, stage the new file and repeat onboarding. For partial work, keep the review pending. Approval of the whole plan requires explicit approval of both mappings and workflow.
4. Verify the workbook, preview, history, samples and source diff before signing the exact `approval-request.json` externally. Keep private keys outside this tool. Supply the detached signature in `approval.sig` and repeat onboarding. Only a successful signature check authorizes this signed plan. Preserve the history and generated receipts. A new editing session is required after a signature request is issued.

```sh
python -B Run.py lpa --config "$CONFIG" review-stage \
  --review-dir "$REVIEW_DIR" --decisions "$DECISIONS"
```

The staging log identifies the proposed reviewer and decision counts. The signature authenticates the final approval and binds the history digest. Earlier keystrokes and individual edits are unauthenticated. Preserve local files in an access-controlled audit system. If staging is interrupted or evidence changes, reconcile against a backup and start fresh. The toolkit does not provide a remote identity or archival service.

## Native policy checks and local transactions

Regenerate the Java or .NET library from a current approved profile using `client-generate --native`. The library now checks projected nonblank values, compiled enumerations, supported formats, dates, lengths, decimal scales, subject lien priority, selected role and employment contexts, and supported collection and relationship limits. Client values come from the current workflow and reviewed mappings. The native checks cover a subset of policy. Continue to validate XML against the local XSD and the shared full business checks before relying on the result. Review external facts separately.

Java uses `ApprovedProjection.prepare(data, review, directory, resubmit)` and `complete(data, review, directory, resubmit, digest, loan, caseId)`. C# uses `Prepare` and `Complete` with the same parameter order. Use a dedicated, pre-existing, private local directory for each installation and profile. Keep the state separate from the repository and review directory. Java and .NET use different storage formats. Never use the same directory across runtimes.

- Prepare derives application and operation keys from reviewed pointers. It locks per application, builds XML and persists a pending operation with the XML digest. An exact retry returns the same bytes with the replay flag. Do not treat a replay as permission for a second submission.
- After independently validating the result and matching the operation, complete it using the same input and digest plus identifiers from the authorized saved or mock response. A later resubmission needs a new operation identifier and explicit resubmission flag. The library restores prior transaction identifiers automatically.
- The journal rejects conflicts, mismatched receipts and completed operation reuse. The journal contains sensitive identifiers and hashes. Use protected storage, backups and a retention policy. It is single-machine state without distributed coordination or authenticated storage. Never discard an unresolved pending operation to force another submission. Reconcile interrupted operations against retained evidence.

These methods are offline. They do not send, poll or retrieve responses. The current default mock bridge still uses Python transaction management.

## Dependency and relationship evidence

Start a fresh review after upgrading. The read-only scan returns `evidence.graph`. Onboarding saves `dependency-graph.json` with a stable graph ID, indexed source paths, labeled edges, unresolved imports and ORM declarations. The **Dependencies** and **ORM relationships** sheets show up to 1,000 rows each when evidence exists. Confirm key ownership, optionality and cardinality in source. Ambiguous and unresolved targets remain review items. No relationship authorizes a join or changes a mapping.

Follow edges from the consuming file to its dependency. The selected workflow has distance zero. `workflow_dependencies` gives shortest file distances to referenced files. `workflow_dependents` shows reverse reachability for change impact review. Cycles and unrelated modules are retained. Reachability includes imports and declarations even if they are never used at runtime. Only validated client service maps supply declared service edges. An empty edge list does not prove isolation.

The scanner recognizes local imports, resolvable calls, managed types, literal .NET project references, nearby project files, SQL foreign keys and selected ORM declarations. These include SQLAlchemy column foreign keys and relationships, JPA field relationships with join columns or mapped inverses, and EF ForeignKey and InverseProperty attributes. Dynamic dispatch, convention-only relationships, fluent mappings, build conditions, generated code and external services require separate evidence. No client code, build script, database or network service runs during discovery.

## Enterprise change control

An institution administrator must control the toolkit, configuration path, execution environment and permissions to edit the repository. Use the signing library included in the runtime requirements. Set the following in the trusted configuration before starting onboarding.

| Setting | Required value |
|---|---|
| `approval_mode` | `enterprise` |
| `code_reviewers` | Object mapping authorized reviewer names to 64-character hexadecimal Ed25519 public keys |
| `build_verifier` | A separate 64-character hexadecimal Ed25519 public key controlled by the build verifier |

Use the same trusted configuration on every command. Do not accept configuration from the client repository. Keep both signing keys outside the toolkit. Standard mode remains available for existing workflows. It requires client review and enforces signing when reviewer keys are configured. Enterprise mode additionally requires an independent build signature. Changing the approved build key requires a fresh session.

Complete workbook, binding and signed code approval first. A successful enterprise review writes `approved.json` with `build_required` in the review state. This enables authorized export for testing. The dashboard snapshot keeps apply blocked pending build evidence. The final apply command checks current evidence and records the outcome in its receipt.

### Trial and build verification

Prepare a fresh private directory outside the client repository and review. The first command creates it. The second rechecks a clean trial before testing.

```sh
python -B Run.py lpa --config "$CONFIG" repo-trial "$REPO" --review-dir "$REVIEW" --out "$TRIAL"
python -B Run.py lpa --config "$CONFIG" repo-trial "$REPO" --review-dir "$REVIEW" --out "$TRIAL" --check
```

1. Inspect `trial.json`, `baseline/` and `candidate/`. Confirm the exact plan, source hashes and approval ID. The trial contains inventoried language sources, SQL and selected build descriptors including .NET project files, Maven and Gradle descriptors, pyproject.toml, requirements.txt, package.json and tsconfig.json. Protect them as sensitive client source. A trial excludes unindexed resources, installed packages and ordinary data files. Supply missing dependencies and test resources separately in the controlled build environment. An incomplete scan blocks export.
2. In isolated offline build workers, run the institution's trusted build and existing tests on both snapshots. Use separate scratch directories for generated artifacts. Verify the selected workflow, unchanged channels and synthetic data capture. Run any additional integration tests on the candidate. The toolkit never runs arbitrary repository commands. Verify the trial ID against the approved review using `--check` before trusting or signing results.
3. Have the trusted build verifier create `build-results.json` in the review directory using the structure below. Use the actual trial ID and executed test identifiers. The following is a shape example only. Both builds must succeed with zero failures and nonempty, unique passing test names. Every baseline test must also pass on the candidate. The verifier is responsible for completeness and authenticity of the executed suite.
4. Sign the exact UTF-8 JSON bytes with the build verifier's Ed25519 private key outside the toolkit. Save the raw 64-byte signature in `build-results.sig` beside the results. Do not change formatting after signing.

```json
{
  "purpose": "lpa-build-results-v1",
  "trial_id": "<verified trial ID>",
  "baseline": {"compiled": true, "passed": ["<existing test ID>"], "failed": 0},
  "candidate": {"compiled": true, "passed": ["<existing test ID>", "<integration test ID>"], "failed": 0}
}
```

Apply only after reviewing the verified results. The command recomputes the trial identity from the current source and reviewed plan, verifies both signatures and refuses stale or failed results.

```sh
python -B Run.py lpa --config "$CONFIG" repo-apply "$REPO" --review-dir "$REVIEW"
```

Retain the entire review directory, signed build results, original inventory, receipt and trusted configuration. Comparison and rollback recheck the signed evidence. The receipt distinguishes external test evidence from execution by the toolkit. It does not establish live service acceptance.

## Measuring mapping quality

Use a separate labeled export for evaluation. Keep these groups out of training. Each group needs a distinct `group` name, a representative `sample` object and `labels` mapping each nonstructural source pointer to a catalog UID string or JSON null for no mapping. Supply `options` for unresolved graphs. Omit borrower and employer keys used for structural relationships.

```sh
python -B Run.py lpa --config "$CONFIG" mapping-benchmark --dataset "$LABELED_CASES" --out "$NEW_REPORT"
```

The report counts distinct paths per group. Draft precision measures correct drafts among proposed drafts. Correct mappable coverage counts correct drafts among all labeled mappable paths. Top accuracy also evaluates low-confidence leads. Inspect wrong keys, abstentions, unmatched false matches and fields without candidates separately. Undefined rates are null. The report does not contain sample values or grant approval.

## Terminology and field lineage

Start a new review with the trusted configuration. Original sample content and order now contribute to review identity even for one sample. A changed sample requires a fresh directory. Protect the captures and use authorized synthetic or de-identified records.

For institution-specific terminology, supply `--glossary "$GLOSSARY"` on each onboarding invocation with generated bindings. The JSON object maps **observed workflow pointers** to plain expanded terms. Use the same wildcard paths as the workbook. An illustrative glossary follows.

```json
{
  "$/people/*/streams/*/qualPay": "Current income monthly total amount"
}
```

The optional `glossary` object in binding options has the same format. Choose one location. For a separate file, retain it at the reviewed location. The tool checks its content identity during approval and apply. A changed or unavailable glossary blocks use of that approval. Select a fresh session when changing terms.

- **Terminology** lists inferred abbreviations and explicit expansions. Abbreviations are derived from catalog words and initials. An inferred abbreviation alone cannot prefill a binding. A client expansion can propose a draft after scope, format, sample and competing-name checks. A glossary cannot authorize a decision, set a loan value, supply a missing field or convert units. Check the actual catalog definition and business context. Keep ambiguous fields unresolved until the client selects a valid key and gives a rationale. Exclusions require a reason.
- **ORM details** reports supported literal SQLAlchemy composite foreign keys and locally declared type decorators, JPA join-column pairs and converters, and direct EF Core entity configuration chains. **ORM key checks** compares supported SQLAlchemy column pairs with unambiguous local DDL. Check partial, unresolved and conflicting keys manually. Dynamic declarations, provider conventions, arbitrary expressions and converter implementations remain outside the static analysis.
- **Draft lineage** shows the current proposals. After workbook decisions, inspect `field_lineage` in `binding-preview.json` before approving its digest. Rows contain the workflow pointer, declared SQL source, code references, observed operations, approved transform, field key, complete XML selector and evidence status. Multiple rows can contribute to one value. Operations are evidence of syntax and converter names. They do not establish execution order, rounding or financial meaning. The destination reflects the selected catalog context. The source is a static lead even when a local schema corroborates the column. Ambiguous or missing projections remain visible. Verify actual data movement with authorized capture pairs.
- The dashboard shows the original draft alongside client decisions. The final binding preview is authoritative for the selected mappings. Verify catalog context and ownership on every repeat. The client still approves the workbook, exact binding preview and workflow diff. In enterprise mode, separate reviewer and build signatures are mandatory.

## Generated integration checks

After approval, export a clean trial as described above. Prior trials cannot supply the generated checks required for a new enterprise apply. Keep prior sessions and receipts for audit and exact rollback. The trial now includes a `contract` section in `trial.json` and a native capture check for supported Python, Java, .NET, JavaScript and TypeScript workflows. These files are outside the client source snapshots. The contract records test identifiers, the approved shape's graph pointers and the ordered sample fingerprint. The native source contains a digest without sample values.

1. Run `repo-trial --check` on the pristine export. Build and test **copies** in an isolated offline environment. Keep build products outside the original trial. Run the original workflow and the modified workflow on the same inputs. Use an in-process capture port for the candidate. Save separate UTF-8 JSON files containing each normalized baseline object and the matching object delivered to the port. Remove only the capture envelope. Preserve types, relationships, amounts, collection order and identifiers.
2. Supply one `--pair` per reviewed sample in its original order. The example uses two pairs. The optional `--native-inputs` directory must be fresh, private and outside the review, source and trial. It contains full sensitive test records. Apply the client's retention policy.

```sh
python -B Run.py lpa --config "$CONFIG" repo-test "$REPO" --review-dir "$REVIEW" --trial "$TRIAL" \
    --pair "$BASELINE_ONE" "$CAPTURE_ONE" --pair "$BASELINE_TWO" "$CAPTURE_TWO" \
    --native-inputs "$PRIVATE_TEST_INPUTS"
```

3. Check the returned trial ID, sample count and passing test identifiers. The tool verifies the approved snapshot and captures, builds and validates local XML, and tests invalid permutations on private in-memory copies. Cases depend on the reviewed graph and observed data. They can include empty or excessive borrower lists, duplicate borrower or employer identities, duplicate account owners and missing income indicators. These negative cases exercise the toolkit's relationship checks. Use application tests to verify how the client itself handles invalid data.
4. In the isolated build worker, execute the generated native check against `baseline.json` and `candidate.json` from the private test directory, in that order. These arrays are canonical UTF-8 JSON. Do not reformat them. Use Python 3, Node with the corresponding module support, Java 17 or newer, or a standalone .NET 8 console project containing the generated C# source. A successful check exits zero. Verify that a deliberately altered synthetic copy fails.
5. The build verifier must independently confirm the actual builds, original tests, capture provenance and generated test runs. Include all passing generated test IDs from the trial contract in the candidate's signed results. Only add `contract/native-captures` after executing the generated native test successfully. Missing required test IDs block enterprise apply. The CLI never executes unknown client code. Signed results attest to the verifier's work. Capture equality alone cannot establish which application produced the files.

No live service traffic is involved. Standard mode still requires explicit approval. A passing report cannot substitute for client authorization, complete business-rule review or service acceptance.

## Assistance and repeat onboarding

The read-only scan includes `evidence.model_modules`. Each row gives a file outside the resolved dependency graph, its similarity to the workflow and shared terms. Inspect these suggestions for relevant code that static tracing could not connect. They never establish a dependency or select a workflow.

Open `dashboard.html` and start with **Open questions**. Selecting a path reveals that field's evidence. `clarifications.json` records the same questions. Rerun onboarding with the original arguments after importing or saving answers to refresh both. Review rejected answers, ambiguous meanings, unexpected types, missing data, client calculations and conditional facts. Supply new graph, scope or validation evidence in a fresh directory. For an unmatched field, select a valid catalog key with justification or explicitly exclude the unused field and explain why. A short or empty question list still requires all client decisions.

**Local matches** ranks unresolved fields within their record scope. A local TF-IDF model uses words and character trigrams from catalog terms, definitions and traced identifiers. The module search uses indexed declarations. These are separate similarity searches. They use no remote model or persistent training store. Similarity measures textual overlap, carries no probability interpretation and never raises a mapping score or selects a binding. Confirm meaning with the application owner, especially where several contexts share one name.

### Observe transformations

For authorized local captures, provide one upstream JSON object for each workflow output in matching order. This option accepts a partial projection over the same parent paths. The existing `--source` option still supports strict lineage for the first capture.

```sh
python -B Run.py lpa --config "$CONFIG" onboard "$CLIENT" --input "$FIRST" --sample "$SECOND" \
  --observe-source "$BEFORE_FIRST" --observe-source "$BEFORE_SECOND" \
  --binding-options "$OPTIONS" --out "$NEW_REVIEW"
```

The **Conversions** sheet reports observations without storing input values or codebooks. Arrays need unambiguous keys from the client graph at every level. A repeated or missing employer reference, including multiple income items for one job, suppresses comparisons in that array. This limitation affects discovery only. The ordinary application graph and mapping checks still handle multiple income items. Check upstream field names, keyed coverage, units, direction, code translations, rounding and date order against client code. Preserve the original observation files privately for review and use. Their content digest is checked again before an approved change or submission.

Discovery can identify numeric representation, proportional changes, supported calendar layouts, repeated one-to-one code translations and exact binary arithmetic. It limits unary searches to 64 sibling inputs and binary searches to 16, requires variation and flags competing explanations. Exact source paths take precedence. A **Calculation inputs** sheet separately summarizes arithmetic in resolved draft projections, even without sample pairs. Inspect the detailed route in the binding preview. Confirmation of the normalized workflow output is distinct from changing upstream business logic. Discovered patterns never generate executable rules. Provide any needed explicit XML transformations through reviewed binding options.

### Start a new session from an approved baseline

Add `--baseline-review "$PRIOR_REVIEW"` to a fresh onboarding invocation for the same repository. Keep all evidence available. The prior approval, inventory, signatures where configured and any apply receipt must verify. Compare **Regression** with **Previous work**. Unchanged confirmed keys may be proposed again. Earlier exclusions and structural uses appear for reference. Enter fresh decisions and any required explanations. Previous comments, reviewer identity, decisions, preview approval and signatures are never copied into the editable answers.

Changes to the resolved workflow or shared binding settings can reopen every field. Path-specific evidence, glossary terms and transform changes can reopen individual rows. Older sessions without field fingerprints reopen conservatively. Retention compares review evidence, not the equality of every client value. The full ordered sample set remains bound to the new session. Static analysis may miss dynamic dependencies, so review the entire diff, repeat sample checks and obtain new client approval. Enterprise mode additionally requires the approved reviewer and independent build signatures.

## Migration and evidence

Start a fresh session when the policy identity changes. Do not copy approvals, sign-offs or calibration reports from older versions. Keep the older toolkit with any existing applied plan for its exact authorized rollback. Keep the local workbook, original catalog, schemas and existing configuration. No knowledge base rebuild or client data transfer is needed for the reviewed 6.1.00 input pack.

Run `python -B Run.py lpa --config "$CONFIG" doctor`, then `python -B Run.py lpa --config "$CONFIG" audit-schema --out "$NEW_AUDIT"`. The audit distinguishes direct matches, resolutions and open findings. The interpretation is bound to the reviewed source identity. The original catalog values and keys remain available for comparison.

- For UID 107, the final XPath component, container hierarchy, illustrated XML and XSD agree on the singular per-change rule. The ARM condition still applies.
- For UID 499, the matching form and enumeration entry provide the schema spelling. The row remains unused. A valid declaration alone does not authorize a binding.
- A changed input requires reconciliation and policy review. Do not suppress a discrepancy by editing the workbook or repinning a hash.

Inspect **Contract evidence**, **Contract cross-checks** and **Business flow**. The last sheet shows static branches, fallbacks, candidate implementations of typed dependencies, and supported SQL view and procedure projections. Inspect the active registration before relying on a dispatch candidate. Dynamic queries, multi-statement joins and unresolved dependencies require manual confirmation. Static evidence never executes a service or a query.

### Review transformations before generating code

Use the existing path-keyed `transforms` object in a client-specific copy of `binding-options.json`. Source paths must appear in the authorized samples. The following choices are supported across Python, Java and C#.

| Operation | Inputs and behavior |
|---|---|
| `identity`, `decimal2`, `enum` | Keep the original representation, format exactly to cents, or translate by the approved `enum_map`. Unknown codes fail. |
| `date_iso` | Supply `basis` and `layout`. Choose from `yyyymmdd`, `mm/dd/yyyy`, `dd/mm/yyyy`, `yyyy/mm/dd`, or `dd-mm-yyyy`. Invalid calendar dates fail. |
| `amount_ratio` | Supply `basis` and a `ratio` array containing the approved positive integer numerator and denominator. The result must be exact to cents. Use the client's documented frequency and units. |
| Conditional supplement | Within `amount_ratio`, optionally provide `add_when` as an array containing a sibling boolean field name and a sibling amount field name. The supplement is added before scaling only when the flag is true. Both inputs are validated on the current record. |

Approve each calculation-only source as **operand** with an empty XML key. Review the rule, input fields, purpose, missing-value policy and destination in the **Conversion rules** sheet and binding preview. Inputs use integer values or decimal strings with up to 15 whole and 6 fractional digits. A configured ratio applies to every instance of that path. Normalize varying periods or currencies in the client workflow before applying a common rule. An absent optional value can use `on_missing` set to `omit`. Null values, incomplete calculation inputs and rounding needs require correction.

Keep the original onboarding arguments, including `--binding-options`, on resume. All source decisions, binding preview hash, client name, scope, mapping and workflow approvals and sample checks remain required for generated edits. Enforce separate reviewer and build signatures with enterprise configuration. The Python adapter uses the shared toolkit. Generate approved Java and C# projections with `client-generate --native`. Validate final XML with the shared checks. No generated module performs live submission.

### Confidence and client isolation

**Score details** separates lexical meaning, type evidence, available lineage and transformation evidence. A conflict can remove context and selector credit. Candidate reasons show why alternatives were set aside. A client's historical choices and calibration are advisory and do not grant scoring credit or approval.

Use `--learn-review "$VERIFIED_SESSION"` during a fresh onboarding, repeating it for distinct current approvals for the same client ID and repository. Keep the same flags on resume. Use `--baseline-review` separately to compare changed sources. Learning validates approval artifacts and considers only unchanged path fingerprints. **Client history** shows selection or exclusion counts and conflicting votes. It never copies reviewer notes or decisions. Keep reports and training sets private. Use independently labeled train and holdout groups and separate current samples. A locally computed reliability estimate has limited meaning outside those groups.

## Mapping evidence

Start a fresh review after upgrading. The scoring version is included in review fingerprints and calibration models. Refit optional calibration on independent samples for this client. Omit it if the held-out score fails to improve. Keep the previous toolkit and session together for rollback of previously applied plans.

- **Database column names** can lose word boundaries. A fully uppercase or lowercase name can match the complete spelling of a catalog term when the spelling has a unique tokenization. Record scope and format checks still apply.
- **Sibling evidence** can distinguish a repeated term in two catalog sections. Inspect the keys listed in **Binding evidence**. They identify exact, independently supported fields in the same client object with the same record indices and XML parent. A repeated name needs at least two such fields. A Boolean missing only the indicator suffix can use one when the value is a native Boolean. The mapper skips this inference at the document root and for predicate-dependent paths. Inferred choices cannot support one another.
- **Form labels** can bring an overlooked key into the candidate list or sort a tie for review. A label alone cannot establish units, distinguish primary from alternate names or authorize a binding. Check whether the client combines multiple business objects in one record before confirming any section inferred from siblings.

Each proposal needs explicit review. Resolve a blocked or unmatched row with a valid key and rationale, or give a reason for exclusion. Check relationship pointers, transformations and the code diff before approval. Neither a benchmark nor a calibration model can supply that approval.

The mapping benchmark now includes a per-group `review` list. For a missed or incorrect draft it gives the source path, expected and leading UIDs and reason. Labels are only used for measurement. Reports omit sample values but include field names, so keep client reports inside the authorized environment.

## Form evidence

Start a fresh review and refit any optional calibration. Scoring version 3 distinguishes client declarations from catalog hints. Keep earlier review directories and their corresponding toolkit available for rollback. The client must approve the mapping, transformations and exact code changes. Use the [pilot and production checklist](PRODUCTION_READINESS.md) before deployment.

### When a client already has form metadata

Use the client’s own data dictionary or form export. Look up the form identifier and representation independently of the proposed target. The **Terminology** tab and dashboard mark catalog possibilities as **Workbook form** and client-supplied references as **Client form**. Check the definition, record scope, primary or alternate identity, units, period and applicability across all records. If the client lacks these references, leave them out. Select an exact catalog key with a rationale or explain exclusion in the normal review.

Add these optional keys to the JSON passed through `--binding-options`. These illustrative field names and identifiers belong to a synthetic example. Replace them with observed workflow paths and actual client declarations.

```json
{
  "form_fields": {
    "$/members/*/legalGiven": {"id": "1a.1.1", "format": "String"}
  },
  "form_columns": [
    {"table": "pricing", "column": "quoted_rate", "id": "L3.2", "format": "Percent"}
  ]
}
```

- `form_fields` uses normalized workflow pointers. `form_columns` uses exact table and column names from the local repository. Use only one declaration per path. Neither input carries a catalog UID or loan value.
- A column needs a unique direct projection from a locally declared table. Duplicate output names, multiple reads, expressions, unresolved declarations and recognized ORM converters prevent column-based resolution. Across services, supply the verified producer and consumer contract with `--service-map`. Indirect code, database triggers and runtime behavior can still change meaning. Inspect the code and confirm the final projection.
- The identifier, format and record scope must select one catalog field. The format is the leading contract category such as `String`, `Amount`, `Numeric`, `Percent` or `Enumerated`. An unresolved or shared identifier fails configuration. Omit it and review manually. A conflicting name, unrecognized code, bad sample or failed schema check blocks the proposal. Supply the client's own enum mapping in `transforms` for code translations. Verify scale and units separately.
- Without client references, the ranker may use a workbook enumeration label or a count label with an independently supported sibling under the same XML parent. A monetary value or rate label alone never establishes the units. Verify that each sibling really belongs to the same business object.
- Retain the original binding options file at its reviewed location. When form declarations are used, its content identity is checked again for repository application and request construction. A change or missing file requires new approval. Keep the options, workbooks and review artifacts inside the client’s authorized environment.
