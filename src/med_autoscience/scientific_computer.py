"""MAS Scientific Computer runtime (`opl.scientific_computer.v1`).

Implements:
- State-First workspace layout (`raw/` read-only, `derived/<analysis_hash>/`, `figures/`, `scratch/`)
- Analysis / Display hard decoupling with Early Cutoff cache key
  `(raw_inputs_sha256, script_sha256, profile_sha256)`
- Pluggable execution backends: `kernel` (warm Python worker pool with idle eviction
  and isolated namespaces), `sandbox` (`opl-fleet run --isolation sandbox --network none`),
  and `native` (delegates to `env_runner.run_in_environment`)
- Automatic 0-token `geometry_audit.v1` invocation after Display rendering (delegates to
  `med-scholar-skills` `geometry_audit.py` when present, with stdlib fallback)

Never signs medical conclusions, study truth, quality verdicts, or publication readiness.
"""

from __future__ import annotations

import atexit
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from typing import Any, Callable, Mapping, Sequence
import uuid
import xml.etree.ElementTree as ET

from med_autoscience.env_runner import (
    _atomic_write_json,
    _validate_cap_allow,
    run_in_environment,
    validate_execution_options,
)
from med_autoscience.research_codemode import (
    PHI_SCANNER_VERSION,
    PhiRedactionError,
    assert_panel_data_deidentified,
)


SCHEMA_VERSION = "opl.scientific_computer.v1"
PANEL_DATA_SCHEMA = "panel_data.v1"
GEOMETRY_AUDIT_SCHEMA = "geometry_audit.v1"
DEFAULT_KERNEL_IDLE_SECONDS = 600.0
DEFAULT_IMAGE_PROFILE = "opl-sci-biomed"

_NUM_RE = re.compile(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?")
_LENGTH_RE = re.compile(r"^\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)\s*([A-Za-z%]*)\s*$")
_FORBIDDEN_XML_RE = re.compile(r"<!\s*(?:DOCTYPE|ENTITY)\b", re.IGNORECASE)

_KERNEL_WORKER_CODE = """
import io
import json
import os
import sys
import tempfile
import traceback
from contextlib import redirect_stdout, redirect_stderr

def main():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        req = json.loads(line)
        if req.get("op") == "shutdown":
            sys.stdout.write(json.dumps({"ok": True, "shutdown": True}) + "\\n")
            sys.stdout.flush()
            return
        code = req.get("code", "")
        payload = req.get("payload") or {}
        cwd_override = req.get("cwd")
        orig_cwd = os.getcwd()
        orig_path = list(sys.path)
        stdout_buf = io.StringIO()
        stderr_buf = io.StringIO()
        ns = {"__name__": "__main__", "__builtins__": __builtins__, "PAYLOAD": payload}
        try:
            with tempfile.TemporaryDirectory(prefix="opl_kernel_ns_") as tmp_cwd:
                target_cwd = cwd_override if cwd_override else tmp_cwd
                os.chdir(target_cwd)
                with redirect_stdout(stdout_buf), redirect_stderr(stderr_buf):
                    exec(compile(code, "<opl-kernel-task>", "exec"), ns, ns)
            result = ns.get("RESULT", None)
            resp = {
                "ok": True,
                "result": result,
                "stdout": stdout_buf.getvalue()[:16384],
                "stderr": stderr_buf.getvalue()[:16384],
            }
        except Exception as exc:
            resp = {
                "ok": False,
                "error": f"{type(exc).__name__}: {exc}",
                "traceback": traceback.format_exc()[-4096:],
                "stdout": stdout_buf.getvalue()[:16384],
                "stderr": stderr_buf.getvalue()[:16384],
            }
        finally:
            os.chdir(orig_cwd)
            sys.path[:] = orig_path
        sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\\n")
        sys.stdout.flush()

if __name__ == "__main__":
    main()
"""


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _canonical_json_bytes(obj: Any) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def hash_bytes(data: bytes) -> str:
    return f"sha256:{hashlib.sha256(data).hexdigest()}"


def hash_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65_536), b""):
            h.update(chunk)
    return f"sha256:{h.hexdigest()}"


