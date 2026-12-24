from __future__ import annotations

import json
import os
import shutil
from copy import deepcopy
from importlib import resources
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

import jsonschema
import pytest
import yaml
from referencing import Registry, Resource

from sqlmesh_semantic_rails_contracts import SCHEMA_NAMES, load_schema
from sqlmesh_semantic_rails_contracts._contracts import contract_resources, load_contract_file
from sqlmesh_semantic_rails_contracts.checker import check_project

ROOT = Path(__file__).resolve().parent.parent


def _spec(name: str = "semantic_rails_contract.yml") -> dict:
    payload = yaml.safe_load((ROOT / "integration_tests" / "basic" / name).read_text())
    return dict(payload["semantic_rails_contracts"])


def _engine_fixtures() -> Path:
    """The installed engine line's fixtures: engine 0.4 loads no 0.3 package."""
    try:
        engine_version = version("semantic-rails")
    except PackageNotFoundError:
        pytest.skip("The optional semantic-rails producer is not installed")
    line = "_".join(engine_version.split(".")[:2])
    fixtures = ROOT / "integration_tests" / f"engine_{line}"
    assert fixtures.is_dir(), f"semantic-rails {engine_version} is not an engine line this package tests"
    return fixtures


def _engine_contract_text(name: str) -> str:
    engine_path = os.environ.get("SEMANTIC_RAILS_ENGINE_PATH")
    if engine_path:
        schema_path = Path(engine_path) / "semantic_rails" / "contracts" / name
        if not schema_path.is_file():
            schema_path = Path(engine_path) / "schemas" / name
        return schema_path.read_text(encoding="utf-8")
    try:
        return resources.files("semantic_rails.contracts").joinpath(name).read_text(encoding="utf-8")
    except (ImportError, ModuleNotFoundError):
        pytest.skip("The exact semantic-rails candidate is not installed")


def _local_composed_validator() -> jsonschema.Draft202012Validator:
    semantic_schema = load_schema("semantic_contract.v1.json")
    binding_schema = load_schema("sqlmesh_binding.v1.json")
    composed_schema = load_schema("sqlmesh_contract.v1.json")
    registry = (
        Registry()
        .with_resource(semantic_schema["$id"], Resource.from_contents(semantic_schema))
        .with_resource(binding_schema["$id"], Resource.from_contents(binding_schema))
    )
    return jsonschema.Draft202012Validator(composed_schema, registry=registry)


def test_v1_contract_merges_engine_columns_into_sqlmesh_binding() -> None:
    issues, resources = contract_resources(_spec())

    assert not issues
    _local_composed_validator().validate(_spec())
    assert [resource.semantic_model_id for resource in resources] == ["customers", "orders"]
    assert [column["name"] for column in resources[0].columns] == [
        "customer_id",
        "customer_name",
    ]
    assert "columns" not in _spec()["binding"]["packages"][0]["resources"][0]


def test_v1_rejects_contract_and_binding_version_drift() -> None:
    wrong_contract = _spec()
    wrong_contract["contract_format_version"] = 2
    issues, _ = contract_resources(wrong_contract)
    assert {issue.code for issue in issues} == {"UNSUPPORTED_CONTRACT_FORMAT_VERSION"}

    wrong_binding = _spec()
    wrong_binding["binding"]["binding_version"] = 2
    issues, _ = contract_resources(wrong_binding)
    assert "UNSUPPORTED_BINDING_VERSION" in {issue.code for issue in issues}


def test_v1_requires_one_to_one_semantic_and_binding_resources() -> None:
    missing_binding = _spec()
    missing_binding["binding"]["packages"][0]["resources"].pop()

    issues, resources = contract_resources(missing_binding)

    assert "SQLMESH_BINDING_RESOURCE_NOT_FOUND" in {issue.code for issue in issues}
    assert [resource.semantic_model_id for resource in resources] == ["customers"]

    missing_semantic = _spec()
    missing_semantic["semantic"]["packages"][0]["resources"].pop()
    issues, _ = contract_resources(missing_semantic)
    assert "SEMANTIC_RESOURCE_NOT_FOUND" in {issue.code for issue in issues}


