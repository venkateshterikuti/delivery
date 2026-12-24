# Precheck for a client onboarding agent

Start in the client directory. Keep it separate from the repository, virtual environment, private input pack and output directories. Before running code, verify the root manifest and its entries. Compare the root manifest SHA-256 with the value received through your institution's trusted release channel. On Windows use `Get-FileHash -Algorithm SHA256` and on macOS use `shasum -a 256`. An embedded file list checks integrity only.

## What to install

| Capability | Prerequisite | Verification |
|---|---|---|
| Verify or apply a release update | CPython 3.12 with the standard library | `python -V` and `python -B Run.py verify` |
| Scan Python, Java and C# or prepare mappings | Dedicated CPython 3.12 environment with venv and pip. Install the runtime lock for your platform. | `python -m pip check` and `python -B Run.py precheck` |
| Review workbook and dashboard | Local XLSX editor and local browser approved for client data | Keep the dashboard local. Preserve workbook formulas, sheets and identifiers. |
| Execute the Python example | Lab lock, which includes runtime, FastAPI and lab packages. SQLite comes with standard CPython. | `python -B Run.py precheck --lab` |
| Compile Java sample | JDK 21, including javac | `java -version` and `javac -version` |
| Compile C# sample | .NET 8 SDK, targeting packs and ASP.NET Core 8 | `dotnet --list-sdks` and `dotnet --list-runtimes` |
| Optional JavaScript builds | Client-compatible Node toolchain. Development reference was Node 24. | `node --version` |
| Client trials | Client-approved SDKs, build commands, dependencies and isolated workers, plus reviewer and build signing infrastructure | Verify both snapshots using the institution's test procedure. |

The runtime contains nine pinned packages including transitive dependencies. lxml validates XML, openpyxl reads and writes workbooks, cryptography verifies Ed25519 signatures, and Tree-sitter with its Java and C# grammars parses managed source. The lab lock is a superset. Static scans and the bundled tests do not need native SDKs, a database server, an AI provider, VS Code, a running client application or service credentials.

## Install through the client's approved package service

No dependency archives are bundled. The agent reports missing software and does not install anything automatically. After installation is authorized, use an approved package source configured by IT with no public fallback. If unavailable, stop and request internal provisioning. Keep general package installation separate from offline toolkit execution.

**Windows x64, PowerShell**

~~~powershell
py -3.12 -m venv ..\client-env
$Python = "..\client-env\Scripts\python.exe"
& $Python -B Run.py verify
& $Python -m pip --disable-pip-version-check install --only-binary=:all: --require-hashes -r 03-Installation/runtime-windows-x64.txt
& $Python -m pip check
& $Python -B Run.py precheck
& $Python -B Run.py test
~~~

**Apple Silicon, macOS**

~~~sh
python3.12 -m venv ../client-env
PY=../client-env/bin/python
"$PY" -B Run.py verify
"$PY" -m pip --disable-pip-version-check install --only-binary=:all: --require-hashes -r 03-Installation/runtime-macos-arm64.txt
"$PY" -m pip check
"$PY" -B Run.py precheck
"$PY" -B Run.py test
~~~

Use the matching `lab-` file instead of `runtime-` when running the FastAPI sample. For a client-provisioned local package directory add `--no-index --find-links PATH` to pip install. Never remove the hash checks to work around missing builds. The generic runtime.txt and lab.txt list versions for inventory and precheck. Other platforms require separately reviewed wheel hashes and testing.

Throughout the guides, `python` means the external environment interpreter. On PowerShell use `& $Python` in its place. Commands using `$CONFIG` assume the approved local configuration path. The precheck reports executable locations only. The agent must confirm versions for the selected native builds. A macOS Java launcher stub alone is insufficient.

## Decide whether to proceed

1. Check package integrity, dependency versions and imports, pip consistency and all packaged tests. On failure stop and report missing items.
2. For static source discovery, proceed only with client authorization. A source-only precheck leaves the specification pack unchecked.
3. For data work, follow [local preparation](../02-Specification-Pack/README.md). Run `python -B Run.py precheck --config "$CONFIG"`. Require `offline_inputs_verified` and repeat after every change of inputs or configuration.
4. For real changes, have the administrator configure enterprise keys and verify review and build ownership under [enterprise change control](../04-Documentation/CLIENT_REVIEW.md#enterprise-change-control). Doctor checks input consistency. It does not approve keys, scope, mappings or edits.
5. Record version, manifest digest, platform, dependency profile, test count, pack status and blockers. Supply only sanitized summaries. Use the release checklist before any deployment.
