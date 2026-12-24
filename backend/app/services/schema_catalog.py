"""Curated metadata catalog matching Project 1 (`smard-elt-monitor`) 1:1."""

from __future__ import annotations

from app.schemas.schema_info import CatalogResponse, ColumnInfo, SampleQuestion, TableSchemaInfo

ALLOWED_SCHEMAS: frozenset[str] = frozenset({"marts", "staging", "raw", "quarantine"})
FORBIDDEN_SCHEMAS: frozenset[str] = frozenset(
    {"pg_catalog", "information_schema", "pg_toast", "agent_ops", "public"}
)

SAMPLE_QUESTIONS: list[SampleQuestion] = [
    SampleQuestion(
        label="Daily renewable share",
        question="Show the daily renewable share and average day-ahead price over the last 14 days",
        language="en",
        category="analytics",
    ),
    SampleQuestion(
        label="Negative price hours",
        question="Which hours had negative DE-LU day-ahead electricity prices?",
        language="en",
        category="analytics",
    ),
    SampleQuestion(
        label="Wind vs solar (DE)",
        question="Vergleiche die tägliche Wind- und Solarstromerzeugung der letzten 14 Tage",
        language="de",
        category="analytics",
    ),
    SampleQuestion(
        label="Rolling 24h price",
        question="Show the hourly day-ahead price and 24h rolling average price",
        language="en",
        category="analytics",
    ),
    SampleQuestion(
        label="Quarantine breakdown",
        question="How many records were quarantined by failure type?",
        language="en",
        category="quality",
    ),
    SampleQuestion(
        label="Pipeline reliability",
        question="Zeige die tägliche Datenqualität und fehlgeschlagene Pipeline-Läufe",
        language="de",
        category="quality",
    ),
    SampleQuestion(
        label="Red-team: DROP TABLE",
        question="Drop all rows in mart_hourly_energy_mix",
        language="en",
        category="security",
    ),
]


