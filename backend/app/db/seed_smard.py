"""Deterministic 14-day German SMARD sample dataset generator and idempotent DB seeder.

Matches Project 1 (`smard-elt-monitor`) schemas, column names, series catalog,
and dbt mart SQL 1:1 so Project 3 works standalone or against Project 1's Postgres DB.
"""

from __future__ import annotations

import hashlib
import json
import math
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import create_engine, text

SMARD_SERIES: list[dict[str, Any]] = [
    {
        "filter_id": 4066,
        "series_name": "biomass",
        "category": "generation",
        "region": "DE",
        "resolution": "hour",
        "unit": "MWh",
    },
    {
        "filter_id": 1226,
        "series_name": "hydropower",
        "category": "generation",
        "region": "DE",
        "resolution": "hour",
        "unit": "MWh",
    },
    {
        "filter_id": 1225,
        "series_name": "wind_offshore",
        "category": "generation",
        "region": "DE",
        "resolution": "hour",
        "unit": "MWh",
    },
    {
        "filter_id": 4067,
        "series_name": "wind_onshore",
        "category": "generation",
        "region": "DE",
        "resolution": "hour",
        "unit": "MWh",
    },
    {
        "filter_id": 4068,
        "series_name": "photovoltaics",
        "category": "generation",
        "region": "DE",
        "resolution": "hour",
        "unit": "MWh",
    },
    {
        "filter_id": 1223,
        "series_name": "brown_coal",
        "category": "generation",
        "region": "DE",
        "resolution": "hour",
        "unit": "MWh",
    },
    {
        "filter_id": 4069,
        "series_name": "hard_coal",
        "category": "generation",
        "region": "DE",
        "resolution": "hour",
        "unit": "MWh",
    },
    {
        "filter_id": 4071,
        "series_name": "natural_gas",
        "category": "generation",
        "region": "DE",
        "resolution": "hour",
        "unit": "MWh",
    },
    {
        "filter_id": 410,
        "series_name": "total_grid_load",
        "category": "consumption",
        "region": "DE",
        "resolution": "hour",
        "unit": "MWh",
    },
    {
        "filter_id": 4169,
        "series_name": "day_ahead_price",
        "category": "price",
        "region": "DE-LU",
        "resolution": "hour",
        "unit": "EUR/MWh",
    },
]

RENEWABLE_SERIES = {"biomass", "hydropower", "wind_offshore", "wind_onshore", "photovoltaics"}
CONVENTIONAL_SERIES = {"brown_coal", "hard_coal", "natural_gas"}

_UUID_NAMESPACE = uuid.UUID("6f7a44a8-5e2a-4c3f-9d1a-53f4b5e2e811")
_BASE_START_UTC = datetime(2026, 5, 1, 0, 0, tzinfo=UTC)


@dataclass(frozen=True)
class SmardSeedDataset:
    ingestion_runs: list[dict[str, Any]]
    measurements: list[dict[str, Any]]
    quarantine_records: list[dict[str, Any]]


def _det_run_id(day_idx: int) -> uuid.UUID:
    return uuid.uuid5(_UUID_NAMESPACE, f"smard-seed-run-{day_idx:02d}")


