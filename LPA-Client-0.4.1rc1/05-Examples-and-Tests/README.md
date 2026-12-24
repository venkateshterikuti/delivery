# Try the workflow with synthetic applications

The three first-contact examples have no prior integration, approved mappings or adapter. Their native entry points generate fabricated records. The separate pilot demonstrates the later steps with an existing synthetic approval. Never reuse its decisions in a client project.

## Read-only exercise

From the delivery root after the runtime precheck, run the packaged tests and inspect a proposal.

~~~sh
python -B Run.py test
python -B Run.py lpa onboard 05-Examples-and-Tests/python
python -B Run.py lpa onboard 05-Examples-and-Tests/python --workflow-file branch.py --workflow-method prepare --capture-plan
python -B Run.py lpa onboard 05-Examples-and-Tests/java --workflow-file Intake.java --workflow-method Intake.assemble --capture-plan
python -B Run.py lpa onboard 05-Examples-and-Tests/dotnet --workflow-file Coop.cs --workflow-method Desk.Review --capture-plan
~~~

The initial scan returns `SELECT_WORKFLOW` with exit 2 and `REVIEW_ASSEMBLY` because a submission adapter is absent. Inspect the exact return site. Each explicit preview should produce a diff and `can_apply: false`. No repository is executed during inspection. The tests also cover ambiguous sites, missing joins, duplicate local job keys, unresolved ownership, advisory matching and reviewer separation.

## Create synthetic captures

Use the lab environment for Python. Use an external working copy when compiling. Run only these reviewed fixtures. Native SDKs are optional for source inspection.

| Folder | Exercise | Run |
|---|---|---|
| python | FastAPI handler with in-memory SQLite, two cases, repeated job keys and separate income | `python -B 05-Examples-and-Tests/python/main.py 5` |
| java | Plain application service converting annual cents into monthly income | In an external copy of java run `javac -proc:none -d classes Intake.java Main.java` then `java -cp classes lending.Main 5` |
| dotnet | Async ASP.NET Core method with joint ownership and multiple income types | In an external copy of dotnet run `dotnet restore --configfile NuGet.Config` then `dotnet run --no-restore -- 5` with approved local SDK packs. No external package sources are configured. |

Use 1, 3 and 5 for supported household sizes. Use 6 to test refusal to bind an oversized household. These fixtures generate edge cases. The onboarding tool enforces limits during binding. Keep output JSON in a private external folder. When redirecting, use UTF-8 without a BOM and exclude tool build logs.

## Mapping exercise with a verified pack

~~~sh
python -B 05-Examples-and-Tests/python/main.py 1 > ../one.json
python -B 05-Examples-and-Tests/python/main.py 5 > ../five.json
python -B Run.py lpa --config ../local-pack/lpa-project.json onboard 05-Examples-and-Tests/python --workflow-file branch.py --workflow-method prepare --capture-plan --input ../one.json --sample ../five.json --out ../first-review
~~~

Expect `PENDING_REVIEW` and exit 2. Inspect dashboard.html, review.xlsx, workflow.diff, relationship-review.json and binding-options.json. The two captures produced two draft bindings in the packaged exercise. Income type and employment indicator lacked automatic candidates. Treat those as questions for the client. Review ownership, units and references within each borrower. A missing required fact blocks completion. No confidence score grants approval.

Run `python -B Run.py test --config ../local-pack/lpa-project.json` to add nine input-dependent tests covering one through five applicants, excess applicants, ownership, employment links, non-employment income, dynamic source values and omitted fields.

For the separate pilot run `python -B Run.py lpa --config ../local-pack/lpa-project.json demo --out ../pilot-run`. The demo changes only a new copy of the pilot and checks 11 simulated outcomes. See [mock workflow](../04-Documentation/MOCK_INTEGRATION.md).
