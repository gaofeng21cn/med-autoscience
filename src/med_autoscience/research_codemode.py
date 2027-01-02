"""Bounded, PHI-safe batch data exploration helpers for MAS Research Codemode.

Pure Python standard library implementation. Always returns bounded JSON summaries
and enforces fail-closed PHI screening before any payload may reach Display scripts
or an LLM context window. Never grants scientific or publication authority.
"""

from __future__ import annotations

import csv
import json
import math
from pathlib import Path
import re
from typing import Any, Mapping, Sequence


DEFAULT_MAX_BYTES = 65_536
DEFAULT_MAX_ROWS_PREVIEW = 20
DEFAULT_MAX_CATEGORIES = 30
DEFAULT_MIN_CELL_COUNT = 5
PHI_SCANNER_VERSION = "mas-phi-gate.v1"

_FORBIDDEN_FIELD_TOKENS = frozenset({
    "patient_id",
    "mrn",
    "medical_record_number",
    "id_card",
    "national_id",
    "ssn",
    "social_security",
    "name",
    "patient_name",
    "full_name",
    "phone",
    "mobile",
    "telephone",
    "email",
    "address",
    "home_address",
    "dob",
    "birth_date",
    "date_of_birth",
    "accession_no",
    "encounter_id",
    "visit_id",
    "姓名",
    "身份证",
    "病历号",
    "住院号",
    "手机号",
    "电话",
    "住址",
    "出生日期",
})

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_CN_ID_RE = re.compile(r"\b[1-9]\d{5}(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{3}[\dXx]\b")
_PHONE_RE = re.compile(r"(?<!\d)(?:\+?86[- ]?)?1[3-9]\d{9}(?!\d)|(?<!\d)\d{3}-\d{3}-\d{4}(?!\d)")
_SSN_RE = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")


class PhiRedactionError(ValueError):
    """Raised when PHI or row-level identifiers fail closed in de-identification checks."""

    def __init__(self, reasons: Sequence[str]) -> None:
        self.reasons = tuple(reasons)
        # Never echo raw PHI values into exception messages.
        super().__init__(f"PHI redaction gate blocked payload ({len(self.reasons)} issue(s)): {', '.join(self.reasons)}")


def _normalized_field_key(name: str) -> str:
    return re.sub(r"[\s\-]+", "_", name.strip().lower())


def _scan_value_for_phi(value: Any, path: str, reasons: list[str], *, allow_long_text: bool = False) -> None:
    if isinstance(value, Mapping):
        for k, v in value.items():
            key_str = str(k)
            norm = _normalized_field_key(key_str)
            if norm in _FORBIDDEN_FIELD_TOKENS:
                reasons.append(f"forbidden_field:{path}.{key_str}" if path else f"forbidden_field:{key_str}")
            _scan_value_for_phi(v, f"{path}.{key_str}" if path else key_str, reasons, allow_long_text=allow_long_text)
    elif isinstance(value, (list, tuple)):
        for idx, item in enumerate(value):
            _scan_value_for_phi(item, f"{path}[{idx}]", reasons, allow_long_text=allow_long_text)
    elif isinstance(value, str):
        if _EMAIL_RE.search(value):
            reasons.append(f"email_pattern:{path}")
        if _CN_ID_RE.search(value):
            reasons.append(f"national_id_pattern:{path}")
        if _SSN_RE.search(value):
            reasons.append(f"ssn_pattern:{path}")
        if _PHONE_RE.search(value):
            reasons.append(f"phone_pattern:{path}")
        if not allow_long_text and len(value) > 400:
            reasons.append(f"long_free_text:{path}")


