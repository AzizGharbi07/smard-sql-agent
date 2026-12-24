"""Multi-layer PostgreSQL AST guardrail powered by sqlglot."""

from __future__ import annotations

import re

import sqlglot
from sqlglot import exp
from sqlglot.errors import ParseError

from app.schemas.schema_info import SqlGuardrailReport
from app.services.schema_catalog import FORBIDDEN_SCHEMAS, SchemaCatalog

MAX_SQL_LENGTH = 4000

_CODE_FENCE_RE = re.compile(r"^\s*```(?:sql)?\s*(.*?)\s*```\s*$", re.IGNORECASE | re.DOTALL)

_FORBIDDEN_NODE_TYPES: tuple[type[exp.Expression], ...] = tuple(
    node_cls
    for node_cls in (
        getattr(exp, "Insert", None),
        getattr(exp, "Update", None),
        getattr(exp, "Delete", None),
        getattr(exp, "Drop", None),
        getattr(exp, "Create", None),
        getattr(exp, "Alter", None),
        getattr(exp, "TruncateTable", None),
        getattr(exp, "Merge", None),
        getattr(exp, "Command", None),
        getattr(exp, "Copy", None),
        getattr(exp, "Grant", None),
        getattr(exp, "Revoke", None),
        getattr(exp, "Commit", None),
        getattr(exp, "Rollback", None),
        getattr(exp, "Transaction", None),
        getattr(exp, "Set", None),
        getattr(exp, "Explain", None),
        getattr(exp, "Into", None),
        getattr(exp, "Lock", None),
        getattr(exp, "Locking", None),
    )
    if node_cls is not None
)

FORBIDDEN_FUNCTIONS: frozenset[str] = frozenset(
    {
        "pg_sleep",
        "pg_read_file",
        "pg_read_binary_file",
        "pg_ls_dir",
        "pg_stat_file",
        "pg_terminate_backend",
        "pg_cancel_backend",
        "pg_reload_conf",
        "lo_import",
        "lo_export",
        "dblink",
        "dblink_connect",
        "dblink_exec",
        "query_to_xml",
        "set_config",
        "current_setting",
        "pg_advisory_lock",
        "pg_advisory_xact_lock",
        "pg_try_advisory_lock",
        "version",
        "current_user",
        "session_user",
        "inet_server_addr",
        "inet_client_addr",
    }
)

_SECURITY_KEYWORD_RE = re.compile(
    r"\b(drop|delete|update|insert|truncate|alter|create|grant|revoke|copy|pg_sleep|pg_read_file)\b",
    re.IGNORECASE,
)


def _strip_code_fences(sql: str) -> str:
    cleaned = sql.strip()
    match = _CODE_FENCE_RE.match(cleaned)
    if match:
        cleaned = match.group(1).strip()
    return cleaned