@pytest.mark.parametrize(
    ("mutate", "expected_code"),
    [
        (lambda spec: spec["semantic"].pop("producer"), "INVALID_CONTRACT"),
        (
            lambda spec: spec["semantic"]["packages"][0].pop("package_schema_version"),
            "PACKAGE_SCHEMA_VERSION_REQUIRED",
        ),
        (
            lambda spec: spec["semantic"]["packages"][0].pop("semantic_hash"),
            "INVALID_SEMANTIC_PACKAGE",
        ),
        (
            lambda spec: spec["binding"]["packages"][0]["resources"][0].pop("sqlmesh_model"),
            "INVALID_BINDING_RESOURCE",
        ),
        (
            lambda spec: spec["binding"]["packages"][0]["resources"][0].update({"dbt_model": "customers"}),
            "INVALID_BINDING_RESOURCE",
        ),
        (
            lambda spec: spec["binding"]["packages"][0]["resources"][0].update({"tags": [""]}),
            "INVALID_BINDING_RESOURCE",
        ),
        (
            lambda spec: spec["binding"].update({"producer": None}),
            "INVALID_CONTRACT",
        ),
        (
            lambda spec: spec["binding"]["packages"][0].update({"policy": None}),
            "INVALID_BINDING_PACKAGE",
        ),
        (
            lambda spec: spec["binding"]["packages"][0].update({"accepted_semantic_hashes": None}),
            "INVALID_BINDING_PACKAGE",
        ),
        (
            lambda spec: spec["semantic"]["packages"][0].update({"namespace": None}),
            "INVALID_SEMANTIC_PACKAGE",
        ),
        (
            lambda spec: spec["semantic"]["packages"][0]["resources"][0].update({"relation": None}),
            "INVALID_SEMANTIC_RESOURCE",
        ),
        (
            lambda spec: spec["semantic"]["packages"][0]["resources"][0]["columns"][0].update({"data_type": None}),
            "INVALID_SEMANTIC_COLUMN",
        ),
        (
            lambda spec: spec.update({"unexpected": True}),
            "INVALID_CONTRACT",
        ),
    ],
)
def test_v1_runtime_rejects_schema_invalid_contracts(mutate, expected_code: str) -> None:
    spec = _spec()
    mutate(spec)

    issues, _ = contract_resources(spec)

    assert expected_code in {issue.code for issue in issues}
    with pytest.raises(jsonschema.ValidationError):
        _local_composed_validator().validate(spec)


def test_v1_rejects_duplicate_semantic_and_binding_resource_ids() -> None:
    duplicate_semantic = _spec()
    duplicate_semantic["semantic"]["packages"][0]["resources"].append(
        deepcopy(duplicate_semantic["semantic"]["packages"][0]["resources"][0])
    )
    issues, _ = contract_resources(duplicate_semantic)
    assert "DUPLICATE_SEMANTIC_RESOURCE" in {issue.code for issue in issues}

    duplicate_binding = _spec()
    duplicate_binding["binding"]["packages"][0]["resources"].append(
        deepcopy(duplicate_binding["binding"]["packages"][0]["resources"][0])
    )
    issues, _ = contract_resources(duplicate_binding)
    assert "DUPLICATE_BINDING_RESOURCE" in {issue.code for issue in issues}


def test_explicit_empty_contract_is_not_replaced_by_default_file(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "sqlmesh_semantic_rails_contracts.checker.load_sqlmesh_snapshots",
        lambda *_args, **_kwargs: {},
    )

    report = check_project(project_dir=ROOT / "integration_tests" / "basic", contract={})

    assert report["ok"] is False
    assert report["summary"]["resource_count"] == 0
    assert {issue["code"] for issue in report["issues"]} == {"INVALID_CONTRACT"}


