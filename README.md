# SQLMesh Semantic Rails Contracts

`sqlmesh-semantic-rails-contracts` validates that SQLMesh project metadata still
satisfies the physical resource contract exported from a Semantic Rails
project. It checks model identity, columns, types, owner, tags, audits, kind,
gateway, and relation metadata without reimplementing the Semantic Rails
parser.

## Install

No version is on PyPI yet, so install from `main`:

```shell
python -m pip install "sqlmesh-semantic-rails-contracts @ git+https://github.com/semantic-rails/sqlmesh-semantic-rails-contracts.git@main"
```

To pin an exact version, replace `main` with a full commit SHA.

Contract generation also needs the engine-owned producer, Semantic Rails 0.3.x
or 0.4.x (`semantic-rails>=0.3,<0.5`):

```shell
# Python 3.11+
python -m pip install "sqlmesh-semantic-rails-contracts[export] @ git+https://github.com/semantic-rails/sqlmesh-semantic-rails-contracts.git@main"
```

Export each package with the engine line it is written for: engine 0.4 reads a
new package format, and a 0.3 package does not load on it. The contract is
format 1 on both lines, and `check` reads both.

## Generate and check

```shell
semantic-rails-sqlmesh-contracts export \
  /path/to/semantic_rails_package \
  --sqlmesh-model-prefix analytics. \
  --owner analytics \
  --output semantic_rails_contract.yml

semantic-rails-sqlmesh-contracts check \
  --project-dir . \
  --contract-file semantic_rails_contract.yml
```

`export` binds each semantic model to the SQLMesh model with the same name. For
a 0.4 package whose `orders.yml` reads `table: fct_orders`, add
`--model-map orders=analytics.fct_orders`.

Commit the contract and run two commands in CI:

```shell
semantic-rails-sqlmesh-contracts export \
  /path/to/semantic_rails_package --check semantic_rails_contract.yml
semantic-rails-sqlmesh-contracts check \
  --project-dir . --contract-file semantic_rails_contract.yml
```

`export --check` writes nothing. It exits 1 with `CONTRACT_OUT_OF_DATE` when the
package's models, tables or columns are no longer those in the contract; it
ignores types and wording. `check` exits 1 when the SQLMesh project no longer
fits the contract. Neither builds a table or runs an audit, so keep your
`sqlmesh plan`. `report` always exits zero.

Use `--json` or the `report` command for the versioned
`ValidationReportV1` envelope:

```json
{
  "report_format_version": 1,
  "validator": {
    "name": "sqlmesh-semantic-rails-contracts",
    "version": "0.3.0"
  },
  "input": {
    "contract_format_version": 1,
    "binding_kind": "sqlmesh",
    "binding_version": 1,
    "legacy": false
  },
  "ok": true,
  "summary": {
    "package_count": 1,
    "resource_count": 2,
    "error_count": 0,
    "warning_count": 0,
    "sqlmesh_model_count": 2
  },
  "issues": []
}
```

## Contract ownership

The `semantic-rails` engine is the only producer of semantic resource facts and
the canonical semantic fingerprint. This package never parses or hashes raw
Semantic Rails YAML. It adds the independently versioned SQLMesh binding and
validates that binding against a loaded SQLMesh context.

See [CONTRACT_PAYLOAD_SPEC.md](CONTRACT_PAYLOAD_SPEC.md) and the schemas under
[`schemas/`](schemas/).

Schema IDs start with `https://semantic-rails.com/schemas/`. They are canonical
identifiers, not download addresses. Get the engine-owned schemas from the
engine's [GitHub Releases](https://github.com/semantic-rails/semantic-rails/releases)
or its wheel (`semantic_rails/contracts/`). This package's wheel carries the
SQLMesh schemas plus byte-identical copies of the engine-owned semantic-contract
and validation-report schemas under `sqlmesh_semantic_rails_contracts/schemas`,
for offline registry use:

```python
from sqlmesh_semantic_rails_contracts import SCHEMA_NAMES, load_schema

schema_registry = {load_schema(name)["$id"]: load_schema(name) for name in SCHEMA_NAMES}
```

The v1 checker rejects:

- unsupported `contract_format_version`
- non-SQLMesh bindings
- unsupported `binding_version`
- duplicate packages or resources
- semantic packages or resources without exactly one SQLMesh binding
- binding packages or resources without exactly one semantic counterpart
- binding attempts to redefine engine-owned semantic columns
- schema-invalid or unknown fields in packages, resources, or columns

