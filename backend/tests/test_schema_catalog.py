from app.services.schema_catalog import SchemaCatalog


def test_catalog_contains_all_project1_objects() -> None:
    catalog = SchemaCatalog()
    names = {t.full_name for t in catalog.tables}
    expected = {
        "marts.mart_hourly_energy_mix",
        "marts.mart_daily_energy_summary",
        "marts.mart_data_quality_daily",
        "staging.stg_smard_measurements",
        "staging.stg_ingestion_runs",
        "staging.stg_quarantine_records",
        "raw.ingestion_runs",
        "raw.smard_measurements",
        "quarantine.smard_rejected_records",
    }
    assert expected == names


def test_select_relevant_tables_prioritizes_quality_and_quarantine() -> None:
    catalog = SchemaCatalog()
    selected = catalog.select_relevant_tables("How many quarantined records by failure_type?")
    assert "staging.stg_quarantine_records" in selected
    assert "marts.mart_data_quality_daily" in selected


def test_select_relevant_tables_german_wind_solar() -> None:
    catalog = SchemaCatalog()
    selected = catalog.select_relevant_tables("Vergleiche tägliche Wind und Solar Erzeugung")
    assert "marts.mart_daily_energy_summary" in selected


def test_render_prompt_schema_includes_negative_price_note() -> None:
    catalog = SchemaCatalog()
    prompt = catalog.render_prompt_schema(["marts.mart_hourly_energy_mix"])
    assert "marts.mart_hourly_energy_mix" in prompt
    assert "day_ahead_price_eur_mwh" in prompt
    assert "negative" in prompt.lower()