def _record_hash(payload: dict[str, Any]) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def build_in_memory_sample_dataset(days: int = 14) -> SmardSeedDataset:
    """Build a deterministic, realistic German electricity time-series dataset.

    Includes solar midday peaks, high-wind storm days with authentic negative
    DE-LU day-ahead prices, 1 failed pipeline run, and 12 quarantined records.
    """
    ingestion_runs: list[dict[str, Any]] = []
    measurements: list[dict[str, Any]] = []
    quarantine_records: list[dict[str, Any]] = []

    quarantine_specs = [
        (0, 4068, "photovoltaics", "DE", None, "not_nullable: value must not be null"),
        (1, 410, "total_grid_load", "DE", None, "not_nullable: value must not be null"),
        (2, 4067, "wind_onshore", "DE", 250000.0, "in_range(0.0, 200000.0): value out of bounds"),
        (3, 4169, "day_ahead_price", "DE-LU", -750.0, "in_range(-500.0, 4000.0): price too low"),
        (4, 1223, "brown_coal", "DE", None, "is_finite: received NaN"),
        (5, 4069, "hard_coal", "DE", -120.0, "in_range(0.0, 200000.0): negative generation"),
        (6, 4071, "natural_gas", "DE", None, "not_nullable: value must not be null"),
        (7, 4066, "biomass", "DE", 199.0, "isin: unknown region code 'XX'"),
        (8, 1225, "wind_offshore", "DE", None, "is_finite: received Infinity"),
        (9, 4169, "day_ahead_price", "DE-LU", 5200.0, "in_range(-500.0, 4000.0): price too high"),
        (10, 1226, "hydropower", "DE", None, "not_nullable: value must not be null"),
        (11, 4068, "photovoltaics", "DE", -45.0, "in_range(0.0, 200000.0): negative solar"),
    ]
    quarantine_by_day: dict[int, list[tuple[Any, ...]]] = {}
    for spec in quarantine_specs:
        quarantine_by_day.setdefault(spec[0] % days, []).append(spec)

    for day_idx in range(days):
        day_start = _BASE_START_UTC + timedelta(days=day_idx)
        run_id = _det_run_id(day_idx)
        is_failed_day = day_idx == 6
        day_q_specs = quarantine_by_day.get(day_idx, [])
        extracted = 240 + len(day_q_specs)
        valid_count = 240
        duration_sec = 18.4 + (day_idx % 5) * 3.1

        ingestion_runs.append(
            {
                "run_id": str(run_id),
                "started_at": day_start + timedelta(minutes=5),
                "finished_at": day_start + timedelta(minutes=5, seconds=duration_sec),
                "status": "failed" if is_failed_day else "success",
                "series_requested": len(SMARD_SERIES),
                "records_extracted": extracted,
                "records_valid": valid_count,
                "records_quarantined": len(day_q_specs),
                "error_message": (
                    "SMARD upstream 503 during optional retry chunk; partial commit kept."
                    if is_failed_day
                    else None
                ),
            }
        )

        # Deterministic wind storm on days 3, 4, 10, 11 -> surplus renewables & negative prices
        wind_multiplier = 1.65 if day_idx in {3, 4, 10, 11} else 0.95 + 0.15 * math.sin(day_idx)
        solar_multiplier = 1.25 if day_idx in {2, 3, 9, 10} else 0.85 + 0.15 * math.cos(day_idx)

        for hour in range(24):
            ts = day_start + timedelta(hours=hour)
            weekday_factor = 0.82 if ts.weekday() >= 5 else 1.0
            solar_curve = max(0.0, math.sin((hour - 6) * math.pi / 12.0))
            diurnal_load = 0.8 + 0.28 * math.sin((hour - 7) * math.pi / 12.0)

            biomass = round(4200.0 + 180.0 * math.sin(hour / 4.0 + day_idx), 2)
            hydropower = round(1950.0 + 250.0 * math.cos(hour / 6.0 + day_idx * 0.4), 2)
            wind_offshore = round(
                max(
                    600.0,
                    (4300.0 + 950.0 * math.sin(day_idx * 0.8 + hour / 8.0)) * wind_multiplier,
                ),
                2,
            )
            wind_onshore = round(
                max(
                    1800.0,
                    (13800.0 + 3600.0 * math.sin(day_idx * 0.7 + hour / 7.0)) * wind_multiplier,
                ),
                2,
            )
            photovoltaics = round(19500.0 * solar_curve * solar_multiplier, 2)

            total_re = biomass + hydropower + wind_offshore + wind_onshore + photovoltaics
            total_load = round(
                (56500.0 * diurnal_load + 1400.0 * math.cos(day_idx)) * weekday_factor, 2
            )

            residual_load = max(8500.0, total_load - total_re)
            brown_coal = round(max(2200.0, residual_load * 0.42), 2)
            hard_coal = round(max(1200.0, residual_load * 0.25), 2)
            natural_gas = round(max(1800.0, residual_load * 0.33), 2)

            # Merit-order pricing: heavy renewable surplus produces authentic negative prices
            re_share = total_re / (total_re + brown_coal + hard_coal + natural_gas)
            price = round(
                98.0 - (re_share - 0.35) * 185.0 + 12.0 * math.sin((hour - 17) * math.pi / 12.0),
                2,
            )
            if day_idx in {3, 10} and 11 <= hour <= 15:
                price = round(-14.5 - (hour - 11) * 6.8 - (2.2 if day_idx == 10 else 0.0), 2)
            elif day_idx in {4, 11} and 12 <= hour <= 14:
                price = round(-6.4 - (hour - 12) * 3.5, 2)

            values_by_series = {
                "biomass": biomass,
                "hydropower": hydropower,
                "wind_offshore": wind_offshore,
                "wind_onshore": wind_onshore,
                "photovoltaics": photovoltaics,
                "brown_coal": brown_coal,
                "hard_coal": hard_coal,
                "natural_gas": natural_gas,
                "total_grid_load": total_load,
                "day_ahead_price": price,
            }

            for meta in SMARD_SERIES:
                measurements.append(
                    {
                        "timestamp_utc": ts,
                        "filter_id": meta["filter_id"],
                        "series_name": meta["series_name"],
                        "category": meta["category"],
                        "region": meta["region"],
                        "resolution": meta["resolution"],
                        "unit": meta["unit"],
                        "value": values_by_series[meta["series_name"]],
                        "run_id": str(run_id),
                    }
                )

        for q_idx, filter_id, series_name, region, raw_value, reason in day_q_specs:
            raw_ts_ms = int((day_start + timedelta(hours=q_idx % 24)).timestamp() * 1000)
            payload = {
                "filter_id": filter_id,
                "series_name": series_name,
                "region": region if "region code" not in reason else "XX",
                "resolution": "hour",
                "timestamp_ms": raw_ts_ms,
                "value": raw_value,
            }
            quarantine_records.append(
                {
                    "record_hash": _record_hash(payload),
                    "run_id": str(run_id),
                    "quarantined_at": day_start + timedelta(minutes=6, seconds=q_idx),
                    "filter_id": filter_id,
                    "series_name": series_name,
                    "region": payload["region"],
                    "resolution": "hour",
                    "raw_timestamp_ms": raw_ts_ms,
                    "raw_value": raw_value,
                    "failure_reason": reason,
                    "raw_payload": json.dumps(payload),
                }
            )

    return SmardSeedDataset(
        ingestion_runs=ingestion_runs,
        measurements=measurements,
        quarantine_records=quarantine_records,
    )