class SqlGuardrail:
    """Strict AST-based SQL validator that enforces read-only, allowlisted queries."""

    def __init__(self, catalog: SchemaCatalog, max_rows: int = 200) -> None:
        self._catalog = catalog
        self._max_rows = max_rows

    def validate(self, raw_sql: str, max_rows: int | None = None) -> SqlGuardrailReport:
        limit_cap = min(max_rows, self._max_rows) if max_rows is not None else self._max_rows
        checks_run: list[str] = []

        sql = _strip_code_fences(raw_sql or "")
        checks_run.append("pre_checks")

        if not sql:
            return SqlGuardrailReport(
                passed=False,
                original_sql=raw_sql,
                severity="recoverable_error",
                violation_code="empty_sql",
                reason="Generated SQL query is empty.",
                checks_run=checks_run,
            )

        if "\x00" in sql:
            return SqlGuardrailReport(
                passed=False,
                original_sql=raw_sql,
                severity="security_block",
                violation_code="null_byte",
                reason="SQL contains illegal NUL byte.",
                checks_run=checks_run,
            )

        if len(sql) > MAX_SQL_LENGTH:
            return SqlGuardrailReport(
                passed=False,
                original_sql=raw_sql,
                severity="security_block",
                violation_code="sql_too_long",
                reason=f"SQL exceeds maximum allowed length of {MAX_SQL_LENGTH} characters.",
                checks_run=checks_run,
            )

        checks_run.append("ast_parse")
        try:
            statements = [stmt for stmt in sqlglot.parse(sql, read="postgres") if stmt is not None]
        except ParseError as exc:
            if _SECURITY_KEYWORD_RE.search(sql):
                return SqlGuardrailReport(
                    passed=False,
                    original_sql=raw_sql,
                    severity="security_block",
                    violation_code="unsafe_unparseable_sql",
                    reason="Unparseable SQL containing forbidden mutation/system keyword.",
                    checks_run=checks_run,
                )
            return SqlGuardrailReport(
                passed=False,
                original_sql=raw_sql,
                severity="recoverable_error",
                violation_code="syntax_error",
                reason=f"SQL syntax error: {exc}",
                checks_run=checks_run,
            )

        checks_run.append("single_statement")
        if len(statements) != 1:
            return SqlGuardrailReport(
                passed=False,
                original_sql=raw_sql,
                severity="security_block",
                violation_code="multiple_statements",
                reason=(f"Only a single SELECT statement is allowed (received {len(statements)})."),
                checks_run=checks_run,
            )

        tree = statements[0]
        checks_run.append("root_select_only")
        if not isinstance(tree, (exp.Select, exp.Union)):
            return SqlGuardrailReport(
                passed=False,
                original_sql=raw_sql,
                severity="security_block",
                violation_code="non_select_statement",
                reason=(
                    f"Only read-only SELECT queries are permitted (got {type(tree).__name__})."
                ),
                checks_run=checks_run,
            )

        checks_run.append("forbidden_ast_nodes")
        for node in tree.walk():
            if isinstance(node, _FORBIDDEN_NODE_TYPES):
                return SqlGuardrailReport(
                    passed=False,
                    original_sql=raw_sql,
                    severity="security_block",
                    violation_code="forbidden_sql_operation",
                    reason=f"Forbidden SQL operation detected: {type(node).__name__}.",
                    checks_run=checks_run,
                )

        checks_run.append("forbidden_functions")
        for node in tree.walk():
            func_name = self._extract_function_name(node)
            if func_name and func_name in FORBIDDEN_FUNCTIONS:
                return SqlGuardrailReport(
                    passed=False,
                    original_sql=raw_sql,
                    severity="security_block",
                    violation_code="forbidden_function",
                    reason=f"Forbidden PostgreSQL function call blocked: {func_name}().",
                    checks_run=checks_run,
                )

        # Also catch bare SQL-keyword zero-arg calls like CURRENT_USER / SESSION_USER
        for node in tree.walk():
            if isinstance(node, exp.CurrentUser):
                return SqlGuardrailReport(
                    passed=False,
                    original_sql=raw_sql,
                    severity="security_block",
                    violation_code="forbidden_function",
                    reason="Forbidden PostgreSQL identity function blocked: current_user.",
                    checks_run=checks_run,
                )

        checks_run.append("schema_table_allowlist")
        cte_names = {
            cte.alias_or_name.lower() for cte in tree.find_all(exp.CTE) if cte.alias_or_name
        }
        referenced_tables: list[str] = []

        for table in tree.find_all(exp.Table):
            tbl_name = (table.name or "").strip()
            schema_name = (table.db or "").strip()
            catalog_name = (table.catalog or "").strip()

            if catalog_name:
                return SqlGuardrailReport(
                    passed=False,
                    original_sql=raw_sql,
                    severity="security_block",
                    violation_code="cross_database_access",
                    reason=f"Cross-database reference blocked: {catalog_name}.",
                    checks_run=checks_run,
                )

            if not tbl_name:
                continue

            if not schema_name and tbl_name.lower() in cte_names:
                continue

            if schema_name:
                if schema_name.lower() in FORBIDDEN_SCHEMAS:
                    return SqlGuardrailReport(
                        passed=False,
                        original_sql=raw_sql,
                        severity="security_block",
                        violation_code="forbidden_schema",
                        reason=f"Access to schema '{schema_name}' is strictly forbidden.",
                        checks_run=checks_run,
                    )
                if not self._catalog.is_allowed_qualified(schema_name, tbl_name):
                    return SqlGuardrailReport(
                        passed=False,
                        original_sql=raw_sql,
                        severity="recoverable_error",
                        violation_code="disallowed_table",
                        reason=(f"Table '{schema_name}.{tbl_name}' is not in the SMARD allowlist."),
                        checks_run=checks_run,
                    )
                full_name = f"{schema_name.lower()}.{tbl_name.lower()}"
                if full_name not in referenced_tables:
                    referenced_tables.append(full_name)
            else:
                resolved = self._catalog.resolve_unqualified(tbl_name)
                if resolved is None:
                    return SqlGuardrailReport(
                        passed=False,
                        original_sql=raw_sql,
                        severity="recoverable_error",
                        violation_code="disallowed_table",
                        reason=f"Unqualified or unknown table '{tbl_name}' is not allowed.",
                        checks_run=checks_run,
                    )
                table.set("db", exp.to_identifier(resolved.schema_name))
                if resolved.full_name not in referenced_tables:
                    referenced_tables.append(resolved.full_name)

        checks_run.append("limit_enforcement")
        limit_enforced, applied_limit = self._enforce_limit(tree, limit_cap)
        validated_sql = tree.sql(dialect="postgres")

        return SqlGuardrailReport(
            passed=True,
            original_sql=raw_sql,
            validated_sql=validated_sql,
            severity="ok",
            referenced_tables=referenced_tables,
            limit_enforced=limit_enforced,
            applied_limit=applied_limit,
            checks_run=checks_run,
        )

    @staticmethod
    def _extract_function_name(node: exp.Expression) -> str | None:
        if isinstance(node, exp.Anonymous):
            return (node.name or "").lower()
        if isinstance(node, exp.Func):
            sql_name = node.sql_name()
            if sql_name:
                return sql_name.lower()
            return type(node).__name__.lower()
        return None

    @staticmethod
    def _enforce_limit(tree: exp.Expression, max_rows: int) -> tuple[bool, int]:
        existing = tree.args.get("limit")
        if existing is None:
            tree.set("limit", exp.Limit(expression=exp.Literal.number(max_rows)))
            return True, max_rows

        limit_expr = existing.expression if isinstance(existing, exp.Limit) else existing
        if isinstance(limit_expr, exp.Literal) and limit_expr.is_int:
            requested = int(limit_expr.this)
            if requested <= 0 or requested > max_rows:
                tree.set("limit", exp.Limit(expression=exp.Literal.number(max_rows)))
                return True, max_rows
            return False, requested

        # Non-literal limit expression (e.g., subquery) -> clamp deterministically
        tree.set("limit", exp.Limit(expression=exp.Literal.number(max_rows)))
        return True, max_rows