def test_explicit_null_contract_wrapper_is_rejected(tmp_path: Path) -> None:
    contract_file = tmp_path / "contract.yml"
    contract_file.write_text("semantic_rails_contracts: null\n", encoding="utf-8")

    with pytest.raises(ValueError, match="semantic_rails_contracts must be a mapping"):
        load_contract_file(contract_file)


def test_report_metadata_can_describe_unsupported_and_malformed_versions() -> None:
    from sqlmesh_semantic_rails_contracts._contracts import contract_metadata

    unsupported = _spec()
    unsupported["contract_format_version"] = 2
    assert contract_metadata(unsupported)["contract_format_version"] == 2

    malformed = _spec()
    malformed["contract_format_version"] = "future"
    malformed["binding"]["binding_version"] = True
    assert contract_metadata(malformed)["contract_format_version"] is None
    assert contract_metadata(malformed)["binding_version"] is None


def test_legacy_contracts_are_dual_read_with_a_migration_warning() -> None:
    issues, resources = contract_resources(
        {
            "packages": [
                {
                    "package_id": "legacy",
                    "models": [
                        {
                            "semantic_model_id": "customers",
                            "sqlmesh_model": "semantic_rails.customers",
                            "columns": [{"name": "customer_id"}],
                        }
                    ],
                }
            ]
        }
    )

    assert [resource.semantic_model_id for resource in resources] == ["customers"]
    assert {issue.code for issue in issues} == {"LEGACY_CONTRACT_FORMAT"}
    assert issues[0].to_dict()["severity"] == "warning"


def test_v1_rejects_binding_owned_columns() -> None:
    spec = _spec()
    spec["binding"]["packages"][0]["resources"][0]["columns"] = [{"name": "spoofed"}]

    issues, _ = contract_resources(spec)

    assert "INVALID_MODEL_CONTRACT" in {issue.code for issue in issues}


def test_binding_and_validation_report_schemas() -> None:
    spec = _spec()
    binding_schema = json.loads((ROOT / "schemas" / "sqlmesh_binding.v1.json").read_text())
    canonical_report_schema = json.loads((ROOT / "schemas" / "validation_report.v1.json").read_text())
    report_schema = json.loads((ROOT / "schemas" / "sqlmesh_validation_report.v1.json").read_text())
    registry = Registry().with_resource(
        canonical_report_schema["$id"],
        Resource.from_contents(canonical_report_schema),
    )
    for schema in (binding_schema, canonical_report_schema, report_schema):
        jsonschema.Draft202012Validator.check_schema(schema)
    jsonschema.Draft202012Validator(binding_schema).validate(spec["binding"])

    report = check_project(
        project_dir=ROOT / "integration_tests" / "basic",
        contract=spec,
    )
    jsonschema.Draft202012Validator(canonical_report_schema).validate(report)
    jsonschema.Draft202012Validator(report_schema, registry=registry).validate(report)


def test_validation_report_uses_canonical_warning_severity() -> None:
    spec = _spec("semantic_rails_contract_failure.yml")
    spec["binding"]["packages"][0]["policy"]["severity"] = "warning"

    report = check_project(
        project_dir=ROOT / "integration_tests" / "basic",
        contract=spec,
    )

    assert report["ok"] is True
    assert report["summary"]["warning_count"] == 1
    assert report["issues"][0]["severity"] == "warning"


def test_canonical_engine_schema_accepts_composed_contract() -> None:
    semantic_text = _engine_contract_text("semantic_contract.v1.json")
    semantic_schema = json.loads(semantic_text)
    binding_schema = json.loads((ROOT / "schemas" / "sqlmesh_binding.v1.json").read_text())
    composed_schema = json.loads((ROOT / "schemas" / "sqlmesh_contract.v1.json").read_text())
    registry = (
        Registry()
        .with_resource(semantic_schema["$id"], Resource.from_contents(semantic_schema))
        .with_resource(binding_schema["$id"], Resource.from_contents(binding_schema))
    )
    for schema in (semantic_schema, binding_schema, composed_schema):
        jsonschema.Draft202012Validator.check_schema(schema)
    jsonschema.Draft202012Validator(composed_schema, registry=registry).validate(_spec())


