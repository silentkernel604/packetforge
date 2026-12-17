# Contributing

Start from main. Use a topic branch and describe the measurement decision your change affects. Include reproducible steps, units, assumptions and observed limitations. Never include customer data or credentials. Preserve existing license notices.

Run `make test`, `make test-firewall`, `make test-dashboard`, `make test-benchmarks` and `make test-dpdk` where supported. For validation edits add synthetic shared cases in tests/fixtures/trials and run both readers. Run `python3 scripts/check-docs.py` with PyYAML and jsonschema installed. Report skipped tests. Privileged tests require a disposable lab and owner review. See [security](SECURITY.md).
