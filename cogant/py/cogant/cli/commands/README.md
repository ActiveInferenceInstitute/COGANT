# CLI commands

[`__init__.py`](__init__.py) imports each module to register its direct
commands on the [shared Typer app](../_app.py). [`main.py`](../main.py)
also attaches the `finite`, `plugin` and `migrate` groups.

| Module | Direct commands |
| --- | --- |
| [`analyze.py`](analyze.py) | `analyze`, `statespace`, `process`, `export-gnn`, `render`, `viz` |
| [`export_validate.py`](export_validate.py) | `validate`, `diff`, `changed`, `explain` |
| [`inference.py`](inference.py) | `infer` |
| [`ingest.py`](ingest.py) | `scan`, `extract-static`, `extract-dynamic`, `graph` |
| [`inspect_run.py`](inspect_run.py) | [`inspect-run`](../../../../docs/cli/inspect_run.md) |
| [`setup.py`](setup.py) | `init`, `doctor` |
| [`tools.py`](tools.py) | `benchmark`, `analyze-static`, `analyze-graph`, `visualize`, `export`, `reverse`, `roundtrip`, `version`, `upstream-gnn` |
| [`translate_cmd.py`](translate_cmd.py) | `translate` |

Keep argument parsing, presentation and exit codes in the CLI. Delegate
reusable work to the domain API, as `inspect-run` does with
`cogant.api.inspect_run`. See the [command index](../../../../docs/cli/command_index.md)
for the user-facing inventory.
