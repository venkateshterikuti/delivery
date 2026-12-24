# Prepare the local specification pack

The delivery contains a template, reviewed request rules and generators. Source documents, native schemas and generated reference datasets stay with the authorized input custodian. A static scan works without them. Mapping, validation, assessment and the pilot require the applicable external files. Keep generated catalogs private because they contain material from source rows.

## Required inputs for full preparation

Supply one approved local directory. Use the paths in [the template](lpa-project.template.json) under that directory. Leave the template inside the release unchanged.

| Input | Purpose |
|---|---|
| Request workbook for release 6.1.00 and entire matching request XSD directory | Generate the catalog and verify it against the reviewed rule and policy identities. Keep the request entry relative to its schema root. |
| `schemas/response_v6.1/` with manifest.json and all dependencies | Validate responses. The reviewed wrapper was reconstructed. Original wrapper byte identity remains unverified. Preserve its provenance, manifest and identity. Never substitute the request wrapper. |
| `kb/lpa_v6.1/errors.json` | Separately supplied reference format 1 with source, processing_error_codes and http_status_codes. |
| `kb/lpa_v6.1/credit-vendors.json` | Separately supplied reference format 1 with source, null_meaning, limitations, credit_reporting_companies and technical_affiliates. |
| Optional local feedback workbook | The extractor verifies the reviewed snapshot hash, worksheet and columns. It produces 1,750 unique codes. Omit the flag if unavailable. |

No general generator for the two required reference JSON files is provided. Obtain approved copies from the input owner. Do not create placeholders. An authorized response field inventory can be configured separately using `response_field_reference`. Incomplete response definitions remain an explicit limitation.

## Build from local files

Run from the distribution root after dependency checks. Replace the example paths with approved private locations. Use a new output directory each time.

~~~sh
python -B 02-Specification-Pack/prepare.py --inputs ../authorized-inputs --out ../local-pack
python -B Run.py precheck --config ../local-pack/lpa-project.json
python -B Run.py lpa --config ../local-pack/lpa-project.json doctor
python -B Run.py test --config ../local-pack/lpa-project.json
python -B Run.py lpa --config ../local-pack/lpa-project.json demo --out ../demo-run
~~~

Add `--feedback PATH_TO_MATRIX` to the first command to include optional feedback. Add `--catalog-only` with its own fresh output directory to generate only the catalog from the request workbook and schema tree. This mode cannot start the pilot. No network retrieval occurs.

The builder generates catalog.json, snapshots rules.json and writes lpa-project.json with references to the original external inputs. Keep the input directory available. To reuse an already approved complete pack, supply its local configuration directly to doctor. Do not edit hashes to make a different release pass. A failed check requires correction by the input owner. Modified source evidence requires policy review.

For a real repository an administrator must provision a trusted copy of the configuration with reviewer and build verification keys. Follow [enterprise change control](../04-Documentation/CLIENT_REVIEW.md#enterprise-change-control). The generated default is suitable for the synthetic exercise.