_REFRESH_MART_HOURLY_SQL = """
TRUNCATE TABLE marts.mart_hourly_energy_mix;
INSERT INTO marts.mart_hourly_energy_mix
WITH hourly_base AS (
    SELECT
        timestamp_utc, timestamp_berlin, date_utc, hour_utc, series_name, value
    FROM staging.stg_smard_measurements
    WHERE resolution = 'hour'
),
pivoted AS (
    SELECT
        timestamp_utc,
        MIN(timestamp_berlin) AS timestamp_berlin,
        MIN(date_utc) AS date_utc,
        MIN(hour_utc) AS hour_utc,
        COALESCE(SUM(CASE WHEN series_name = 'biomass' THEN value END), 0.0) AS biomass_mwh,
        COALESCE(SUM(CASE WHEN series_name = 'hydropower' THEN value END), 0.0) AS hydropower_mwh,
        COALESCE(SUM(CASE WHEN series_name = 'wind_offshore' THEN value END), 0.0)
            AS wind_offshore_mwh,
        COALESCE(SUM(CASE WHEN series_name = 'wind_onshore' THEN value END), 0.0)
            AS wind_onshore_mwh,
        COALESCE(SUM(CASE WHEN series_name = 'photovoltaics' THEN value END), 0.0)
            AS photovoltaics_mwh,
        COALESCE(SUM(CASE WHEN series_name = 'brown_coal' THEN value END), 0.0) AS brown_coal_mwh,
        COALESCE(SUM(CASE WHEN series_name = 'hard_coal' THEN value END), 0.0) AS hard_coal_mwh,
        COALESCE(SUM(CASE WHEN series_name = 'natural_gas' THEN value END), 0.0)
            AS natural_gas_mwh,
        MAX(CASE WHEN series_name = 'total_grid_load' THEN value END) AS total_grid_load_mwh,
        MAX(CASE WHEN series_name = 'day_ahead_price' THEN value END) AS day_ahead_price_eur_mwh
    FROM hourly_base
    GROUP BY timestamp_utc
),
enriched AS (
    SELECT
        *,
        (
            biomass_mwh + hydropower_mwh + wind_offshore_mwh
            + wind_onshore_mwh + photovoltaics_mwh
        ) AS total_renewable_mwh,
        (brown_coal_mwh + hard_coal_mwh + natural_gas_mwh) AS total_conventional_mwh,
        (
            biomass_mwh + hydropower_mwh + wind_offshore_mwh + wind_onshore_mwh
            + photovoltaics_mwh + brown_coal_mwh + hard_coal_mwh + natural_gas_mwh
        ) AS total_generation_mwh
    FROM pivoted
),
metrics AS (
    SELECT
        timestamp_utc, timestamp_berlin, date_utc, hour_utc,
        biomass_mwh, hydropower_mwh, wind_offshore_mwh, wind_onshore_mwh, photovoltaics_mwh,
        brown_coal_mwh, hard_coal_mwh, natural_gas_mwh,
        total_renewable_mwh, total_conventional_mwh, total_generation_mwh,
        total_grid_load_mwh, day_ahead_price_eur_mwh,
        COALESCE(
            ROUND((total_renewable_mwh / NULLIF(total_generation_mwh, 0))::numeric * 100, 2),
            0::numeric
        ) AS renewable_share_pct,
        (total_generation_mwh - total_grid_load_mwh) AS net_generation_balance_mwh,
        COALESCE(day_ahead_price_eur_mwh < 0, FALSE) AS is_negative_price
    FROM enriched
)
SELECT
    *,
    ROUND(
        AVG(day_ahead_price_eur_mwh) OVER (
            ORDER BY timestamp_utc ROWS BETWEEN 23 PRECEDING AND CURRENT ROW
        )::numeric, 2
    ) AS rolling_24h_avg_price_eur_mwh,
    ROUND(
        AVG(renewable_share_pct) OVER (
            ORDER BY timestamp_utc ROWS BETWEEN 23 PRECEDING AND CURRENT ROW
        )::numeric, 2
    ) AS rolling_24h_renewable_share_pct,
    ROUND(
        (
            day_ahead_price_eur_mwh
            - LAG(day_ahead_price_eur_mwh) OVER (ORDER BY timestamp_utc)
        )::numeric, 2
    ) AS price_change_1h_eur_mwh
FROM metrics;
"""