def assert_panel_data_deidentified(
    panel_data: Mapping[str, Any],
    *,
    min_cell_count: int = DEFAULT_MIN_CELL_COUNT,
) -> dict[str, Any]:
    """Fail-closed validation that `panel_data.v1` contains no PHI or row-level exposure."""
    reasons: list[str] = []
    phi_block = panel_data.get("phi_redaction")
    if not isinstance(phi_block, Mapping):
        reasons.append("missing_phi_redaction_block")
        phi_status = "blocked"
    else:
        phi_status = str(phi_block.get("status") or "blocked")
        if phi_status not in {"verified_deidentified", "synthetic"}:
            reasons.append(f"invalid_phi_status:{phi_status}")
        if phi_block.get("row_level_exposed") is not False:
            reasons.append("row_level_exposed_must_be_false")

    # Scan data payloads only (metadata strings like template_id/script_ref remain checked for patterns).
    for section in ("series", "tables", "summary_stats", "annotations", "units"):
        if section in panel_data:
            _scan_value_for_phi(panel_data[section], section, reasons, allow_long_text=(section == "annotations"))

    # Enforce minimum cell count suppression for non-synthetic data.
    if phi_status != "synthetic":
        tables = panel_data.get("tables")
        if isinstance(tables, Mapping):
            def check_counts(obj: Any, path: str) -> None:
                if isinstance(obj, Mapping):
                    for k, v in obj.items():
                        ks = str(k).lower()
                        if ks in {"count", "n", "cell_count"} and isinstance(v, (int, float)) and not isinstance(v, bool):
                            if 0 < v < min_cell_count:
                                reasons.append(f"small_cell_count:{path}.{k}")
                        else:
                            check_counts(v, f"{path}.{k}" if path else str(k))
                elif isinstance(obj, list):
                    for idx, item in enumerate(obj):
                        check_counts(item, f"{path}[{idx}]")
            check_counts(tables, "tables")

    unique_reasons = list(dict.fromkeys(reasons))
    if unique_reasons:
        raise PhiRedactionError(unique_reasons)

    return {
        "status": phi_status,
        "scanner_version": PHI_SCANNER_VERSION,
        "checked_fields": sorted(str(k) for k in (panel_data.get("units") or {}).keys())
        if isinstance(panel_data.get("units"), Mapping)
        else [],
        "row_level_exposed": False,
        "min_cell_count": min_cell_count,
        "blocked_reasons": [],
    }


def load_csv_rows_readonly(raw_dir: Path, filename: str) -> list[dict[str, str]]:
    """Read CSV rows strictly contained inside `raw_dir` (rejects path traversal)."""
    root = raw_dir.resolve()
    target = (root / filename).resolve()
    try:
        target.relative_to(root)
    except ValueError as exc:
        raise PermissionError(f"Path escapes read-only raw directory: {filename}") from exc
    if not target.is_file():
        raise FileNotFoundError(f"Raw dataset not found: {filename}")
    with target.open("r", encoding="utf-8", newline="") as handle:
        return [dict(row) for row in csv.DictReader(handle)]


def _try_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    s = str(value).strip()
    if not s or s.lower() in {"na", "nan", "null", "none", "."}:
        return None
    try:
        num = float(s)
        return num if math.isfinite(num) else None
    except ValueError:
        return None


def _is_missing(value: Any) -> bool:
    if value is None:
        return True
    s = str(value).strip().lower()
    return s in {"", "na", "nan", "null", "none", "."}


def bound_json_summary(
    summary: Mapping[str, Any],
    *,
    max_bytes: int = DEFAULT_MAX_BYTES,
    max_rows_preview: int = DEFAULT_MAX_ROWS_PREVIEW,
    max_categories_per_col: int = DEFAULT_MAX_CATEGORIES,
    phi_status: str = "synthetic",
    blocked_reasons: Sequence[str] = (),
) -> dict[str, Any]:
    """Deterministically bound a Codemode JSON summary envelope to `<= max_bytes`."""
    effective_max = min(int(max_bytes), DEFAULT_MAX_BYTES)
    dropped: list[str] = []
    truncated = False
    payload = dict(summary)

    def encode_len(obj: Mapping[str, Any]) -> int:
        return len(json.dumps(obj, ensure_ascii=False, sort_keys=True).encode("utf-8"))

    # Cap known preview/category arrays first.
    if isinstance(payload.get("preview_rows"), list) and len(payload["preview_rows"]) > max_rows_preview:
        payload["preview_rows"] = payload["preview_rows"][:max_rows_preview]
        truncated = True
    if isinstance(payload.get("columns"), Mapping):
        bounded_cols: dict[str, Any] = {}
        for cname, cinfo in payload["columns"].items():
            if isinstance(cinfo, Mapping) and isinstance(cinfo.get("categories"), Mapping):
                cats = cinfo["categories"]
                if len(cats) > max_categories_per_col:
                    items = sorted(cats.items(), key=lambda kv: (-kv[1] if isinstance(kv[1], (int, float)) else 0, str(kv[0])))
                    cinfo = dict(cinfo)
                    cinfo["categories"] = dict(items[:max_categories_per_col])
                    cinfo["categories_truncated"] = True
                    truncated = True
            bounded_cols[str(cname)] = cinfo
        payload["columns"] = bounded_cols

    def wrap(cur: Mapping[str, Any], is_trunc: bool, dropped_fields: list[str]) -> dict[str, Any]:
        env = {
            "max_bytes": effective_max,
            "byte_length": 0,
            "max_rows_preview": min(int(max_rows_preview), DEFAULT_MAX_ROWS_PREVIEW),
            "max_categories_per_col": min(int(max_categories_per_col), DEFAULT_MAX_CATEGORIES),
            "truncated": is_trunc,
            "dropped_fields": dropped_fields,
            "phi_status": phi_status,
            "blocked_reasons": list(blocked_reasons),
            "summary": dict(cur),
        }
        env["byte_length"] = encode_len(env)
        # Re-measure once in case digit count changed.
        env["byte_length"] = encode_len(env)
        return env

    envelope = wrap(payload, truncated, dropped)
    if envelope["byte_length"] > effective_max:
        truncated = True
        for key in list(sorted(payload.keys(), key=lambda k: len(json.dumps(payload[k], ensure_ascii=False)), reverse=True)):
            if envelope["byte_length"] <= effective_max:
                break
            payload.pop(key, None)
            dropped.append(key)
            envelope = wrap(payload, truncated, dropped)
    return envelope