def test_vendored_engine_schemas_match_exact_candidate_bytes() -> None:
    for name in ("semantic_contract.v1.json", "validation_report.v1.json"):
        candidate = _engine_contract_text(name)
        vendored = (ROOT / "schemas" / name).read_text(encoding="utf-8")
        assert vendored == candidate
        assert json.loads(candidate)["$id"].startswith("https://semantic-rails.com/schemas/")


def test_packaged_schema_accessor_loads_complete_offline_registry() -> None:
    schemas = {name: load_schema(name) for name in SCHEMA_NAMES}
    assert set(schemas) == {
        "semantic_contract.v1.json",
        "sqlmesh_binding.v1.json",
        "sqlmesh_contract.v1.json",
        "sqlmesh_validation_report.v1.json",
        "validation_report.v1.json",
    }
    assert all(schema["$id"].startswith("https://semantic-rails.com/schemas/") for schema in schemas.values())


def test_engine_export_contains_only_physical_source_columns() -> None:
    from sqlmesh_semantic_rails_contracts.exporter import (
        SemanticRailsProducerUnavailable,
        export_semantic_contract,
    )

    try:
        payload = export_semantic_contract(_engine_fixtures() / "semantic_rails_fixture")
    except SemanticRailsProducerUnavailable:
        pytest.skip("The optional semantic-rails producer is not installed")
    resources = {
        resource["semantic_model_id"]: resource
        for package in payload["semantic"]["packages"]
        for resource in package["resources"]
    }
    assert {column["name"] for column in resources["orders"]["columns"]} == {
        "customer_id",
        "order_id",
    }
    assert {column["name"] for column in resources["revenue"]["columns"]} == {
        "customer_id",
        "order_amount",
        "order_id",
        "ordered_at",
    }


def test_export_selects_matching_packages_and_rejects_missing_models(monkeypatch, capsys) -> None:
    from sqlmesh_semantic_rails_contracts import cli, exporter

    neutral = _spec()
    neutral.pop("binding")
    unselected = deepcopy(neutral["semantic"]["packages"][0])
    unselected["package_id"] = "unselected_package"
    unselected["resources"] = [{"semantic_model_id": "other", "columns": []}]
    neutral["semantic"]["packages"].append(unselected)
    monkeypatch.setattr(exporter, "export_semantic_contract", lambda _, **__: deepcopy(neutral))

    assert cli.main(["export", ".", "--include-model", "customers"]) == 0
    payload = yaml.safe_load(capsys.readouterr().out)["semantic_rails_contracts"]
    assert [p["package_id"] for p in payload["semantic"]["packages"]] == ["semantic_fixture"]
    assert [p["package_id"] for p in payload["binding"]["packages"]] == ["semantic_fixture"]
    assert contract_resources(payload)[0] == []
    _local_composed_validator().validate(payload)
    with pytest.raises(ValueError, match="Included models were not found"):
        cli.main(["export", ".", "--include-model", "absent"])


