# LPA delivery 2 · release candidate

For upgrades, read [changes and migration](CHANGES.md) first. Open the directory containing this file as your workspace. Keep all three components together. No earlier application release is needed.

| Folder | Contents | First file to open |
|---|---|---|
| Client-0.4.1rc1 | Client.3 has 131 files covering the offline toolkit, requirements, KB generators, documentation, synthetic applications and tests | [Agent precheck](Client-0.4.1rc1/03-Installation/AGENT-PRECHECK.md) |
| Setup-Guide | 8 internal migration files including the full 654-path reference inventory, destination map and read-only checker | [Setup guide](Setup-Guide/START-HERE.md) |
| Deployment-2 | 11 files covering the disabled deployment templates, target setup and verification record | [Deployment overview](Deployment-2/README.md) |

### Verify and set up the release

1. Confirm the approved revision and the SHA-256 of the root `SHA256SUMS` through a trusted release channel. Verify the 153 listed files against it before running code. The manifest itself brings the total to 154 files. Preserve exact bytes, including line endings.
2. Follow the [precheck](Client-0.4.1rc1/03-Installation/AGENT-PRECHECK.md) for your operating system. The client folder is the directory containing Run.py. The parent directory called "work" in the migration examples is this delivery folder. A static scan needs no specification files.
3. For the full pilot, use [the input checklist](Setup-Guide/INPUTS.csv) and [folder tree](Setup-Guide/INPUT-TREE.txt) to locate the 24 authorized local files, including one provenance record. The feedback workbook is optional. Use an existing verified location or create authorized-inputs alongside the three folders. The generator creates local-pack in the same parent directory. Keep inputs, state, generated outputs and installed dependencies out of version control and distribution packages.
4. Keep Client-0.4.1rc1 unchanged for verification, signed deployment and [incremental updates](Client-0.4.1rc1/04-Documentation/UPDATES.md). The offline toolkit runs simulations. Its documentation describes that component alone.
5. Use [target setup](Deployment-2/TARGET-SETUP.md) for a separately authorized institution deployment. The adapter is supplied as disabled source templates. Confirm the authentication contract, routing rules, submitting organizations, service permissions and polling units, review the actual client changes, and complete native builds and acceptance testing before activation. [Verification and limitations](Deployment-2/VERIFICATION.md) lists remaining work.

### Distribution scope

The setup guide contains the historical inventory and migration instructions. Have the release owner review it before external distribution. Never forward a working copy populated with private inputs or client data. Use the pristine release for authorized transfers.
