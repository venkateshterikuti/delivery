# Delivery 2 · Repository layout

Use this complete revision in a fresh directory. Keep the previous release and private inputs separate. The client layout is now `0.4.1rc1-client.3`. The Python package is `integration_tools`. Update external imports and regenerate any proposed bridges using the current templates. The command remains `lpa`. Review the new paths, manifests and deployment pin before use. Historical source paths in the setup inventory are retained for lookup.

## Changes since Delivery 1

| Relative location | What to inspect |
|---|---|
| `Client-0.4.1rc1/01-Application/integration_tools/applicants.py` | Independent organization list validation and borrower separation |
| `binding_generation.py` in the same directory | One list for submitting organizations, independent of borrower and income repetitions. Both role and identifier require client review. |
| `mapping.py` and `native_xml.py` | Current-record sources and dynamic Java and C# XML counts |
| `client.py` | Polling unit evidence and separate stop states for provider errors and local limits |
| `Client-0.4.1rc1/05-Examples-and-Tests/tests/test_delivery.py` | Additional unit and collection checks |
| `Deployment-2/` | Replace the old deployment component as a unit in the new copy. It contains the policy, gateway, persistent worker, both native bridges, offline smoke tests and operator documentation. |
| `Setup-Guide/` | Corrected inventory for changed sources. The 24 authorized inputs remain the same. |
| Root and component manifests, versions and release notes | Verify the entire candidate before use. Use the component paths in this table for scripts. |

## Review before activation

1. Follow [setup](START-HERE.md). Run the offline precheck, client tests and synthetic demonstration. Keep evidence, local inputs, keys and state outside all releases.
2. Use the actual application organization list when present. Confirm mappings, transformations, ownership, reviewer workbook, code changes, independent build and receipt. Never substitute the deployment allowlist for missing application data.
3. Follow [deployment setup](Deployment-2/TARGET-SETUP.md). Version 2 requires a fresh, separately signed policy. An old policy, prior signature or mock approval cannot enable it. Never carry a CTE route into production without the applicable authorization.
4. For upgrades with prior transactions, stop and reconcile them under the original policy. Preserve the state and use an institution-reviewed migration before switching. Old deployment databases are deliberately incompatible. Do not create a new empty history to bypass the ownership check.
5. Read [verification and remaining work](Deployment-2/VERIFICATION.md). For rollback retain the complete prior release, its matching authorization and protected state. Reconcile any intervening activity before switching back. Rolling back the toolkit does not reverse client source edits. Use their approved plan and receipt.

Review the migration guide and all components for permitted distribution before sharing outside the institution.