Legacy `packages:` payloads are read during the 0.x migration window and emit
`LEGACY_CONTRACT_FORMAT` as a warning. New exports always use the split v1
contract; legacy read support is eligible for removal only in the next adapter
major.

## SQLMesh binding fields

Bindings may constrain:

- `sqlmesh_model`, `sqlmesh_project`, and `sqlmesh_gateway`
- `sqlmesh_kind` and `sqlmesh_external`
- `owner`, `tags`, and `audits`
- catalog, schema, identifier, and relation name
- severity, type checking, and extra-column policy

When the contract's `relation` is schema-qualified (engine 0.4 always writes it
so), its table name must match the table the bound model builds, or `check`
fails with `SQLMESH_RELATION_MISMATCH`. Case, quotes, schema and catalog are
ignored. A `sqlmesh_identifier` or `sqlmesh_relation_name` in the binding is
checked instead, for example when a model name carries a suffix.

Short model names must resolve uniquely. Prefer fully qualified SQLMesh names.

## Engine 0.3 and 0.4

- In a 0.4 package a model's id is its file's name, and its `table:` names the
  relation. `export` binds a model to the SQLMesh model named after its id
  (with `--sqlmesh-model-prefix` and `--sqlmesh-model-suffix`), so pass
  `--model-map orders=analytics.fct_orders` when they differ.
- A 0.4 `relation` is schema-qualified, `required_by` entries read
  `measure:revenue` or `key:customer`, and a column may have an empty
  `required_by`. A 0.4 column carries `data_type` only when warehouse types are
  read.
- Engine 0.3.2 and later read column types from the package's local DuckDB
  file by default. Engine 0.4 then drops each column that table lacks; `export`
  keeps those columns, so `check` still fails on them. Pass
  `--physical-types false` for an export that depends on the package files
  alone, such as a committed contract that CI compares with a fresh export.

## Matrix mode

Validate several projects or gateways:

```shell
semantic-rails-sqlmesh-contracts matrix \
  semantic_rails_sqlmesh_projects.yml \
  --output target/semantic_rails_sqlmesh_contract_matrix.json
```

## Compatibility

The distribution and the wire contracts have independent versions. An adapter
minor release may add support for additive semantic fields. A new contract or
binding major requires dual-read support before an engine starts emitting it.

CI tests SQLMesh `0.235.2` exactly as the oldest supported release and the
newest release allowed by the public specifier. Export lanes run once per
engine line, at the exact release-test version `compatibility.json` pins for
it: today `semantic-rails==0.3.8` and `semantic-rails==0.4.3`, on Python 3.11
and 3.12. While a line's `release_state` is `candidate`, its lanes build only
that line's exact approved `engine_candidate_sha`; maintainers change it to
`released` once that commit is tagged and published, and required CI then
installs the pin from PyPI with no source fallback. A scheduled engine-main
canary is advisory; released engine artifacts remain authoritative.
[`compatibility.json`](compatibility.json) records the released dependency and
contract identities, and the immutable v1 baseline under
[`compatibility/baseline/v1/`](compatibility/baseline/v1/) gates incompatible
schema changes.

The release workflow verifies each engine line's public tag and commit, builds
the adapter wheel and sdist once, tests that exact wheel against each line's
engine wheel, publishes those same
bytes, and verifies their PyPI SHA-256 digests before creating a GitHub Release.
`release-provenance.json` records the exact adapter, engine, SQLMesh, schema,
source, and artifact identities for each release.

## Scope

This package validates SQLMesh metadata and model columns against a versioned
Semantic Rails snapshot. It reads the SQLMesh project, not the data. It does not
see:

- a changed column type, unless you export with `--type-check compatible` and the
  contract carries types. `compatible` still accepts a change within a type
  family, such as fewer decimals. `exact` stops that too, but it compares the
  spelling: it also stops a harmless wider type, and `varchar` against SQLMesh's
  `TEXT`
- a moved schema or catalog, unless the binding sets `sqlmesh_schema` or
  `sqlmesh_catalog`; only the table name is compared by default
- a column that a Python model, or a query with a star or an unnamed output,
  no longer returns while the `MODEL` block still declares it
- another definition, filter, source of a value or unit behind the same column
  names and types
- duplicate rows

SQLMesh's own audits find the last two when a plan runs, if the `MODEL` block
has them. For example, `audits (unique_values(columns := (order_key)))` stops
duplicate keys, and a custom audit that compares a total with the source stops a
changed filter or unit.

It does not prove SQL equivalence and does not replace SQLMesh plans or audits.