def test_export_check_reports_a_contract_that_no_longer_fits_the_package(tmp_path, monkeypatch, capsys) -> None:
    from sqlmesh_semantic_rails_contracts import cli, exporter

    package = _spec()
    package.pop("binding")
    exported_with: list[bool] = []

    def export(_, *, physical_types=True):
        exported_with.append(physical_types)
        return deepcopy(package)

    monkeypatch.setattr(exporter, "export_semantic_contract", export)
    path = tmp_path / "contract.yml"
    assert cli.main(["export", ".", "--output", str(path)]) == 0
    exported_with.clear()

    def check(*extra: str) -> list[str]:
        before = path.read_bytes()
        try:
            assert cli.main(["export", ".", "--check", str(path), *extra]) == 0
            return []
        except SystemExit as stop:
            *lines, advice = str(stop.code).splitlines()
            assert advice == "Export the contract again and commit it."
            return lines
        finally:
            assert path.read_bytes() == before

    assert check() == []
    assert exported_with == [False]

    rows = package["semantic"]["packages"][0]
    rows["semantic_hash"] = "sha256:" + "0" * 64
    package["semantic"]["producer"]["version"] = "9.9.9"
    rows["resources"][0]["columns"][0].pop("data_type")
    rows["resources"][0]["columns"][0].update(name="CUSTOMER_ID", required_by=["reworded"])
    path.write_text("# A comment.\n" + path.read_text())
    assert check() == []

    orders = rows["resources"][1]
    orders["columns"].append({"name": "shipping_usd", "required_by": []})
    added = "CONTRACT_OUT_OF_DATE orders: the package reads column shipping_usd, the contract doesn't have it"
    assert check() == [added]
    assert check("--include-model", "customers") == []
    orders["columns"] = [{"name": "order_id", "required_by": []}]
    orders["relation"] = "main.fct_orders"
    assert check() == [
        "CONTRACT_OUT_OF_DATE orders: the package reads table main.fct_orders, the contract has none",
        "CONTRACT_OUT_OF_DATE orders: the contract has column customer_id, the package doesn't read it",
    ]
    rows["resources"][1]["semantic_model_id"] = "sales"
    assert check() == [
        "CONTRACT_OUT_OF_DATE orders: the contract has this model, the package doesn't have it",
        "CONTRACT_OUT_OF_DATE sales: the package has this model, the contract doesn't have it",
    ]
    rows["package_id"] = "renamed"
    assert check() == ["CONTRACT_OUT_OF_DATE renamed: the contract doesn't have this package"]

    path.write_text("packages: []\n")
    with pytest.raises(SystemExit, match="holds no readable composed Semantic Rails contract"):
        cli.main(["export", ".", "--check", str(path)])


def test_engine_metric_corpus_reaches_native_sqlmesh_graph(tmp_path) -> None:
    engine = pytest.importorskip("semantic_rails.contracts")
    from sqlmesh_semantic_rails_contracts.cli import main

    # Natively authored package for the engine corpus; the engine owns the
    # corpus identity and expected metric IDs.
    package_dir = _engine_fixtures() / "portable_customers"
    corpus = engine.load_contract_fixture("metric_portability.v1.json")
    portable = engine.export_metric_portability(package_dir)
    assert (portable["package"]["id"], portable["package"]["namespace"]) == (corpus["package_id"], corpus["namespace"])
    assert [row["id"] for row in portable["metrics"]] == corpus["expected_metric_ids"]
    output = tmp_path / "contract.yml"
    assert main(["export", str(package_dir), "--sqlmesh-model-prefix", "semantic_rails.", "--output", str(output)]) == 0
    bound = load_contract_file(output)
    assert bound["semantic"]["packages"][0]["semantic_hash"] == portable["package"]["semantic_hash"]
    report = check_project(project_dir=ROOT / "integration_tests/basic", contract=bound)
    assert report["ok"], report["issues"]
    # Native checking consumes only the validation/binding payload, with no
    # import of the portability producer or framework importer on that path.
    bound["semantic"]["packages"][0]["resources"][0]["columns"].append(
        {"name": "missing_governed_column", "required_by": corpus["expected_metric_ids"]}
    )
    rejected = check_project(project_dir=ROOT / "integration_tests/basic", contract=bound)
    assert not rejected["ok"]
    assert "SQLMESH_COLUMN_MISSING" in {row["code"] for row in rejected["issues"]}


