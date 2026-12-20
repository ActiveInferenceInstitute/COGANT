# Experimental setup: environment, API, and configuration {#sec:06-01-environment-api-and-config}

## Environment

COGANT requires Python 3.12 or newer. The optional native backend uses the Rust toolchain documented in `cogant/rust/RUST_SETUP.md`. Build the extension separately to exercise Python and Rust together.

From the repository root, run `uv sync --directory cogant --locked --extra all --extra dev`. This installs the package, visualization tools and test dependencies using the committed lockfile. The optional upstream GNN checks use a separate environment with the pinned producer. See `docs/guides/RUN_GUIDE.md` for that procedure.

The environment claim is checked operationally rather than by prose alone, consistent with software-citation and reproducible-record guidance [@smith2016softwareCitationPrinciples; @vanDeSandt2019zenodoSoftwareCitations]. From `../cogant/`, `uv run cogant doctor` exercises the installed interpreter, optional runtime dependencies, parser availability, Rust-extension visibility, and Git context. Configuration-shape regressions are covered by `uv run pytest tests/unit/test_api_pipeline_config_validation.py tests/unit/test_typed_config_loaders_e2e.py -q --no-cov`, while CLI/runtime environment reporting is covered by `uv run pytest tests/unit/test_cli_doctor.py -q --no-cov`. These checks do not prove that every user machine will match the development environment; they bound the environment claim to the package's documented install and configuration contracts.

## Terminology: runner stages and conceptual IRs

The **`PipelineRunner`** executes an ordered list of **runner stages** (for example ingest → static → normalize → graph → dynamic → translate → statespace → process → export → validate), recorded in `cogant/evaluation/METRICS.yaml` as `pipeline.runner_stages`. Separately, @sec:02-01-program-graph-and-formal-foundations and @sec:06-02-exports-parser-and-ir-stages describe a **six-layer conceptual IR progression** (repo snapshot through validation reports). Those layers are *artifacts* and documentation structure; they are not a 1:1 rename of the runner-stage list. Use “runner stage” when referring to `PipelineConfig.stages`, and “IR layer” when referring to the methodological table.

## Running the API

Minimal **Session** run:

```python
from cogant import Session

session = Session.from_target("./path/to/repo")
session.extract_static()
session.build_graph()
session.translate_to_gnn()
session.export_all("output/")
```

Minimal **Pipeline** run:

```python
from cogant import PipelineRunner
from cogant.api.pipeline import PipelineConfig

runner = PipelineRunner()
config = PipelineConfig(output_dir="output/")
bundle = runner.run("./path/to/repo", config)
```

Adjust `PipelineConfig.stages`, `skip_stages`, and `plugins` to match the languages and tooling available on the machine.

## Configuration files

The translation command accepts a project file in YAML or JSON. Put runner settings under `pipeline`. The loader applies defaults, the selected preset, the file, environment values, then explicit command-line options. Each layer must pass validation. For example, a misspelled file key still causes an error when the command line supplies a valid output directory.

```yaml
schema_version: "1.0"
pipeline:
  output_dir: output/calculator
  layout_output: true
  skip_dynamic: true
```

Save this example as `calculator.yaml` in the package directory. To run it from that directory, use

```bash
uv run cogant translate examples/control_positive/calculator \
  --preset gnn-focused --config calculator.yaml
```

The organized run writes `output/calculator/data/bundle.json`. Passing `--no-layout-output` places the bundle at `output/calculator/bundle.json` even if the file or environment selects the organized layout. The settings in `pipeline.ingest`, `pipeline.graph`, `pipeline.translate`, `pipeline.statespace`, `pipeline.gnn` and `pipeline.reverse` are reserved. They validate but have no effect on stage execution.

## CLI

Use the `cogant` CLI for scripted batch runs; `../cogant/docs/cli/README.md` and `../cogant/docs/cli_reference.md` contain the command list that matches the installed version.
