# Work PC · What to bring forward

This internal guide accompanies client.2. The client application already contains the complete source. **Leave the client folder unchanged.** For a read-only repository scan, install the runtime and skip the input copy. For the full offline pilot, bring forward the 24 files below from an authorized local source. You can also use an existing verified input directory in place.

## 1. Find the right files

| File | Use it for |
|---|---|
| [INPUT-TREE.txt](INPUT-TREE.txt) | Exact folder structure and filenames to reproduce |
| [INPUTS.csv](INPUTS.csv) | Copy checklist with the relative path, Review 17 source, new destination and expected SHA-256 for each input |
| [FULL-REPO-TREE.txt](FULL-REPO-TREE.txt) | Every path in the Review 17 release, including omitted files |
| [FULL-REPO-MAP.csv](FULL-REPO-MAP.csv) | Filter all 654 paths by action to see what shipped, changed, moved, was excluded or can be regenerated |
| [CLIENT-TREE.txt](CLIENT-TREE.txt) | All 131 paths in the client delivery |
| [check_inputs.py](check_inputs.py) | Read-only comparison of your actual old files with the expected fingerprints |

The full inventory is the sealed Review 17 candidate, documentation update 1, including its own SHA256SUMS. It covers the entire release that supplied client.1. It excludes unrelated workspace files, raw recordings and other releases. The old repository on a work PC might differ from the local copies used here.

## 2. Keep inputs alongside the release

Use a short, approved private path on the work PC. Extract the bundle once. The first two folders are supplied. Create authorized-inputs when copying files. The preparation command creates local-pack. Use a fresh path for each subsequent pack.

~~~text
work/
  LPA-Client-0.4.1rc1/        verified application, do not merge old files here
  Work-PC-Guide-0.4.1rc1/     internal reference and checker
  authorized-inputs/         approved local evidence
  local-pack/                generated catalog, rules snapshot and configuration
~~~

Locate the old toolkit root containing `kb`, `schemas` and the request requirements folder. In Review 16 or Review 17 this is `LPA-tool/lpa-integration-toolkit/` below the release root. Older checkouts may have the three directories at their top level. For each row below, preserve the same relative path under `authorized-inputs/`. Copy only the listed files. The paths in INPUTS.csv were checked against the earlier local toolkit, the reconstructed toolkit and Review 16.

| Old toolkit path | Files | New location under authorized-inputs |
|---|---:|---|
| `loan-product-advisor-v6.1.00-request-file-requirements/LPA v6.1 XML Request File Data Requirements_January_2026.xlsx` | 1 | Same relative path |
| `loan-product-advisor-v6.1.00-request-file-requirements/XSD_LPA_6.1.00_Dec 2025_Updated 012926/` | 10 | Same subfolders including lpa/common, lpa/request and mismo |
| `schemas/response_v6.1/` | 11 | Same tree with nine XSDs, manifest.json and reconstruction.json |
| `kb/lpa_v6.1/errors.json` | 1 | `kb/lpa_v6.1/errors.json` |
| `kb/lpa_v6.1/credit-vendors.json` | 1 | `kb/lpa_v6.1/credit-vendors.json` |

The response wrapper is a reviewed reconstruction. Keep the provenance file `reconstruction.json` even though the runtime needs only the other 23 files. Preserve the separate request and response trees, including files with identical names. The optional feedback matrix lives at `LPA-tool/references/loan-product-advisor-feedback-messages-customer-matrix.xlsx` in Review 16 and 17. Place it under `authorized-inputs/references/` only if authorized and needed.

**Leave behind** old Python modules, old project configuration, rules, recorded response metadata, generated catalogs, dependency caches, wheels, test reports, prior approvals and production data. Use the new generator for catalog.json and lpa-project.json. It snapshots the delivered rules. No old code, credentials or client loan values are needed.

## 3. Compare the old repository and the destination

Use Python 3.12. In PowerShell, start at the work folder containing the two supplied directories. Change the example source to an approved local path. The checker uses only the standard library. It reads only the named input paths and never changes files. Repeat `--source` for more directories. Use `--missing-only` to hide existing verified files.

~~~powershell
py -3.12 -B .\Work-PC-Guide-0.4.1rc1\check_inputs.py --source "C:\OldRepo\LPA-tool\lpa-integration-toolkit" --inputs .\authorized-inputs --missing-only
~~~

- `OK` means the destination already matches. Skip it.
- `MISSING` with `Verified source` and `Copy to` gives both paths. Copy through the institution's approved local process. Preserve all subfolders.
- `DIFFERENT`, `UNREADABLE` or `NOT_FILE` requires investigation. Preserve the existing file. If a source is absent or differs, request the matching evidence from its owner. Never edit hashes, substitute a similarly named file or retrieve inputs online.
- Exit 2 means at least one of the 24 destination items needs attention. Exit 0 means all 24 match. Optional feedback is reported separately. If using a verified old folder directly, pass it to `--inputs` and to the preparation command.

## 4. Generate and verify

Follow the [agent precheck](../LPA-Client-0.4.1rc1/03-Installation/AGENT-PRECHECK.md) to provision an external environment. From the work folder, these commands assume that environment is named lpa-env. Use your institution's approved interpreter if it has another name.

~~~powershell
Set-Location .\LPA-Client-0.4.1rc1
$Python = "..\lpa-env\Scripts\python.exe"
& $Python -B Run.py verify
& $Python -B Run.py precheck
& $Python -B 02-Specification-Pack\prepare.py --inputs ..\authorized-inputs --out ..\local-pack
& $Python -B Run.py precheck --config ..\local-pack\lpa-project.json
& $Python -B Run.py test --config ..\local-pack\lpa-project.json
~~~

Stop after any failed command. If using the optional matrix, add `--feedback ..\authorized-inputs\references\loan-product-advisor-feedback-messages-customer-matrix.xlsx` to the preparation command. Keep the external files available because the generated configuration points to them. Require `offline_inputs_verified` before mapping or simulation. Client sign-off and build verification remain separate. Use only local files and mocks. Never contact a Freddie Mac URL.

## Map legend

`COPY` identifies runtime inputs. `PRESERVE` marks the extra provenance file. `OPTIONAL` marks the feedback workbook. `GENERATE` identifies outputs of preparation. `INCLUDED` means the delivered file matches the original bytes. `ADAPTED` points to the delivered replacement or equivalent. `SKIP` is outside this client setup. Only use the first two categories for the standard copy.