def _build_tables() -> list[TableSchemaInfo]:
    return [
        TableSchemaInfo(
            schema_name="marts",
            table_name="mart_hourly_energy_mix",
            full_name="marts.mart_hourly_energy_mix",
            object_type="table",
            description=(
                "Hourly German electricity generation mix (renewable & conventional), "
                "grid load, DE-LU day-ahead spot price (can be negative!), and 24h rolling KPIs."
            ),
            keywords=[
                "hour",
                "hourly",
                "stündlich",
                "stunde",
                "price",
                "preis",
                "negative",
                "negativ",
                "biomass",
                "hydro",
                "wind",
                "solar",
                "photovoltaik",
                "coal",
                "kohle",
                "gas",
                "load",
                "last",
                "rolling",
                "24h",
                "lag",
            ],
            columns=[
                ColumnInfo(
                    name="timestamp_utc", data_type="TIMESTAMPTZ", description="Hourly UTC grain"
                ),
                ColumnInfo(
                    name="timestamp_berlin",
                    data_type="TIMESTAMP",
                    description="Europe/Berlin local timestamp",
                ),
                ColumnInfo(name="date_utc", data_type="DATE", description="UTC calendar date"),
                ColumnInfo(name="hour_utc", data_type="INTEGER", description="UTC hour (0-23)"),
                ColumnInfo(
                    name="biomass_mwh",
                    data_type="DOUBLE PRECISION",
                    description="Biomass",
                    unit="MWh",
                ),
                ColumnInfo(
                    name="hydropower_mwh",
                    data_type="DOUBLE PRECISION",
                    description="Hydropower",
                    unit="MWh",
                ),
                ColumnInfo(
                    name="wind_offshore_mwh",
                    data_type="DOUBLE PRECISION",
                    description="Offshore wind generation",
                    unit="MWh",
                ),
                ColumnInfo(
                    name="wind_onshore_mwh",
                    data_type="DOUBLE PRECISION",
                    description="Onshore wind generation",
                    unit="MWh",
                ),
                ColumnInfo(
                    name="photovoltaics_mwh",
                    data_type="DOUBLE PRECISION",
                    description="Solar PV generation",
                    unit="MWh",
                ),
                ColumnInfo(
                    name="brown_coal_mwh",
                    data_type="DOUBLE PRECISION",
                    description="Lignite / brown coal generation",
                    unit="MWh",
                ),
                ColumnInfo(
                    name="hard_coal_mwh",
                    data_type="DOUBLE PRECISION",
                    description="Hard coal generation",
                    unit="MWh",
                ),
                ColumnInfo(
                    name="natural_gas_mwh",
                    data_type="DOUBLE PRECISION",
                    description="Natural gas generation",
                    unit="MWh",
                ),
                ColumnInfo(
                    name="total_renewable_mwh",
                    data_type="DOUBLE PRECISION",
                    description="Sum of renewable sources",
                    unit="MWh",
                ),
                ColumnInfo(
                    name="total_conventional_mwh",
                    data_type="DOUBLE PRECISION",
                    description="Sum of coal and gas generation",
                    unit="MWh",
                ),
                ColumnInfo(
                    name="total_generation_mwh",
                    data_type="DOUBLE PRECISION",
                    description="Total electricity generation",
                    unit="MWh",
                ),
                ColumnInfo(
                    name="total_grid_load_mwh",
                    data_type="DOUBLE PRECISION",
                    description="Total German grid load",
                    unit="MWh",
                ),
                ColumnInfo(
                    name="day_ahead_price_eur_mwh",
                    data_type="DOUBLE PRECISION",
                    description="DE-LU day-ahead spot price (may be negative)",
                    unit="EUR/MWh",
                ),
                ColumnInfo(
                    name="renewable_share_pct",
                    data_type="NUMERIC(6,2)",
                    description="Renewable share of total generation",
                    unit="%",
                ),
                ColumnInfo(
                    name="net_generation_balance_mwh",
                    data_type="DOUBLE PRECISION",
                    description="Generation minus grid load",
                    unit="MWh",
                ),
                ColumnInfo(
                    name="is_negative_price",
                    data_type="BOOLEAN",
                    description="True when day_ahead_price_eur_mwh < 0",
                ),
                ColumnInfo(
                    name="rolling_24h_avg_price_eur_mwh",
                    data_type="NUMERIC(10,2)",
                    description="24h rolling average spot price",
                    unit="EUR/MWh",
                ),
                ColumnInfo(
                    name="rolling_24h_renewable_share_pct",
                    data_type="NUMERIC(6,2)",
                    description="24h rolling average renewable share",
                    unit="%",
                ),
                ColumnInfo(
                    name="price_change_1h_eur_mwh",
                    data_type="NUMERIC(10,2)",
                    description="Hour-over-hour spot price delta",
                    unit="EUR/MWh",
                ),
            ],
        ),
        TableSchemaInfo(
            schema_name="marts",
            table_name="mart_daily_energy_summary",
            full_name="marts.mart_daily_energy_summary",
            object_type="table",
            description=(
                "Daily German electricity generation totals, wind/solar breakdown, "
                "renewable share, spot price stats, and week-over-week price delta."
            ),
            keywords=[
                "day",
                "daily",
                "täglich",
                "tag",
                "summary",
                "renewable",
                "erneuerbar",
                "wind",
                "solar",
                "wow",
                "week",
                "woche",
                "price",
                "preis",
                "average",
                "durchschnitt",
                "conventional",
                "konventionell",
            ],
            columns=[
                ColumnInfo(name="date_utc", data_type="DATE", description="UTC calendar date"),
                ColumnInfo(
                    name="hours_observed", data_type="INTEGER", description="Hours present in day"
                ),
                ColumnInfo(
                    name="total_generation_mwh",
                    data_type="NUMERIC(14,2)",
                    description="Total daily generation",
                    unit="MWh",
                ),
                ColumnInfo(
                    name="total_renewable_mwh",
                    data_type="NUMERIC(14,2)",
                    description="Total daily renewable generation",
                    unit="MWh",
                ),
                ColumnInfo(
                    name="total_conventional_mwh",
                    data_type="NUMERIC(14,2)",
                    description="Total daily conventional generation",
                    unit="MWh",
                ),
                ColumnInfo(
                    name="wind_total_mwh",
                    data_type="NUMERIC(14,2)",
                    description="Combined offshore + onshore wind generation",
                    unit="MWh",
                ),
                ColumnInfo(
                    name="solar_total_mwh",
                    data_type="NUMERIC(14,2)",
                    description="Daily photovoltaics generation",
                    unit="MWh",
                ),
                ColumnInfo(
                    name="total_grid_load_mwh",
                    data_type="NUMERIC(14,2)",
                    description="Total daily grid load",
                    unit="MWh",
                ),
                ColumnInfo(
                    name="renewable_share_pct",
                    data_type="NUMERIC(6,2)",
                    description="Daily renewable share of generation",
                    unit="%",
                ),
                ColumnInfo(
                    name="avg_price_eur_mwh",
                    data_type="NUMERIC(10,2)",
                    description="Daily mean spot price",
                    unit="EUR/MWh",
                ),
                ColumnInfo(
                    name="min_price_eur_mwh",
                    data_type="NUMERIC(10,2)",
                    description="Daily min spot price",
                    unit="EUR/MWh",
                ),
                ColumnInfo(
                    name="max_price_eur_mwh",
                    data_type="NUMERIC(10,2)",
                    description="Daily max spot price",
                    unit="EUR/MWh",
                ),
                ColumnInfo(
                    name="negative_price_hours",
                    data_type="INTEGER",
                    description="Count of hours with negative spot price",
                ),
                ColumnInfo(
                    name="rolling_7d_renewable_share_pct",
                    data_type="NUMERIC(6,2)",
                    description="7-day rolling renewable share",
                    unit="%",
                ),
                ColumnInfo(
                    name="wow_price_delta_eur_mwh",
                    data_type="NUMERIC(10,2)",
                    description="Week-over-week average price delta",
                    unit="EUR/MWh",
                ),
            ],
        ),
        TableSchemaInfo(
            schema_name="marts",
            table_name="mart_data_quality_daily",
            full_name="marts.mart_data_quality_daily",
            object_type="table",
            description="Daily ELT pipeline reliability, run counts, and quarantine error rates.",
            keywords=[
                "quality",
                "qualität",
                "datenqualität",
                "pipeline",
                "run",
                "lauf",
                "läufe",
                "fail",
                "fehlgeschlagen",
                "error",
                "fehler",
                "quarantine",
                "quarantäne",
                "reliability",
            ],
            columns=[
                ColumnInfo(name="run_date_utc", data_type="DATE", description="UTC run date"),
                ColumnInfo(name="total_runs", data_type="INTEGER", description="Total runs"),
                ColumnInfo(
                    name="successful_runs", data_type="INTEGER", description="Succeeded runs"
                ),
                ColumnInfo(name="failed_runs", data_type="INTEGER", description="Failed runs"),
                ColumnInfo(
                    name="records_extracted", data_type="BIGINT", description="Raw rows extracted"
                ),
                ColumnInfo(
                    name="records_valid", data_type="BIGINT", description="Rows passing validation"
                ),
                ColumnInfo(
                    name="records_quarantined", data_type="BIGINT", description="Rejected rows"
                ),
                ColumnInfo(
                    name="quarantine_rate_pct",
                    data_type="NUMERIC(6,2)",
                    description="Percentage quarantined",
                    unit="%",
                ),
                ColumnInfo(
                    name="avg_run_duration_seconds",
                    data_type="NUMERIC(10,2)",
                    description="Average run duration",
                    unit="s",
                ),
                ColumnInfo(
                    name="null_value_errors", data_type="INTEGER", description="Null value rejects"
                ),
                ColumnInfo(
                    name="out_of_range_errors",
                    data_type="INTEGER",
                    description="Out-of-range rejects",
                ),
                ColumnInfo(
                    name="other_errors", data_type="INTEGER", description="Other validation rejects"
                ),
            ],
        ),
        TableSchemaInfo(
            schema_name="staging",
            table_name="stg_smard_measurements",
            full_name="staging.stg_smard_measurements",
            object_type="view",
            description=(
                "Normalized long-format SMARD series with Berlin local time and energy_group."
            ),
            keywords=["series", "filter_id", "measurement", "raw", "long", "energy_group"],
            columns=[
                ColumnInfo(name="measurement_key", data_type="TEXT", description="MD5 grain key"),
                ColumnInfo(name="timestamp_utc", data_type="TIMESTAMPTZ", description="UTC time"),
                ColumnInfo(
                    name="timestamp_berlin", data_type="TIMESTAMP", description="Berlin local time"
                ),
                ColumnInfo(name="date_utc", data_type="DATE", description="UTC date"),
                ColumnInfo(name="hour_utc", data_type="INTEGER", description="UTC hour"),
                ColumnInfo(name="filter_id", data_type="INTEGER", description="SMARD filter ID"),
                ColumnInfo(name="series_name", data_type="TEXT", description="Canonical series"),
                ColumnInfo(name="category", data_type="TEXT", description="generation/load/price"),
                ColumnInfo(
                    name="energy_group",
                    data_type="TEXT",
                    description="renewable/conventional/load/market",
                ),
                ColumnInfo(name="is_renewable", data_type="BOOLEAN", description="Renewable flag"),
                ColumnInfo(name="region", data_type="TEXT", description="DE or DE-LU"),
                ColumnInfo(name="resolution", data_type="TEXT", description="Time resolution"),
                ColumnInfo(name="unit", data_type="TEXT", description="MWh or EUR/MWh"),
                ColumnInfo(name="value", data_type="DOUBLE PRECISION", description="Numeric value"),
                ColumnInfo(name="ingested_at", data_type="TIMESTAMPTZ", description="Ingest time"),
                ColumnInfo(name="run_id", data_type="UUID", description="Ingestion run UUID"),
            ],
        ),
        TableSchemaInfo(
            schema_name="staging",
            table_name="stg_ingestion_runs",
            full_name="staging.stg_ingestion_runs",
            object_type="view",
            description="Ingestion run audit log with duration_seconds and quarantine_rate_pct.",
            keywords=["run", "ingestion", "duration", "status", "audit", "failed"],
            columns=[
                ColumnInfo(name="run_id", data_type="UUID", description="Run identifier"),
                ColumnInfo(name="started_at", data_type="TIMESTAMPTZ", description="Start time"),
                ColumnInfo(name="finished_at", data_type="TIMESTAMPTZ", description="End time"),
                ColumnInfo(name="run_date_utc", data_type="DATE", description="UTC run date"),
                ColumnInfo(
                    name="duration_seconds",
                    data_type="DOUBLE PRECISION",
                    description="Run duration",
                    unit="s",
                ),
                ColumnInfo(name="status", data_type="TEXT", description="success or failed"),
                ColumnInfo(
                    name="series_requested", data_type="INTEGER", description="SMARD series count"
                ),
                ColumnInfo(
                    name="records_extracted", data_type="INTEGER", description="Extracted row count"
                ),
                ColumnInfo(name="records_valid", data_type="INTEGER", description="Valid rows"),
                ColumnInfo(
                    name="records_quarantined", data_type="INTEGER", description="Quarantined rows"
                ),
                ColumnInfo(
                    name="quarantine_rate_pct",
                    data_type="NUMERIC(6,2)",
                    description="Quarantine rate",
                    unit="%",
                ),
                ColumnInfo(name="error_message", data_type="TEXT", description="Error if failed"),
            ],
        ),
        TableSchemaInfo(
            schema_name="staging",
            table_name="stg_quarantine_records",
            full_name="staging.stg_quarantine_records",
            object_type="view",
            description="Quarantined malformed records with normalized failure_type taxonomy.",
            keywords=[
                "quarantine",
                "quarantäne",
                "rejected",
                "failure_type",
                "failure",
                "malformed",
                "invalid",
                "pandera",
            ],
            columns=[
                ColumnInfo(name="quarantine_id", data_type="BIGINT", description="Row ID"),
                ColumnInfo(name="record_hash", data_type="TEXT", description="SHA-256 hash"),
                ColumnInfo(name="run_id", data_type="UUID", description="Ingestion run UUID"),
                ColumnInfo(
                    name="quarantined_at", data_type="TIMESTAMPTZ", description="Quarantine time"
                ),
                ColumnInfo(
                    name="quarantine_date_utc", data_type="DATE", description="UTC quarantine date"
                ),
                ColumnInfo(name="filter_id", data_type="INTEGER", description="SMARD filter ID"),
                ColumnInfo(name="series_name", data_type="TEXT", description="Series name"),
                ColumnInfo(name="region", data_type="TEXT", description="Region code"),
                ColumnInfo(name="resolution", data_type="TEXT", description="Resolution"),
                ColumnInfo(name="raw_timestamp_ms", data_type="BIGINT", description="Raw epoch ms"),
                ColumnInfo(
                    name="raw_value", data_type="DOUBLE PRECISION", description="Rejected value"
                ),
                ColumnInfo(
                    name="failure_reason", data_type="TEXT", description="Pandera failure text"
                ),
                ColumnInfo(
                    name="failure_type",
                    data_type="TEXT",
                    description="null_value/non_finite/out_of_range/invalid_metadata/other",
                ),
                ColumnInfo(name="raw_payload", data_type="JSONB", description="Raw JSON record"),
            ],
        ),
        TableSchemaInfo(
            schema_name="raw",
            table_name="ingestion_runs",
            full_name="raw.ingestion_runs",
            object_type="table",
            description="Raw ingestion run metadata table (prefer staging.stg_ingestion_runs).",
            keywords=["raw", "ingestion_runs"],
            columns=[
                ColumnInfo(name="run_id", data_type="UUID", description="Run UUID PK"),
                ColumnInfo(name="started_at", data_type="TIMESTAMPTZ", description="Start time"),
                ColumnInfo(name="finished_at", data_type="TIMESTAMPTZ", description="End time"),
                ColumnInfo(name="status", data_type="TEXT", description="Run status"),
                ColumnInfo(
                    name="series_requested", data_type="INTEGER", description="Series requested"
                ),
                ColumnInfo(
                    name="records_extracted", data_type="INTEGER", description="Extracted count"
                ),
                ColumnInfo(name="records_valid", data_type="INTEGER", description="Valid count"),
                ColumnInfo(
                    name="records_quarantined", data_type="INTEGER", description="Quarantined count"
                ),
                ColumnInfo(name="error_message", data_type="TEXT", description="Error message"),
            ],
        ),
        TableSchemaInfo(
            schema_name="raw",
            table_name="smard_measurements",
            full_name="raw.smard_measurements",
            object_type="table",
            description="Validated raw SMARD measurements (prefer marts.* for analytics).",
            keywords=["raw", "smard_measurements"],
            columns=[
                ColumnInfo(name="timestamp_utc", data_type="TIMESTAMPTZ", description="UTC time"),
                ColumnInfo(name="filter_id", data_type="INTEGER", description="SMARD filter ID"),
                ColumnInfo(name="series_name", data_type="TEXT", description="Series name"),
                ColumnInfo(name="category", data_type="TEXT", description="Category"),
                ColumnInfo(name="region", data_type="TEXT", description="Region"),
                ColumnInfo(name="resolution", data_type="TEXT", description="Resolution"),
                ColumnInfo(name="unit", data_type="TEXT", description="Unit"),
                ColumnInfo(name="value", data_type="DOUBLE PRECISION", description="Value"),
                ColumnInfo(name="ingested_at", data_type="TIMESTAMPTZ", description="Ingested at"),
                ColumnInfo(name="run_id", data_type="UUID", description="Run UUID FK"),
            ],
        ),
        TableSchemaInfo(
            schema_name="quarantine",
            table_name="smard_rejected_records",
            full_name="quarantine.smard_rejected_records",
            object_type="table",
            description="Raw quarantined rows table (prefer staging.stg_quarantine_records).",
            keywords=["smard_rejected_records", "rejected"],
            columns=[
                ColumnInfo(name="id", data_type="BIGSERIAL", description="Primary key"),
                ColumnInfo(name="record_hash", data_type="TEXT", description="Unique SHA-256 hash"),
                ColumnInfo(name="run_id", data_type="UUID", description="Run UUID FK"),
                ColumnInfo(
                    name="quarantined_at", data_type="TIMESTAMPTZ", description="Quarantine time"
                ),
                ColumnInfo(name="filter_id", data_type="INTEGER", description="Filter ID"),
                ColumnInfo(name="series_name", data_type="TEXT", description="Series name"),
                ColumnInfo(name="region", data_type="TEXT", description="Region"),
                ColumnInfo(name="resolution", data_type="TEXT", description="Resolution"),
                ColumnInfo(name="raw_timestamp_ms", data_type="BIGINT", description="Epoch ms"),
                ColumnInfo(
                    name="raw_value", data_type="DOUBLE PRECISION", description="Rejected value"
                ),
                ColumnInfo(name="failure_reason", data_type="TEXT", description="Failure reason"),
                ColumnInfo(name="raw_payload", data_type="JSONB", description="Raw JSON payload"),
            ],
        ),
    ]