def profile_missingness(
    rows: Sequence[Mapping[str, Any]],
    *,
    max_bytes: int = DEFAULT_MAX_BYTES,
    phi_status: str = "synthetic",
) -> dict[str, Any]:
    """Compute column-level missing counts and rates without exposing raw rows."""
    n = len(rows)
    columns = sorted({str(k) for r in rows for k in r.keys()})
    report: dict[str, dict[str, Any]] = {}
    for col in columns:
        if _normalized_field_key(col) in _FORBIDDEN_FIELD_TOKENS:
            continue
        missing = sum(1 for r in rows if _is_missing(r.get(col)))
        report[col] = {
            "missing_count": missing,
            "non_missing_count": n - missing,
            "missing_rate": round(missing / n, 4) if n else 0.0,
        }
    return bound_json_summary(
        {"n_rows": n, "n_columns_reported": len(report), "missingness": report},
        max_bytes=max_bytes,
        phi_status=phi_status,
    )


def inspect_cohort(
    rows: Sequence[Mapping[str, Any]],
    *,
    max_bytes: int = DEFAULT_MAX_BYTES,
    max_rows_preview: int = DEFAULT_MAX_ROWS_PREVIEW,
    max_categories_per_col: int = DEFAULT_MAX_CATEGORIES,
    min_cell_count: int = DEFAULT_MIN_CELL_COUNT,
    synthetic: bool = False,
) -> dict[str, Any]:
    """Return a bounded, PHI-safe structural summary of a cohort table."""
    n = len(rows)
    all_cols = sorted({str(k) for r in rows for k in r.keys()})
    suppressed_fields: list[str] = []
    col_summaries: dict[str, Any] = {}
    suppressed_cells = 0

    for col in all_cols:
        if _normalized_field_key(col) in _FORBIDDEN_FIELD_TOKENS:
            suppressed_fields.append(col)
            continue
        values = [r.get(col) for r in rows if not _is_missing(r.get(col))]
        nums = [x for x in (_try_float(v) for v in values) if x is not None]
        if values and len(nums) == len(values):
            sorted_nums = sorted(nums)
            mid = len(sorted_nums) // 2
            median = sorted_nums[mid] if len(sorted_nums) % 2 else (sorted_nums[mid - 1] + sorted_nums[mid]) / 2.0
            mean = sum(sorted_nums) / len(sorted_nums)
            col_summaries[col] = {
                "kind": "numeric",
                "n": len(sorted_nums),
                "missing": n - len(values),
                "mean": round(mean, 4),
                "median": round(median, 4),
                "min": round(sorted_nums[0], 4),
                "max": round(sorted_nums[-1], 4),
            }
        else:
            counts: dict[str, int] = {}
            for v in values:
                sv = str(v).strip()
                reasons: list[str] = []
                _scan_value_for_phi(sv, col, reasons)
                if reasons:
                    sv = "<redacted>"
                counts[sv] = counts.get(sv, 0) + 1
            safe_counts: dict[str, Any] = {}
            for cat, cnt in counts.items():
                if not synthetic and 0 < cnt < min_cell_count:
                    safe_counts[cat] = f"<{min_cell_count}"
                    suppressed_cells += 1
                else:
                    safe_counts[cat] = cnt
            col_summaries[col] = {
                "kind": "categorical",
                "n": len(values),
                "missing": n - len(values),
                "unique_count": len(counts),
                "categories": safe_counts,
            }

    return bound_json_summary(
        {
            "n_rows": n,
            "suppressed_identifier_columns": suppressed_fields,
            "suppressed_cell_count": suppressed_cells,
            "columns": col_summaries,
        },
        max_bytes=max_bytes,
        max_rows_preview=max_rows_preview,
        max_categories_per_col=max_categories_per_col,
        phi_status="synthetic" if synthetic else "verified_deidentified",
    )