def hash_raw_inputs(raw_dir: Path) -> str:
    """Compute canonical SHA-256 over all files inside read-only `raw_dir`."""
    root = raw_dir.resolve()
    if not root.is_dir():
        raise FileNotFoundError(f"Raw data directory does not exist: {root}")
    entries: list[dict[str, str]] = []
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            raise PermissionError(f"Symlink disallowed in read-only raw directory: {path.name}")
        if path.is_file():
            rel = path.relative_to(root).as_posix()
            entries.append({"path": rel, "sha256": hash_file(path)})
    return hash_bytes(_canonical_json_bytes(entries))


def compute_cache_key(
    *,
    raw_inputs_sha256: str,
    script_sha256: str,
    profile_sha256: str,
) -> tuple[dict[str, str], str]:
    """Compute Early Cutoff 3-tuple cache key and immutable `analysis_hash`."""
    key = {
        "raw_inputs_sha256": raw_inputs_sha256,
        "script_sha256": script_sha256,
        "profile_sha256": profile_sha256,
    }
    analysis_hash = hash_bytes(_canonical_json_bytes(key))
    return key, analysis_hash


@dataclass(frozen=True)
class ScientificWorkspace:
    """State-First four-directory workspace layout."""

    raw_dir: Path
    work_root: Path

    @property
    def derived_root(self) -> Path:
        return self.work_root / "derived"

    @property
    def figures_dir(self) -> Path:
        return self.work_root / "figures"

    @property
    def scratch_dir(self) -> Path:
        return self.work_root / "scratch"

    def derived_dir(self, analysis_hash: str) -> Path:
        if not re.fullmatch(r"sha256:[0-9a-f]{64}", analysis_hash):
            raise ValueError(f"Invalid analysis_hash format: {analysis_hash}")
        return self.derived_root / analysis_hash

    def ensure_work_dirs(self) -> None:
        self.derived_root.mkdir(parents=True, exist_ok=True)
        self.figures_dir.mkdir(parents=True, exist_ok=True)
        self.scratch_dir.mkdir(parents=True, exist_ok=True)

    def assert_not_in_raw(self, target_path: Path) -> None:
        raw_resolved = self.raw_dir.resolve()
        target_resolved = target_path.resolve()
        try:
            target_resolved.relative_to(raw_resolved)
        except ValueError:
            return
        raise PermissionError(f"Write refused: target path lies inside read-only raw directory ({raw_resolved}).")


