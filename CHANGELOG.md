# Changelog

## 0.3.0

Not tagged yet. The contract stays format 1, binding version 1, and `check`
reads the same payloads as before.

- Supports Semantic Rails engine 0.3.x and 0.4.x side by side: the `export`
  extra requires `semantic-rails>=0.3,<0.5`. Runtime checks still need no engine.
- `compatibility.json` is manifest version 2: `engine.lines` declares each
  supported line's range, exact release-test version (0.3.8 and 0.4.3), tag,
  approved commit and `release_state`. CI runs the export lanes once per line
  at its exact pin from PyPI, and the publish workflow tests the exact wheel
  against each line's engine wheel. Release provenance is version 2 and lists
  one engine wheel per line.
- Engine fixtures live per line in `integration_tests/engine_0_3/` and
  `integration_tests/engine_0_4/` (0.4 loads no 0.3 package); the script and
  tests pick the installed engine's line.
- When engine 0.4 reads warehouse types, it drops each column the table lacks.
  `export` keeps those columns, typed where the warehouse has them, so `check`
  still fails on a missing column. Engine 0.3 exports are unchanged.
- `export --physical-types false` exports from the package files alone, so a
  committed contract can be compared with a fresh export with or without a
  warehouse.
- `export <package> --check <file>` writes nothing and exits 1 with
  `CONTRACT_OUT_OF_DATE` when the package's models, tables or columns are no
  longer those in the committed contract. It reads the package files alone and
  ignores types, hashes and wording.
- `check` compares the columns a `MODEL` block declares with the query's own
  output. A declared column that the query no longer returns now fails with
  `SQLMESH_COLUMN_MISSING`. It needs no warehouse. Declared columns stay as they
  are for Python models and for a query with a star or an unnamed output.
- `check` compares the table name in a schema-qualified `relation` with the
  table the bound SQLMesh model builds, and fails with
  `SQLMESH_RELATION_MISMATCH` when they differ. Case, quotes, schema and catalog
  are ignored. A `sqlmesh_identifier` or `sqlmesh_relation_name` in the binding
  wins; set one per model if you bind suffixed names.
- Tests cover the 0.4 contract shape in `check`: schema-qualified relations,
  untyped columns and an empty `required_by`.
- The metric portability test exports an authored package
  (now `integration_tests/engine_0_3/portable_customers`) checked against the engine corpus's
  package identity and metric IDs, instead of translating the corpus with the
  MetricFlow importer that engine 0.3.2 removes. The export fixture uses the
  package shapes engine 0.3.2 requires (list entity keys, one model per
  `model:` file, no ignored `grain`, `agg` or dimension `expr` keys); engine
  0.3.0 loads them too.

## 0.2.0

Never published; its changes first ship in 0.3.0.

- Consolidates SQLMesh-only validation and export into the adapter package;
  removes the unreleased `semantic_rails_contracts_core` implementation namespace.
  The CLI, schema accessor, wire contracts, and engine-free runtime are unchanged.
- Omits unselected packages during filtered export so multi-package
  `--include-model` output remains a valid semantic/binding contract.

- Makes the engine the sole semantic contract and fingerprint producer.
- Separates `contract_format_version` from SQLMesh `binding_version`.
- Adds schema-parity validation for versions, producers, package/resource
  identity, hashes, unknown fields, duplicates, and one-to-one coverage.
- Adds public canonical, binding, composed-contract, and specialized
  validation-report schemas with an offline schema accessor.
- Adds `ValidationReportV1` for agent and CI consumers.
- Keeps legacy payloads readable during the 0.2 transition while emitting only v1.
- Adds a machine-readable compatibility manifest and immutable schema baseline.
- Adds minimum/latest SQLMesh compatibility plus build-once, exact-byte,
  provenance-producing Trusted Publishing automation.

## 0.1.0

Initial public release candidate.

- Adds `semantic-rails-sqlmesh-contracts check` for SQLMesh contract checks.
- Adds `report`, `matrix`, and `export` command paths.
- Adds framework-neutral Semantic Rails contract parsing and export utilities.
- Adds SQLMesh metadata checks for model existence, kind, owner, tags, audits,
  relation metadata, columns, types, extra-column strictness, and Semantic Rails
  hash pinning.
- Adds integration fixtures and release-readiness checks.
