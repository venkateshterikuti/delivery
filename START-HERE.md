# LPA delivery 2 · release candidate

For upgrades, read [changes and migration](WORK-PC-CHANGES.md) first. Extract this ZIP once. Open **LPA-Delivery-2** as your workspace. All three components are already unpacked. No earlier application release is needed.

| Folder | Contents | First file to open |
|---|---|---|
| LPA-Client-0.4.1rc1 | Client.2 has 131 files covering the offline toolkit, requirements, KB generators, documentation, synthetic applications and tests | [Agent precheck](LPA-Client-0.4.1rc1/03-Installation/AGENT-PRECHECK.md) |
| Work-PC-Guide-0.4.1rc1 | 8 internal migration files including the full 654-path reference inventory, destination map and read-only checker | [Work PC setup](Work-PC-Guide-0.4.1rc1/START-HERE.md) |
| LPA-Deployment-2 | 11 files covering the disabled deployment templates, target setup and verification record | [Deployment overview](LPA-Deployment-2/README.md) |

### Start on the work PC

1. Verify the archive digest through your approved release channel. Keep all three folders side by side. The top-level SHA256SUMS inventories the shipped files. The individual component manifests remain unchanged.
2. Follow the [precheck](LPA-Client-0.4.1rc1/03-Installation/AGENT-PRECHECK.md) for your operating system. The client folder is the directory containing Run.py. The parent directory called "work" in the migration examples is this delivery folder. A static scan needs no specification files.
3. For the full pilot, use [the input checklist](Work-PC-Guide-0.4.1rc1/INPUTS.csv) and [folder tree](Work-PC-Guide-0.4.1rc1/INPUT-TREE.txt) to locate the 24 authorized local files, including one provenance record. The feedback workbook is optional. Use an existing verified location or create authorized-inputs alongside the three folders. The generator creates local-pack in the same parent directory. Keep inputs, state, generated outputs and installed dependencies out of the release archives.
4. Keep LPA-Client-0.4.1rc1 unchanged for verification, signed deployment and [incremental updates](LPA-Client-0.4.1rc1/04-Documentation/UPDATES.md). The offline toolkit runs simulations. Its documentation describes that component alone.
5. Use [target setup](LPA-Deployment-2/TARGET-SETUP.md) for a separately authorized institution deployment. The adapter is supplied as disabled source templates. Confirm the authentication contract, routing rules, submitting organizations, service permissions and polling units, review the actual client changes, and complete native builds and acceptance testing before activation. [Verification and limitations](LPA-Deployment-2/VERIFICATION.md) lists remaining work.

### Distribution scope

This is the combined work-PC handoff. The work-PC guide contains internal inventory and migration information. Have the release owner review it before external distribution. Never forward a working copy populated with private inputs or client data. Use the pristine release for authorized transfers.