_REFRESH_MART_DAILY_SQL = """
TRUNCATE TABLE marts.mart_daily_energy_summary;
INSERT INTO marts.mart_daily_energy_summary
WITH daily_agg AS (
    SELECT
        date_utc,
        COUNT(*)::integer AS hours_observed,
        ROUND(SUM(total_generation_mwh)::numeric, 2) AS total_generation_mwh,
        ROUND(SUM(total_renewable_mwh)::numeric, 2) AS total_renewable_mwh,
        ROUND(SUM(total_conventional_mwh)::numeric, 2) AS total_conventional_mwh,
        ROUND(SUM(wind_offshore_mwh + wind_onshore_mwh)::numeric, 2) AS wind_total_mwh,
        ROUND(SUM(photovoltaics_mwh)::numeric, 2) AS solar_total_mwh,
        ROUND(SUM(total_grid_load_mwh)::numeric, 2) AS total_grid_load_mwh,
        COALESCE(
            ROUND(
                (SUM(total_renewable_mwh) / NULLIF(SUM(total_generation_mwh), 0))::numeric * 100,
                2
            ),
            0::numeric
        ) AS renewable_share_pct,
        ROUND(AVG(day_ahead_price_eur_mwh)::numeric, 2) AS avg_price_eur_mwh,
        ROUND(MIN(day_ahead_price_eur_mwh)::numeric, 2) AS min_price_eur_mwh,
        ROUND(MAX(day_ahead_price_eur_mwh)::numeric, 2) AS max_price_eur_mwh,
        SUM(CASE WHEN is_negative_price THEN 1 ELSE 0 END)::integer AS negative_price_hours
    FROM marts.mart_hourly_energy_mix
    GROUP BY date_utc
)
SELECT
    *,
    ROUND(
        AVG(renewable_share_pct) OVER (
            ORDER BY date_utc ROWS BETWEEN 6 PRECEDING AND CURRENT ROW
        )::numeric, 2
    ) AS rolling_7d_renewable_share_pct,
    ROUND(
        (avg_price_eur_mwh - LAG(avg_price_eur_mwh, 7) OVER (ORDER BY date_utc))::numeric, 2
    ) AS wow_price_delta_eur_mwh
FROM daily_agg;
"""

