#!/usr/bin/env bash
# Both workflows run from cogant/. Export paths only after both files verify.
set -euo pipefail
: "${RUNNER_TEMP:?Set the temporary directory}" "${GITHUB_ENV:?Set the environment file}"
destination=$(mktemp -d "$RUNNER_TEMP/cogant-gnn.XXXXXXXX")
cd "$destination"
producer="https://raw.githubusercontent.com/ActiveInferenceInstitute/Generalized_Notation_Notation/e9fc507386259a6d04f45ae0e1e5991d0b0cec28"
curl --fail --silent --show-error --location --retry 2 "$producer/gnn_bootstrap.py" --output gnn_bootstrap.py
curl --fail --silent --show-error --location --retry 2 "$producer/v6.0.0-source-manifest.json" --output v6.0.0-source-manifest.json
shasum -a 256 --check --strict <<'SUMS'
e04e9114c860a622f26ee8d323ac44b77c6484f5a29bdc7654fb298a9b58c3b2  gnn_bootstrap.py
2913aceadb5d3396b718cef1f4185bd9e0eff4fd85c141167a4ec3cfbc1e5d03  v6.0.0-source-manifest.json
SUMS
printf 'COGANT_GNN_BOOTSTRAP=%s/gnn_bootstrap.py\n' "$destination" >> "$GITHUB_ENV"
printf 'COGANT_GNN_MANIFEST=%s/v6.0.0-source-manifest.json\n' "$destination" >> "$GITHUB_ENV"