def test_engine_0_4_contract_shape_checks_natively() -> None:
    # Engine 0.4 qualifies relations, leaves untyped columns without data_type,
    # and may list a column no definition names (required_by: []).
    spec = _spec()
    for resource in spec["semantic"]["packages"][0]["resources"]:
        resource["relation"] = f"semantic_rails.{resource['semantic_model_id']}"
        for column in resource["columns"]:
            column.pop("data_type")
    spec["semantic"]["packages"][0]["resources"][0]["columns"][1]["required_by"] = []
    _local_composed_validator().validate(spec)
    report = check_project(project_dir=ROOT / "integration_tests" / "basic", contract=spec)
    assert report["ok"], report["issues"]

    spec["semantic"]["packages"][0]["resources"][0]["columns"].append(
        {"name": "missing_engine_0_4_column", "required_by": []}
    )
    rejected = check_project(project_dir=ROOT / "integration_tests" / "basic", contract=spec)
    assert {row["code"] for row in rejected["issues"]} == {"SQLMESH_COLUMN_MISSING"}


def _customers_project(tmp_path: Path, old: str, new: str) -> Path:
    """A copy of the basic project with one edit to its customers model."""
    project = tmp_path / "basic"
    shutil.copytree(
        ROOT / "integration_tests" / "basic", project, ignore=shutil.ignore_patterns("target", ".cache", "logs")
    )
    model = project / "models" / "customers.sql"
    text = model.read_text()
    assert old in text
    model.write_text(text.replace(old, new))
    return project


NAME_COLUMN = "  CAST('Ada Lovelace' AS TEXT) AS customer_name,\n"
QUERY = "SELECT\n  CAST(1 AS INTEGER) AS customer_id,\n" + NAME_COLUMN + "  CAST('active' AS TEXT) AS customer_status"


def test_declared_column_the_query_no_longer_returns_is_missing(tmp_path) -> None:
    report = check_project(project_dir=_customers_project(tmp_path, NAME_COLUMN, ""), contract=_spec())
    assert [(row["code"], row["semantic_model_id"]) for row in report["issues"]] == [
        ("SQLMESH_COLUMN_MISSING", "customers")
    ]
    assert "customer_name" in report["issues"][0]["message"]


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("AS customer_name", "AS CUSTOMER_NAME"),
        (QUERY, "SELECT * FROM raw.unlisted"),
        ("'active' AS TEXT) AS customer_status", "'active' AS TEXT) AS customer_status, 1 + 1"),
    ],
    ids=["letter-case", "star", "unnamed-output"],
)
def test_declared_columns_stay_when_the_query_is_unclear_or_agrees(tmp_path, old: str, new: str) -> None:
    report = check_project(project_dir=_customers_project(tmp_path, old, new), contract=_spec())
    assert report["ok"], report["issues"]


def test_managed_columns_are_not_missing_from_the_query(tmp_path) -> None:
    project = _customers_project(tmp_path, "kind FULL", "kind SCD_TYPE_2_BY_COLUMN (unique_key customer_id, columns *)")
    model = project / "models" / "customers.sql"
    model.write_text(
        model.read_text().replace("status TEXT\n", "status TEXT, valid_from TIMESTAMP, valid_to TIMESTAMP\n")
    )
    spec = _spec()
    del spec["binding"]["packages"][0]["resources"][0]["sqlmesh_kind"]
    columns = spec["semantic"]["packages"][0]["resources"][0]["columns"]
    columns += [{"name": name, "required_by": []} for name in ("valid_from", "valid_to")]
    report = check_project(project_dir=project, contract=spec)
    assert report["ok"], report["issues"]


