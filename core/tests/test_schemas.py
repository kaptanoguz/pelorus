from pelorus_core.schema_export import main


def test_committed_schemas_are_current():
    assert main(["--check"]) == 0, "run: python -m pelorus_core.schema_export"