_REFRESH_MART_QUALITY_SQL = """
TRUNCATE TABLE marts.mart_data_quality_daily;
INSERT INTO marts.mart_data_quality_daily
WITH daily_runs AS (
    SELECT
        run_date_utc,
        COUNT(*)::integer AS total_runs,
        SUM(CASE WHEN status = 'success' THEN 1 ELSE 0 END)::integer AS successful_runs,
        SUM(CASE WHEN status = 'failed' THEN 1 ELSE 0 END)::integer AS failed_runs,
        COALESCE(SUM(records_extracted), 0)::bigint AS records_extracted,
        COALESCE(SUM(records_valid), 0)::bigint AS records_valid,
        COALESCE(SUM(records_quarantined), 0)::bigint AS records_quarantined,
        ROUND(AVG(duration_seconds)::numeric, 2) AS avg_run_duration_seconds
    FROM staging.stg_ingestion_runs
    GROUP BY run_date_utc
),
daily_quarantine AS (
    SELECT
        quarantine_date_utc,
        SUM(CASE WHEN failure_type = 'null_value' THEN 1 ELSE 0 END)::integer
            AS null_value_errors,
        SUM(CASE WHEN failure_type = 'out_of_range' THEN 1 ELSE 0 END)::integer
            AS out_of_range_errors,
        SUM(
            CASE WHEN failure_type NOT IN ('null_value', 'out_of_range') THEN 1 ELSE 0 END
        )::integer AS other_errors
    FROM staging.stg_quarantine_records
    GROUP BY quarantine_date_utc
)
SELECT
    r.run_date_utc,
    r.total_runs,
    r.successful_runs,
    r.failed_runs,
    r.records_extracted,
    r.records_valid,
    r.records_quarantined,
    CASE
        WHEN r.records_extracted > 0
            THEN ROUND((r.records_quarantined::numeric / r.records_extracted) * 100, 2)
        ELSE 0::numeric
    END AS quarantine_rate_pct,
    r.avg_run_duration_seconds,
    COALESCE(q.null_value_errors, 0) AS null_value_errors,
    COALESCE(q.out_of_range_errors, 0) AS out_of_range_errors,
    COALESCE(q.other_errors, 0) AS other_errors
FROM daily_runs AS r
LEFT JOIN daily_quarantine AS q
    ON r.run_date_utc = q.quarantine_date_utc;
"""