def build_table1_summary(
    rows: Sequence[Mapping[str, Any]],
    *,
    group_col: str,
    numeric_cols: Sequence[str] = (),
    categorical_cols: Sequence[str] = (),
    min_cell_count: int = DEFAULT_MIN_CELL_COUNT,
    synthetic: bool = False,
    max_bytes: int = DEFAULT_MAX_BYTES,
) -> dict[str, Any]:
    """Build an aggregated Table 1 style baseline summary grouped by `group_col`."""
    if _normalized_field_key(group_col) in _FORBIDDEN_FIELD_TOKENS:
        raise PhiRedactionError([f"forbidden_group_col:{group_col}"])
    groups: dict[str, list[Mapping[str, Any]]] = {}
    for row in rows:
        g = str(row.get(group_col) or "missing").strip() or "missing"
        groups.setdefault(g, []).append(row)

    group_sizes: dict[str, Any] = {}
    suppressed_cells = 0
    for g, g_rows in sorted(groups.items()):
        if not synthetic and 0 < len(g_rows) < min_cell_count:
            group_sizes[g] = f"<{min_cell_count}"
            suppressed_cells += 1
        else:
            group_sizes[g] = len(g_rows)

    numeric_stats: dict[str, dict[str, Any]] = {}
    for col in numeric_cols:
        if _normalized_field_key(col) in _FORBIDDEN_FIELD_TOKENS:
            raise PhiRedactionError([f"forbidden_numeric_col:{col}"])
        per_group: dict[str, Any] = {}
        for g, g_rows in sorted(groups.items()):
            vals = [x for x in (_try_float(r.get(col)) for r in g_rows) if x is not None]
            if not vals:
                per_group[g] = {"n": 0, "mean": None, "sd": None}
                continue
            mean = sum(vals) / len(vals)
            var = sum((v - mean) ** 2 for v in vals) / max(1, len(vals) - 1) if len(vals) > 1 else 0.0
            per_group[g] = {"n": len(vals), "mean": round(mean, 4), "sd": round(math.sqrt(var), 4)}
        numeric_stats[col] = per_group

    categorical_stats: dict[str, dict[str, Any]] = {}
    for col in categorical_cols:
        if _normalized_field_key(col) in _FORBIDDEN_FIELD_TOKENS:
            raise PhiRedactionError([f"forbidden_categorical_col:{col}"])
        per_group_cat: dict[str, dict[str, Any]] = {}
        for g, g_rows in sorted(groups.items()):
            total = len(g_rows)
            counts: dict[str, int] = {}
            for r in g_rows:
                val = "missing" if _is_missing(r.get(col)) else str(r.get(col)).strip()
                counts[val] = counts.get(val, 0) + 1
            entry: dict[str, Any] = {}
            for cat, cnt in sorted(counts.items()):
                if not synthetic and 0 < cnt < min_cell_count:
                    entry[cat] = {"count": f"<{min_cell_count}", "pct": None}
                    suppressed_cells += 1
                else:
                    entry[cat] = {"count": cnt, "pct": round(100.0 * cnt / total, 2) if total else 0.0}
            per_group_cat[g] = entry
        categorical_stats[col] = per_group_cat

    return bound_json_summary(
        {
            "group_col": group_col,
            "n_total": len(rows),
            "group_sizes": group_sizes,
            "suppressed_cell_count": suppressed_cells,
            "numeric": numeric_stats,
            "categorical": categorical_stats,
        },
        max_bytes=max_bytes,
        phi_status="synthetic" if synthetic else "verified_deidentified",
    )