@pytest.mark.parametrize(
    ("relation", "binding", "reads_another_table"),
    [
        ("semantic_rails.fct_orders", {}, True),
        ('warehouse.main."Fct_Orders"', {}, True),
        ("semantic_rails.orders", {}, False),
        ('another_schema."ORDERS"', {}, False),
        ("fct_orders", {}, False),
        ("semantic_rails.fct_orders", {"sqlmesh_identifier": "orders"}, False),
        ("semantic_rails.fct_orders", {"sqlmesh_relation_name": "basic.semantic_rails.orders"}, False),
    ],
)
def test_relation_names_the_table_the_bound_model_builds(relation, binding, reads_another_table) -> None:
    spec = _spec()
    spec["semantic"]["packages"][0]["resources"][1]["relation"] = relation
    spec["binding"]["packages"][0]["resources"][1].update(binding)
    issues = check_project(project_dir=ROOT / "integration_tests" / "basic", contract=spec)["issues"]
    assert [row["code"] for row in issues] == ["SQLMESH_RELATION_MISMATCH"] * reads_another_table
    if reads_another_table:
        assert f"package reads {relation}, SQLMesh builds orders." in issues[0]["message"]


def test_export_keeps_columns_the_warehouse_lacks() -> None:
    from sqlmesh_semantic_rails_contracts.exporter import export_semantic_contract

    calls: list[bool] = []

    def engine_export(path, *, physical_types=True):
        calls.append(physical_types)
        columns = [
            {"name": "customer_id", "required_by": ["key:customer"]},
            {"name": "customer_name", "required_by": ["attribute:customer.customer_name"]},
        ]
        if physical_types:  # engine 0.4: typed, and customer_name, which the table lacks, is gone
            columns = [{"name": "customer_id", "data_type": "integer", "required_by": ["key:customer"]}]
        resource = {"semantic_model_id": "customers", "columns": columns}
        return {"contract_format_version": 1, "semantic": {"packages": [{"package_id": "p", "resources": [resource]}]}}

    def columns(payload):
        return payload["semantic"]["packages"][0]["resources"][0]["columns"]

    assert columns(export_semantic_contract(".", engine_export=engine_export)) == [
        {"name": "customer_id", "data_type": "integer", "required_by": ["key:customer"]},
        {"name": "customer_name", "required_by": ["attribute:customer.customer_name"]},
    ]
    assert calls == [False, True]
    calls.clear()
    untyped = columns(export_semantic_contract(".", physical_types=False, engine_export=engine_export))
    assert calls == [False]
    assert all("data_type" not in column for column in untyped)
    # Engine 0.3.0 and 0.3.1 take no physical_types: one call, as before.
    assert export_semantic_contract(".", engine_export=lambda path: engine_export(path))["contract_format_version"] == 1


def test_engine_0_4_warehouse_types_never_drop_a_contract_column(tmp_path, monkeypatch) -> None:
    if _engine_fixtures().name != "engine_0_4":
        pytest.skip("Only engine 0.4 drops a column the warehouse lacks")
    import duckdb
    from semantic_rails.contracts import export_semantic_contract as engine_export

    from sqlmesh_semantic_rails_contracts.exporter import export_semantic_contract

    fixture = _engine_fixtures() / "semantic_rails_fixture"
    database = tmp_path / "fixture.duckdb"
    with duckdb.connect(str(database)) as connection:
        connection.execute("CREATE SCHEMA semantic_rails")
        connection.execute("CREATE TABLE semantic_rails.customers (customer_id INTEGER)")
    monkeypatch.setenv("SEMANTIC_RAILS_FIXTURE_DUCKDB", str(database))

    def customers(payload):
        rows = {r["semantic_model_id"]: r for p in payload["semantic"]["packages"] for r in p["resources"]}
        return [(column["name"], column.get("data_type")) for column in rows["customers"]["columns"]]

    # The engine alone drops customer_name, which this warehouse lacks.
    assert customers(engine_export(fixture)) == [("customer_id", "integer")]
    assert customers(export_semantic_contract(fixture)) == [("customer_id", "integer"), ("customer_name", None)]
    untyped = customers(export_semantic_contract(fixture, physical_types=False))
    assert untyped == [("customer_id", None), ("customer_name", None)]