class WarmPythonKernelPool:
    """Warm persistent Python worker process with idle eviction and fresh per-task namespaces."""

    def __init__(self, *, idle_timeout_sec: float = DEFAULT_KERNEL_IDLE_SECONDS, python_bin: str | None = None) -> None:
        self.idle_timeout_sec = float(idle_timeout_sec)
        self.python_bin = python_bin or sys.executable
        self._lock = threading.Lock()
        self._proc: subprocess.Popen[str] | None = None
        self._last_used: float = 0.0
        self.start_count: int = 0
        self.eviction_count: int = 0
        atexit.register(self.close)

    def _is_alive(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def _stop_locked(self, *, evicted: bool = False) -> None:
        proc = self._proc
        self._proc = None
        if proc is None:
            return
        if evicted:
            self.eviction_count += 1
        try:
            if proc.stdin and proc.poll() is None:
                proc.stdin.write(json.dumps({"op": "shutdown"}) + "\n")
                proc.stdin.flush()
            proc.wait(timeout=1.5)
        except Exception:
            try:
                proc.kill()
                proc.wait(timeout=1.5)
            except Exception:
                pass

    def evict_if_idle(self) -> bool:
        with self._lock:
            if self._is_alive() and (time.monotonic() - self._last_used) >= self.idle_timeout_sec:
                self._stop_locked(evicted=True)
                return True
            return False

    def _ensure_worker_locked(self) -> subprocess.Popen[str]:
        if self._is_alive() and (time.monotonic() - self._last_used) >= self.idle_timeout_sec:
            self._stop_locked(evicted=True)
        if not self._is_alive():
            self._proc = subprocess.Popen(
                [self.python_bin, "-c", _KERNEL_WORKER_CODE],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                bufsize=1,
            )
            self.start_count += 1
        return self._proc  # type: ignore[return-value]

    def execute(
        self,
        code: str,
        *,
        payload: Mapping[str, Any] | None = None,
        cwd: Path | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            proc = self._ensure_worker_locked()
            assert proc.stdin is not None and proc.stdout is not None
            req = {
                "op": "exec",
                "code": code,
                "payload": dict(payload or {}),
                "cwd": str(cwd) if cwd else None,
            }
            proc.stdin.write(json.dumps(req, ensure_ascii=False) + "\n")
            proc.stdin.flush()
            line = proc.stdout.readline()
            self._last_used = time.monotonic()
            if not line:
                self._stop_locked(evicted=False)
                raise RuntimeError("Warm Python kernel worker exited unexpectedly.")
            resp = json.loads(line)
            if not isinstance(resp, dict):
                raise RuntimeError("Malformed kernel worker response.")
            return resp

    def close(self) -> None:
        with self._lock:
            self._stop_locked(evicted=False)


def build_sandbox_command(
    *,
    stage_phase: str,
    workspace: ScientificWorkspace,
    analysis_hash: str,
    command: Sequence[str],
    image_profile: str = DEFAULT_IMAGE_PROFILE,
    isolation_mode: str = "sandbox",
    network_mode: str = "none",
    cap_allow: Sequence[str] = (),
    cap_max_requests: int | None = None,
) -> list[str]:
    """Assemble `opl-fleet run` invocation enforcing Display zero-raw-mount decoupling."""
    if stage_phase not in {"analysis", "display", "codemode"}:
        raise ValueError(f"Unsupported stage_phase: {stage_phase}")
    if isolation_mode not in {"sandbox", "microvm"}:
        raise ValueError("build_sandbox_command requires isolation_mode in {'sandbox', 'microvm'}.")
    if stage_phase == "display" and network_mode != "none":
        raise ValueError("Display phase must run with --network none.")
    validated_cap_allow = _validate_cap_allow(cap_allow)
    if validated_cap_allow:
        if stage_phase == "display":
            raise ValueError("Display phase must not declare cap_allow.")
        if isolation_mode == "native" or network_mode != "gateway-only":
            raise ValueError("cap_allow requires non-native isolation and network_mode='gateway-only'.")
    if cap_max_requests is not None:
        if not validated_cap_allow:
            raise ValueError("cap_max_requests requires non-empty cap_allow.")
        if isinstance(cap_max_requests, bool) or not isinstance(cap_max_requests, int) or not (1 <= cap_max_requests <= 10000):
            raise ValueError("cap_max_requests must be in 1..=10000.")
    derived_host = workspace.derived_dir(analysis_hash).resolve()
    cmd = [
        "opl-fleet",
        "run",
        "--isolation",
        isolation_mode,
        "--network",
        network_mode,
        "--profile",
        image_profile,
    ]
    if stage_phase in {"analysis", "codemode"}:
        cmd.extend(["--mount-ro", f"{workspace.raw_dir.resolve()}:/data/raw"])
        if stage_phase == "analysis":
            cmd.extend(["--mount-rw", f"{derived_host}:/work/derived/{analysis_hash}"])
        else:
            cmd.extend(["--mount-ro", f"{derived_host}:/work/derived/{analysis_hash}"])
    else:
        # Display hard decoupling: /data/raw is NEVER mounted, derived is strictly :ro.
        cmd.extend(["--mount-ro", f"{derived_host}:/work/derived/{analysis_hash}"])
        cmd.extend(["--mount-rw", f"{workspace.figures_dir.resolve()}:/work/figures"])
    cmd.extend(["--mount-rw", f"{workspace.scratch_dir.resolve()}:/work/scratch"])
    if validated_cap_allow:
        cmd.extend(["--cap-allow", ",".join(validated_cap_allow)])
    if cap_max_requests is not None:
        cmd.extend(["--cap-max-requests", str(cap_max_requests)])
    cmd.append("--")
    cmd.extend(command)
    return cmd


def build_panel_data_v1(
    *,
    analysis_hash: str,
    cache_key: Mapping[str, str],
    domain_id: str,
    figure_id: str,
    panel_id: str,
    template_id: str | None,
    script_ref: str,
    execution_backend: str,
    environment_manifest_ref: str | None,
    phi_status: str,
    units: Mapping[str, str],
    series: Sequence[Mapping[str, Any]],
    tables: Mapping[str, Any],
    summary_stats: Mapping[str, Any],
    annotations: Sequence[Mapping[str, Any]] = (),
    min_cell_count: int = 5,
    suppressed_cell_count: int = 0,
) -> dict[str, Any]:
    panel = {
        "schema_version": PANEL_DATA_SCHEMA,
        "analysis_hash": analysis_hash,
        "cache_key": dict(cache_key),
        "domain_id": domain_id,
        "figure_id": figure_id,
        "panel_id": panel_id,
        "template_id": template_id,
        "created_at": _utc_now_iso(),
        "phi_redaction": {
            "status": phi_status,
            "scanner_version": PHI_SCANNER_VERSION,
            "checked_fields": sorted(units.keys()),
            "row_level_exposed": False,
            "min_cell_count": min_cell_count,
            "suppressed_cell_count": suppressed_cell_count,
            "blocked_reasons": [],
        },
        "provenance": {
            "script_ref": script_ref,
            "script_sha256": cache_key["script_sha256"],
            "raw_inputs_sha256": cache_key["raw_inputs_sha256"],
            "profile_sha256": cache_key["profile_sha256"],
            "execution_backend": execution_backend,
            "environment_manifest_ref": environment_manifest_ref,
        },
        "units": dict(units),
        "series": [dict(item) for item in series],
        "tables": dict(tables),
        "summary_stats": dict(summary_stats),
        "annotations": [dict(item) for item in annotations],
    }
    assert_panel_data_deidentified(panel, min_cell_count=min_cell_count)
    return panel


def _load_scholar_geometry_auditor() -> Any | None:
    """Locate `med-scholar-skills` pure-stdlib `geometry_audit.py` if available."""
    candidates: list[Path] = []
    env_root = os.environ.get("OPL_SCHOLAR_SKILLS_ROOT")
    if env_root:
        candidates.append(Path(env_root))
    repo_root = Path(__file__).resolve().parents[2]
    candidates.append(repo_root.parent / "med-scholar-skills")
    for root in candidates:
        mod_path = root / "packs" / "medical-display-core" / "src" / "fenggaolab_org_medical_display_core" / "geometry_audit.py"
        if mod_path.is_file():
            spec = importlib.util.spec_from_file_location("opl_scholar_geometry_audit", mod_path)
            if spec and spec.loader:
                mod = importlib.util.module_from_spec(spec)
                sys.modules[spec.name] = mod
                spec.loader.exec_module(mod)
                return mod
    return None


def _fallback_audit_svg_geometry(svg_path: Path, *, max_auto_repair_rounds: int = 2, round_index: int = 0) -> dict[str, Any]:
    """Compact pure-stdlib fallback when `med-scholar-skills` is not co-located."""
    text = svg_path.read_text(encoding="utf-8")
    if _FORBIDDEN_XML_RE.search(text):
        raise ValueError("Forbidden XML DOCTYPE/ENTITY declaration in SVG.")
    root = ET.fromstring(text)
    vb = _NUM_RE.findall(root.get("viewBox") or "")
    width_pt = float(vb[2]) * 0.75 if len(vb) == 4 else 518.4
    height_pt = float(vb[3]) * 0.75 if len(vb) == 4 else 360.0
    m_w = _LENGTH_RE.match(root.get("width") or "")
    m_h = _LENGTH_RE.match(root.get("height") or "")
    if m_w and m_h:
        u_map = {"pt": 1.0, "in": 72.0, "px": 0.75, "": 0.75}
        if m_w.group(2).lower() in u_map and m_h.group(2).lower() in u_map:
            width_pt = float(m_w.group(1)) * u_map[m_w.group(2).lower()]
            height_pt = float(m_h.group(1)) * u_map[m_h.group(2).lower()]

    findings: list[dict[str, Any]] = []
    min_font: float | None = None
    text_count = 0
    for idx, elem in enumerate(root.iter(), 1):
        tag = elem.tag.split("}", 1)[-1].lower()
        if tag != "text":
            continue
        content = "".join(elem.itertext()).strip()
        if not content:
            continue
        text_count += 1
        fs_match = _LENGTH_RE.match(elem.get("font-size") or "10")
        fs_pt = float(fs_match.group(1)) if fs_match else 10.0
        min_font = fs_pt if min_font is None else min(min_font, fs_pt)
        if fs_pt < 6.0:
            findings.append({
                "finding_id": f"ga_{len(findings) + 1:04d}",
                "rule_id": "min_font_size_violation",
                "severity": "fail",
                "element_ids": [elem.get("id") or f"text_{idx}"],
                "bbox_source": "svg_fallback",
                "bbox_pt": None,
                "measured": {"font_size_pt": fs_pt},
                "threshold": {"warn_pt": 7.0, "fail_pt": 6.0},
                "suggested_fix": {
                    "action": "increase_font_size",
                    "target": elem.get("id") or f"text_{idx}",
                    "params": {"min_font_size_pt": 6.5},
                    "rationale": f"Effective font size {fs_pt} pt is below 6.0 pt.",
                },
            })
    fail_n = sum(1 for f in findings if f["severity"] == "fail")
    return {
        "schema_version": GEOMETRY_AUDIT_SCHEMA,
        "status": "fail" if fail_n else "pass",
        "authority": False,
        "publication_ready": False,
        "can_create_typed_blocker": False,
        "target_refs": {"svg_ref": svg_path.name, "pdf_ref": None, "png_ref": None, "layout_sidecar_ref": None},
        "device_pt": {"width_pt": round(width_pt, 2), "height_pt": round(height_pt, 2), "device_size_source": "svg_fallback"},
        "metrics": {"text_box_count": text_count, "min_font_size_pt": min_font},
        "finding_counts": {"fail": fail_n, "warn": 0},
        "findings": findings,
        "repair_loop_budget": {"max_auto_repair_rounds": max_auto_repair_rounds, "round_index": round_index},
    }


def run_geometry_audit(
    *,
    svg_path: Path,
    sidecar_path: Path | None = None,
    png_path: Path | None = None,
    pdf_path: Path | None = None,
    pdf_ref: str | None = None,
    max_auto_repair_rounds: int = 2,
    round_index: int = 0,
) -> dict[str, Any]:
    """Run deterministic 0-token geometry audit (`authority=False`)."""
    scholar_mod = _load_scholar_geometry_auditor()
    if scholar_mod is not None:
        return scholar_mod.audit_geometry(
            svg_path=svg_path,
            sidecar_path=sidecar_path,
            png_path=png_path,
            pdf_path=pdf_path,
            pdf_ref=pdf_ref,
            max_auto_repair_rounds=max_auto_repair_rounds,
            round_index=round_index,
        )
    return _fallback_audit_svg_geometry(svg_path, max_auto_repair_rounds=max_auto_repair_rounds, round_index=round_index)


def run_analysis(
    *,
    workspace: ScientificWorkspace,
    script_path: Path,
    profile_sha256: str,
    analyzer: Callable[[Path], dict[str, Any]],
    execution_backend: str = "kernel",
    isolation_mode: str = "native",
    network_mode: str = "none",
) -> dict[str, Any]:
    """Stage A (Analysis): enforce Early Cutoff cache and PHI-safe `panel_data.v1` emission."""
    workspace.ensure_work_dirs()
    raw_inputs_sha256 = hash_raw_inputs(workspace.raw_dir)
    script_sha256 = hash_file(script_path)
    cache_key, analysis_hash = compute_cache_key(
        raw_inputs_sha256=raw_inputs_sha256,
        script_sha256=script_sha256,
        profile_sha256=profile_sha256,
    )
    derived_dir = workspace.derived_dir(analysis_hash)
    manifest_path = derived_dir / "analysis_manifest.json"
    panel_path = derived_dir / "panel_data.json"

    if manifest_path.is_file() and panel_path.is_file():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        actual_panel_sha = hash_file(panel_path)
        if manifest.get("panel_data_sha256") == actual_panel_sha:
            panel_doc = json.loads(panel_path.read_text(encoding="utf-8"))
            assert_panel_data_deidentified(panel_doc)
            return {
                "analysis_hash": analysis_hash,
                "cache_key": cache_key,
                "analysis_cache_hit": True,
                "panel_data_path": panel_path,
                "panel_data_sha256": actual_panel_sha,
                "execution_backend": execution_backend,
                "isolation_mode": isolation_mode,
                "network_mode": network_mode,
            }

    workspace.assert_not_in_raw(panel_path)
    panel_doc = analyzer(workspace.raw_dir)
    assert_panel_data_deidentified(panel_doc)

    panel_sha = _atomic_write_json(panel_path, panel_doc)
    manifest_doc = {
        "schema_version": SCHEMA_VERSION,
        "analysis_hash": analysis_hash,
        "cache_key": cache_key,
        "panel_data_sha256": panel_sha,
        "script_ref": script_path.name,
        "execution_backend": execution_backend,
        "created_at": _utc_now_iso(),
    }
    _atomic_write_json(manifest_path, manifest_doc)
    return {
        "analysis_hash": analysis_hash,
        "cache_key": cache_key,
        "analysis_cache_hit": False,
        "panel_data_path": panel_path,
        "panel_data_sha256": panel_sha,
        "execution_backend": execution_backend,
        "isolation_mode": isolation_mode,
        "network_mode": network_mode,
    }


def run_display(
    *,
    workspace: ScientificWorkspace,
    analysis_hash: str,
    expected_panel_sha256: str,
    renderer: Callable[[Mapping[str, Any], Path, Sequence[Mapping[str, Any]]], Path],
    cache_key: Mapping[str, str] | None = None,
    analysis_cache_hit: bool = True,
    execution_backend: str = "kernel",
    isolation_mode: str = "native",
    network_mode: str = "none",
    max_auto_repair_rounds: int = 2,
) -> dict[str, Any]:
    """Stage B (Display): zero-raw-access render + bounded `geometry_audit.v1` repair loop + receipt."""
    if network_mode != "none":
        raise ValueError("Display phase requires network_mode='none'.")
    workspace.ensure_work_dirs()
    derived_dir = workspace.derived_dir(analysis_hash)
    panel_path = derived_dir / "panel_data.json"
    if not panel_path.is_file():
        raise FileNotFoundError(f"Missing panel_data.json for Display phase: {panel_path}")
    actual_sha = hash_file(panel_path)
    if actual_sha != expected_panel_sha256:
        raise ValueError(f"panel_data_sha256 mismatch: expected {expected_panel_sha256}, got {actual_sha}")

    panel_doc = json.loads(panel_path.read_text(encoding="utf-8"))
    # Fail closed before passing data to renderer or plotting LLM context.
    assert_panel_data_deidentified(panel_doc)

    # Display never receives `workspace.raw_dir`.
    workspace.assert_not_in_raw(workspace.figures_dir)
    started_at = _utc_now_iso()
    prior_findings: list[dict[str, Any]] = []
    svg_path: Path | None = None
    audit_report: dict[str, Any] = {}

    for round_idx in range(max_auto_repair_rounds + 1):
        svg_path = renderer(panel_doc, workspace.figures_dir, prior_findings)
        workspace.assert_not_in_raw(svg_path)
        audit_report = run_geometry_audit(
            svg_path=svg_path,
            max_auto_repair_rounds=max_auto_repair_rounds,
            round_index=round_idx,
        )
        if audit_report["status"] != "fail":
            break
        prior_findings = list(audit_report["findings"])

    assert svg_path is not None
    audit_path = workspace.figures_dir / f"{svg_path.stem}.geometry_audit.json"
    _atomic_write_json(audit_path, audit_report)

    execution_id = f"mas_sci_exec_{uuid.uuid4().hex[:16]}"
    receipt_path = workspace.figures_dir / f"{execution_id}.execution.receipt.json"
    receipt = {
        "surface_kind": "mas_runtime_environment_execution_receipt",
        "execution_id": execution_id,
        "execution_backend": execution_backend,
        "isolation_mode": isolation_mode,
        "network_mode": network_mode,
        "analysis_cache_hit": analysis_cache_hit,
        "analysis_hash": analysis_hash,
        "cache_key": dict(cache_key) if cache_key else dict(panel_doc.get("cache_key") or {}),
        "panel_data_sha256": actual_sha,
        "geometry_audit": {
            "schema_version": GEOMETRY_AUDIT_SCHEMA,
            "status": audit_report["status"],
            "report_ref": audit_path.name,
            "finding_counts": dict(audit_report["finding_counts"]),
            "authority": False,
        },
        "failure_phase": None if audit_report["status"] != "fail" else "geometry_audit",
        "timed_out": False,
        "exit_code": 0 if audit_report["status"] != "fail" else 1,
        "started_at": started_at,
        "finished_at": _utc_now_iso(),
    }
    _atomic_write_json(receipt_path, receipt)
    return {
        "svg_path": svg_path,
        "geometry_audit_path": audit_path,
        "geometry_audit": audit_report,
        "receipt_path": receipt_path,
        "receipt": receipt,
    }


def execute_native_command(
    command: Sequence[str],
    *,
    artifact_root: Path,
    execution_backend: str = "native",
    isolation_mode: str = "native",
    network_mode: str = "none",
    image_profile: str | None = None,
    mount_ro: Sequence[str] = (),
    mount_rw: Sequence[str] = (),
    cap_allow: Sequence[str] = (),
    cap_max_requests: int | None = None,
    analysis_cache_hit: bool | None = None,
    panel_data_sha256: str | None = None,
    analysis_hash: str | None = None,
    cache_key: Mapping[str, str] | None = None,
    geometry_audit: Mapping[str, Any] | None = None,
    timeout_ms: int | None = None,
) -> dict[str, Any]:
    """Delegate execution through `env_runner.run_in_environment` with Scientific Computer receipt fields."""
    validate_execution_options(
        execution_backend=execution_backend,
        isolation_mode=isolation_mode,
        network_mode=network_mode,
        mount_ro=mount_ro,
        mount_rw=mount_rw,
        cap_allow=cap_allow,
        cap_max_requests=cap_max_requests,
    )
    if execution_backend == "sandbox" and shutil.which("opl-fleet") is None:
        raise FileNotFoundError("opl-fleet CLI not found for sandbox backend.")
    return run_in_environment(
        command,
        artifact_root=artifact_root,
        execution_backend=execution_backend,
        isolation_mode=isolation_mode,
        network_mode=network_mode,
        image_profile=image_profile,
        mount_ro=mount_ro,
        mount_rw=mount_rw,
        cap_allow=cap_allow,
        cap_max_requests=cap_max_requests,
        analysis_cache_hit=analysis_cache_hit,
        panel_data_sha256=panel_data_sha256,
        analysis_hash=analysis_hash,
        cache_key=cache_key,
        geometry_audit=geometry_audit,
        timeout_ms=timeout_ms,
    )
