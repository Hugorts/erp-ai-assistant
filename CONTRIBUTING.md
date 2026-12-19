# Reviewing a change

Start with [the local demo](README.en.md#quick-start). Use fictional data only.

1. State the question, source, expected inclusion rule and a counterexample. Update the [acceptance matrix](docs/requirements.md).
2. For a report, document the row grain and reconcile an independent total. Keep database access inside the fixed registry. Do not add chat-controlled SQL, arbitrary file paths, executable model tools or external fallback.
3. For document search, add both evidence and a no-answer case. For a client change, check desktop and narrow browser views, keyboard access, errors and source visibility.
4. Regenerate [OpenAPI](docs/api.md) if the contract changes. Use pinned wheels with hashes; review any new runtime source against the Docker context allowlist.
5. Run the tests and smoke commands in [README](README.en.md#verification). Review the full staged tree, including generated media and configuration. Run a redacted secret scan on the tree and local Git history. Do not publish sensitive findings or private inputs.

Use the existing CI workflow for verification. Do not upload private data or credentials. See [component and rights notes](docs/components.md).
