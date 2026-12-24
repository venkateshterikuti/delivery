# Update a client installation

Keep three kinds of change separate. No remote updater, polling process or upload is included.

| What changed | Transfer or edit | Required action |
|---|---|---|
| Toolkit policy, template, parser or shared relationship logic | Release owner provides a delta ZIP containing the changed files, new VERSION, target SHA256SUMS and required baseline digest. | Install beside the old version, rerun checks and review the impact. |
| Local terminology, pointers, transformations, income or ownership relationships | Client keeps a versioned external copy of binding-options.json or its own glossary. Exchange only the authorized changed configuration within that client's trusted environment. | Review it against new captures and create a fresh review. Never patch approved.json or a signed workbook. |
| Official release, schema or source evidence | Input custodian provides reviewed local inputs separately. | Regenerate in a new location with matching policy and rules. Compare catalogs, recheck inputs and repeat client review. |

## Apply a toolkit delta

1. Verify the baseline with `python -B Run.py verify`. Confirm the release, intended changes, approval and update SHA-256 through a trusted channel independent of the ZIP. An archive hash alone does not authenticate the publisher.
2. From the installed root use the old release's updater. Supply an unused sibling directory and the independently obtained digest.

~~~sh
python -B Run.py update ../approved-delta.zip --sha256 APPROVED_SHA256 --out ../client-next
python -B ../client-next/Run.py verify
python -B ../client-next/Run.py precheck
python -B ../client-next/Run.py test
~~~

The updater checks the original manifest and files, verifies the delta digest, checks its baseline and paths, and constructs the target from the new manifest. Changed files come from the ZIP. Unchanged files come from the verified local copy. Files absent from the new manifest remain only in the old installation. No code from the update runs during installation.

3. Inspect changes before activation. If dependencies change, provision a new environment. If bundled rules change, regenerate the external pack to refresh the rules snapshot. Run doctor, repeat mock trials and check prior mappings against the new release. Obtain fresh approvals for changed bindings or code.
4. Switch the agent's working path only after client acceptance. Keep the previous installation, environment and matching input pack for rollback. A folder switch never undoes a change already made to a client repository. Use its original review, receipt and [rollback procedure](CLIENT_REVIEW.md#preview-and-reverse-a-change).

## Example of a configuration-only change

Suppose payroll changes its job identifier. Start with a fresh scan and authorized before and after captures. Copy binding-options.json to a new private revision. Verify `application_graph.employer_id` and `income_employer_id` using the actual paths relative to their records. Confirm a job key reused by different borrowers resolves only within the right borrower. Verify employment flags, non-job income and shared ownership across samples. Keep ambiguity unresolved.

Run onboarding with the same confirmed workflow options, new samples, `--binding-options` and a new `--out` directory. Use `--baseline-review` for an eligible prior approved session. Compare the changes, resolve exclusions and missing fields, confirm the binding preview, review the code diff and repeat approval and build checks. No application package transfer is needed for this local configuration change.