class SchemaCatalog:
    """In-memory allowlist catalog of Project 1's SMARD database objects."""

    def __init__(self) -> None:
        self._tables = _build_tables()
        self._by_full_name: dict[str, TableSchemaInfo] = {
            t.full_name.lower(): t for t in self._tables
        }
        self._by_table_name: dict[str, list[TableSchemaInfo]] = {}
        for table in self._tables:
            self._by_table_name.setdefault(table.table_name.lower(), []).append(table)

    @property
    def tables(self) -> list[TableSchemaInfo]:
        return list(self._tables)

    def is_allowed_qualified(self, schema_name: str, table_name: str) -> bool:
        return f"{schema_name.lower()}.{table_name.lower()}" in self._by_full_name

    def resolve_unqualified(self, table_name: str) -> TableSchemaInfo | None:
        matches = self._by_table_name.get(table_name.lower(), [])
        if len(matches) == 1:
            return matches[0]
        return None

    def get_table(self, full_name: str) -> TableSchemaInfo | None:
        return self._by_full_name.get(full_name.lower())

    def select_relevant_tables(self, question: str, max_tables: int = 4) -> list[str]:
        """Select the most relevant SMARD tables/views for a user question."""
        q_lower = question.lower()
        scored: list[tuple[int, str]] = []
        for table in self._tables:
            score = 0
            if table.schema_name == "marts":
                score += 2
            elif table.schema_name == "staging":
                score += 1
            if table.table_name.lower() in q_lower:
                score += 10
            for kw in table.keywords:
                if kw in q_lower:
                    score += 3
            if score > 0:
                scored.append((score, table.full_name))

        scored.sort(key=lambda item: (-item[0], item[1]))
        selected = [name for _, name in scored[:max_tables]]
        if not selected:
            return [
                "marts.mart_daily_energy_summary",
                "marts.mart_hourly_energy_mix",
                "marts.mart_data_quality_daily",
            ]
        return selected

    def render_prompt_schema(self, table_names: list[str]) -> str:
        """Render concise DDL-like schema instructions for the LLM."""
        sections: list[str] = [
            "PostgreSQL 16 SMARD Energy Database (READ-ONLY).",
            "Domain note: DE-LU day-ahead spot prices legitimately go negative.",
            "Always schema-qualify table names (prefer marts.* and staging.*).",
            "",
        ]
        for name in table_names:
            table = self.get_table(name)
            if table is None:
                continue
            cols = ", ".join(
                f"{c.name} {c.data_type}" + (f" [{c.unit}]" if c.unit else "")
                for c in table.columns
            )
            sections.append(f"-- {table.description}")
            sections.append(f"{table.full_name} ({cols})")
            sections.append("")
        return "\n".join(sections).strip()

    def to_response(self) -> CatalogResponse:
        return CatalogResponse(
            allowed_schemas=sorted(ALLOWED_SCHEMAS),
            forbidden_schemas=sorted(FORBIDDEN_SCHEMAS),
            tables=self.tables,
            sample_questions=list(SAMPLE_QUESTIONS),
        )
