## Configuration File

`cogant init` creates `.cogant/config.json` in your project. It uses the
canonical `ProjectConfig` sections, so it can be passed straight to
`cogant translate --config .cogant/config.json`:

```json
{
  "schema_version": "1.0",
  "pipeline": {
    "output_dir": "output",
    "stages": [
      "ingest",
      "static",
      "normalize",
      "graph",
      "translate",
      "statespace",
      "process",
      "export",
      "validate"
    ]
  }
}
```

## Choosing a preset

From the package root, try the calculator fixture with the shipped YAML file.
Install the development environment (`uv sync --locked --extra all`) for YAML
and visualization support. JSON works with the core installation.

```bash
uv run cogant translate examples/control_positive/calculator \
  --preset gnn-focused --config cogant.yaml --output output/calculator
```

`default` and `standard` use the standard pipeline. `minimal` and `security`
export and validate graph results without building a GNN package. Choose
`gnn-focused` to include state-space and process models while skipping the
dynamic stage, or `comprehensive` to enable profiling and visualization.

## Overrides

The loader applies defaults, the chosen preset, the file, environment values
and explicitly supplied CLI options in that order. For example, setting
`COGANT_PIPELINE__OUTPUT_DIR=output/env` overrides the file. Passing
`--output output/calculator` overrides both. An invalid field in the file
still fails validation if a later layer would overwrite it.

Use the string `"1.0"` for `schema_version`. Move legacy top-level
`output_dir` and `stages` under `pipeline` before running the command.
Unknown keys are rejected. The nested `pipeline.ingest`, `graph`,
`translate`, `statespace`, `gnn` and `reverse` settings are reserved.
Setting these fields produces a warning because the stages do not consume them.
