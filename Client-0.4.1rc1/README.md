# LPA onboarding toolkit · client pilot

This release supports offline repository analysis, mapping and review, proposed application changes and a simulated assessment. It contains one source version with three first-contact applications and one guided pilot. Live transport and authorization are outside this distribution.

1. Verify the release manifest against the digest from your release owner. Read [agent instructions](AGENTS.md) and [setup and prechecks](03-Installation/AGENT-PRECHECK.md).
2. From the extracted folder run the commands below using your external Python environment. The tests need no specification pack.
3. Try [first-contact discovery](05-Examples-and-Tests/README.md). Read the [workflow and approval guide](04-Documentation/CLIENT_REVIEW.md) before selecting a real client repository.
4. Prepare the [local specification pack](02-Specification-Pack/README.md) for mapping and simulation. Keep its sources private. Run doctor before use.
5. Follow the [deployment checklist](04-Documentation/PRODUCTION_READINESS.md) and [update procedure](04-Documentation/UPDATES.md).

~~~sh
python -B Run.py verify
python -B Run.py precheck
python -B Run.py test
python -B Run.py lpa --help
~~~

Run.py loads 01-Application directly. Keep this folder read-only. Use a separate working area for configuration, reviews, test outputs and approvals. A passing synthetic trial does not authorize a customer edit or a submission.
