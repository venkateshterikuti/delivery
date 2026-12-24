# Work PC transfer · Delivery 1 to Delivery 2

Use the complete Delivery 2 ZIP for a first installation. For an exact Delivery 1 handoff the separate changes ZIP can rebuild the same complete folder beside the existing release. Verify the archive hash through the trusted release channel before use. Keep the original release and private input pack. Never merge the two deployment folders.

## What changed

| Relative location | What to inspect |
|---|---|
| `LPA-Client-0.4.1rc1/01-Application/lpa_tools/applicants.py` | Independent organization list validation and borrower separation |
| `binding_generation.py` in the same directory | One list for submitting organizations, independent of borrower and income repetitions. Both role and identifier require client review. |
| `mapping.py` and `native_xml.py` | Current-record sources and dynamic Java and C# XML counts |
| `client.py` | Polling unit evidence and separate stop states for provider errors and local limits |
| `LPA-Client-0.4.1rc1/05-Examples-and-Tests/tests/test_delivery.py` | Additional unit and collection checks |
| `LPA-Deployment-2/` | Replace the old deployment component as a unit in the new copy. It contains the policy, gateway, persistent worker, both native bridges, offline smoke tests and operator documentation. |
| `Work-PC-Guide-0.4.1rc1/` | Corrected inventory for changed sources. The 24 authorized inputs remain the same. |
| Root and component manifests, versions and release notes | Verify the entire candidate before use. The client folder name is stable for existing scripts. Its VERSION now ends in client.2. |

## Review before activation

1. Follow [setup](START-HERE.md). Run the offline precheck, client tests and synthetic demonstration. Keep evidence, local inputs, keys and state outside all releases.
2. Use the actual application organization list when present. Confirm mappings, transformations, ownership, reviewer workbook, code changes, independent build and receipt. Never substitute the deployment allowlist for missing application data.
3. Follow [deployment setup](LPA-Deployment-2/TARGET-SETUP.md). Version 2 requires a fresh, separately signed policy. An old policy, prior signature or mock approval cannot enable it. Never carry a CTE route into production without the applicable authorization.
4. For upgrades with prior transactions, stop and reconcile them under the original policy. Preserve the state and use an institution-reviewed migration before switching. Old deployment databases are deliberately incompatible. Do not create a new empty history to bypass the ownership check.
5. Read [verification and remaining work](LPA-Deployment-2/VERIFICATION.md). For rollback retain the complete prior release, its matching authorization and protected state. Reconcile any intervening activity before switching back. Rolling back the toolkit does not reverse client source edits. Use their approved plan and receipt.

The combined archive is an internal handoff. Review the migration guide and all components for permitted distribution before sharing outside the institution.