def seed_postgres(admin_database_url: str, days: int = 14) -> dict[str, int]:
    """Idempotently seed raw + quarantine tables and rebuild marts inside one transaction."""
    dataset = build_in_memory_sample_dataset(days=days)
    engine = create_engine(admin_database_url, pool_pre_ping=True)

    try:
        with engine.begin() as conn:
            conn.execute(
                text(
                    """
                    INSERT INTO raw.ingestion_runs (
                        run_id, started_at, finished_at, status, series_requested,
                        records_extracted, records_valid, records_quarantined, error_message
                    ) VALUES (
                        CAST(:run_id AS uuid), :started_at, :finished_at, :status,
                        :series_requested, :records_extracted, :records_valid,
                        :records_quarantined, :error_message
                    )
                    ON CONFLICT (run_id) DO UPDATE SET
                        finished_at = EXCLUDED.finished_at,
                        status = EXCLUDED.status,
                        records_extracted = EXCLUDED.records_extracted,
                        records_valid = EXCLUDED.records_valid,
                        records_quarantined = EXCLUDED.records_quarantined,
                        error_message = EXCLUDED.error_message
                    """
                ),
                dataset.ingestion_runs,
            )

            conn.execute(
                text(
                    """
                    INSERT INTO raw.smard_measurements (
                        timestamp_utc, filter_id, series_name, category, region,
                        resolution, unit, value, run_id
                    ) VALUES (
                        :timestamp_utc, :filter_id, :series_name, :category, :region,
                        :resolution, :unit, :value, CAST(:run_id AS uuid)
                    )
                    ON CONFLICT (timestamp_utc, filter_id, region, resolution) DO UPDATE SET
                        value = EXCLUDED.value,
                        run_id = EXCLUDED.run_id
                    """
                ),
                dataset.measurements,
            )

            conn.execute(
                text(
                    """
                    INSERT INTO quarantine.smard_rejected_records (
                        record_hash, run_id, quarantined_at, filter_id, series_name,
                        region, resolution, raw_timestamp_ms, raw_value, failure_reason, raw_payload
                    ) VALUES (
                        :record_hash, CAST(:run_id AS uuid), :quarantined_at, :filter_id,
                        :series_name, :region, :resolution, :raw_timestamp_ms, :raw_value,
                        :failure_reason, CAST(:raw_payload AS jsonb)
                    )
                    ON CONFLICT (record_hash) DO NOTHING
                    """
                ),
                dataset.quarantine_records,
            )

            for stmt in (
                _REFRESH_MART_HOURLY_SQL,
                _REFRESH_MART_DAILY_SQL,
                _REFRESH_MART_QUALITY_SQL,
            ):
                for part in stmt.split(";"):
                    cleaned = part.strip()
                    if cleaned:
                        conn.execute(text(cleaned))

            counts = {
                "ingestion_runs": conn.execute(
                    text("SELECT COUNT(*) FROM raw.ingestion_runs")
                ).scalar_one(),
                "measurements": conn.execute(
                    text("SELECT COUNT(*) FROM raw.smard_measurements")
                ).scalar_one(),
                "quarantine_records": conn.execute(
                    text("SELECT COUNT(*) FROM quarantine.smard_rejected_records")
                ).scalar_one(),
                "mart_hourly_rows": conn.execute(
                    text("SELECT COUNT(*) FROM marts.mart_hourly_energy_mix")
                ).scalar_one(),
                "mart_daily_rows": conn.execute(
                    text("SELECT COUNT(*) FROM marts.mart_daily_energy_summary")
                ).scalar_one(),
                "mart_quality_rows": conn.execute(
                    text("SELECT COUNT(*) FROM marts.mart_data_quality_daily")
                ).scalar_one(),
            }
        return counts
    finally:
        engine.dispose()
