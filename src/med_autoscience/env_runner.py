"""Domain-owned task environment preparation and provenance runner for MedAutoScience (MAS).

Under OPL Framework v2, runtime environment resolution (`uv` for Python, `renv` / `Rscript`
for R, and Scholar display dependency profiles) is owned by the MAS domain package rather
than a host `opl env` subcommand. Every execution mints an `OPL_ENV_EXECUTION_ID` and binds
an immutable content-addressed `OPL_ENV_MANIFEST_REF` written atomically via sibling temp
file + fsync + os.replace.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import uuid
from typing import Any, Mapping, Sequence


ENV_MANIFEST_SURFACE_KIND = "mas_runtime_environment_manifest"
ENV_MANIFEST_VERSION = "mas-runtime-environment-manifest.v1"
ENV_RECEIPT_SURFACE_KIND = "mas_runtime_environment_execution_receipt"
ENV_DIAGNOSTIC_SURFACE_KIND = "mas_environment_dependency_diagnostic"

_PYTHON_DEP_CHECK_SCRIPT = """import re
import sys
from importlib.metadata import version

_CLAUSE_RE = re.compile(r"^(>=|<=|==|!=|~=|>|<)\\s*(.+)$")
_VERSION_RE = re.compile(r"^\\d+(?:\\.\\d+)*$")


def _parse_release(text):
    if not _VERSION_RE.match(text):
        raise ValueError(f"Unsupported version format without packaging: {text}")
    return tuple(int(part) for part in text.split("."))


def _cmp_versions(left, right):
    width = max(len(left), len(right))
    l_pad = left + (0,) * (width - len(left))
    r_pad = right + (0,) * (width - len(right))
    return (l_pad > r_pad) - (l_pad < r_pad)


def _check_clause_stdlib(installed, clause, spec):
    clause = clause.strip()
    if not clause:
        return
    match = _CLAUSE_RE.match(clause)
    if not match:
        sys.exit(f"packaging is required to evaluate dependency specifier: {spec}")
    op, target = match.group(1), match.group(2).strip()
    try:
        if target.endswith(".*"):
            if op not in {"==", "!="}:
                raise ValueError(f"Unsupported wildcard operator {op} in {spec}")
            prefix = _parse_release(target[:-2])
            inst = _parse_release(installed)
            inst_pad = inst + (0,) * max(0, len(prefix) - len(inst))
            matched = inst_pad[: len(prefix)] == prefix
            ok = matched if op == "==" else not matched
        elif op == "~=":
            tgt = _parse_release(target)
            if len(tgt) < 2:
                raise ValueError(f"Compatible release requires >=2 segments in {spec}")
            inst = _parse_release(installed)
            upper = tgt[:-2] + (tgt[-2] + 1,)
            ok = _cmp_versions(inst, tgt) >= 0 and _cmp_versions(inst, upper) < 0
        else:
            inst = _parse_release(installed)
            tgt = _parse_release(target)
            cmp_val = _cmp_versions(inst, tgt)
            ok = {
                "==": cmp_val == 0,
                "!=": cmp_val != 0,
                ">=": cmp_val >= 0,
                "<=": cmp_val <= 0,
                ">": cmp_val > 0,
                "<": cmp_val < 0,
            }[op]
    except ValueError as exc:
        sys.exit(f"packaging is required to evaluate dependency {spec}: {exc}")
    if not ok:
        sys.exit(f"Unsatisfied dependency {spec} (installed {installed})")


for spec in sys.argv[1:]:
    try:
        from packaging.requirements import Requirement
    except ImportError:
        if ";" in spec or " @ " in spec:
            sys.exit(f"packaging is required to evaluate dependency {spec}")
        parts = re.split(r"(?=[<>=!~])", spec, maxsplit=1)
        name = parts[0].split("[", 1)[0].strip()
        specifier = parts[1].strip() if len(parts) > 1 else ""
        installed = version(name)
        if specifier:
            for clause in specifier.split(","):
                _check_clause_stdlib(installed, clause, spec)
    else:
        req = Requirement(spec)
        installed = version(req.name)
        if req.specifier and installed not in req.specifier:
            sys.exit(f"Unsatisfied dependency {spec} (installed {installed})")
"""


class EnvironmentPreparationError(RuntimeError):
    """Raised when required binaries, profiles, or packages cannot be resolved."""

    def __init__(self, code: str, message: str, diagnostic_ref: str | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.diagnostic_ref = diagnostic_ref


@dataclass(frozen=True)
class PreparedEnvironment:
    profile_key: str
    selected_profile_ids: tuple[str, ...]
    requirement_profile_path: Path
    manifest_path: Path
    manifest_ref: str
    manifest_sha256: str
    resolved_binaries: Mapping[str, str]
    python_packages: tuple[str, ...]
    r_packages: tuple[str, ...]
    reused_cached_manifest: bool


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _sha256_prefixed(raw: bytes) -> str:
    return f"sha256:{hashlib.sha256(raw).hexdigest()}"


def _atomic_write_json(target_path: Path, payload: Mapping[str, Any]) -> str:
    target_path.parent.mkdir(parents=True, exist_ok=True)
    encoded = (json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8")
    tmp_path = target_path.parent / f".{target_path.name}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp"
    fd = os.open(str(tmp_path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(encoded)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, target_path)
    except Exception:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    return _sha256_prefixed(encoded)


def _safe_rel_ref(target: Path, artifact_root: Path) -> str:
    try:
        return target.resolve().relative_to(artifact_root.resolve()).as_posix()
    except ValueError:
        return target.name


def _default_requirement_profile_path() -> Path:
    repo_candidate = Path(__file__).resolve().parents[2] / "contracts" / "runtime_environment_requirements.json"
    if repo_candidate.is_file():
        return repo_candidate
    raise FileNotFoundError(f"Default requirement profile not found: {repo_candidate}")


def _resolve_binary(name: str, artifact_root: Path) -> str | None:
    if name in {"python", "python3"}:
        venv_py = artifact_root / ".venv" / "bin" / "python"
        if venv_py.is_file() and os.access(venv_py, os.X_OK):
            return str(venv_py)
        return sys.executable
    found = shutil.which(name)
    if found:
        return found
    for prefix in ("/opt/homebrew/bin", "/usr/local/bin", "/Library/Frameworks/R.framework/Resources/bin"):
        candidate = Path(prefix) / name
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
    return None


def _probe_binary_version(binary_path: str, timeout: float = 5) -> str:
    try:
        proc = subprocess.run(
            [binary_path, "--version"],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        text = (proc.stdout or proc.stderr or "").strip().splitlines()
        return text[0].strip()[:200] if text else "unknown"
    except Exception:
        return "unknown"


def _load_and_select_profiles(
    profile_file: Path,
    profile_ids: Sequence[str],
    fallback_profile: str | None,
) -> tuple[dict[str, Any], list[dict[str, Any]], tuple[str, ...]]:
    try:
        doc = json.loads(profile_file.read_text(encoding="utf-8"))
    except Exception as exc:
        raise EnvironmentPreparationError(
            "requirement_profile_unreadable",
            f"Could not parse requirement profile '{profile_file}': {exc}",
        ) from exc

    if not isinstance(doc, dict) or not isinstance(doc.get("profiles"), list):
        raise EnvironmentPreparationError(
            "requirement_profile_malformed",
            f"Requirement profile '{profile_file}' must declare a 'profiles' list.",
        )

    by_id: dict[str, dict[str, Any]] = {}
    for entry in doc["profiles"]:
        if isinstance(entry, dict) and isinstance(entry.get("profile_id"), str) and entry["profile_id"].strip():
            by_id[entry["profile_id"].strip()] = entry

    requested_ids = [pid.strip() for pid in profile_ids if pid and pid.strip()]
    if not requested_ids:
        default_id = (
            fallback_profile.strip()
            if fallback_profile and fallback_profile.strip() in by_id
            else str(doc.get("profile_id") or "").strip()
        )
        if default_id:
            requested_ids = [default_id]

    normalized_ids = tuple(dict.fromkeys(requested_ids))
    if not normalized_ids:
        raise EnvironmentPreparationError(
            "requirement_profile_id_missing",
            f"No requirement_profile_id selected from '{profile_file}'.",
        )

    missing = [pid for pid in normalized_ids if pid not in by_id]
    if missing:
        raise EnvironmentPreparationError(
            "requirement_profile_id_unknown",
            f"Unknown requirement_profile_id {missing} in '{profile_file}' (available: {sorted(by_id)}).",
        )

    return doc, [by_id[pid] for pid in normalized_ids], normalized_ids


def _write_dependency_diagnostic(
    artifact_root: Path,
    code: str,
    message: str,
    details: Mapping[str, Any],
) -> str:
    diag_dir = artifact_root / "artifacts" / "env" / "diagnostics"
    diag_path = diag_dir / f"{code}-{uuid.uuid4().hex[:8]}.json"
    _atomic_write_json(
        diag_path,
        {
            "surface_kind": ENV_DIAGNOSTIC_SURFACE_KIND,
            "code": code,
            "message": message,
            "details": dict(details),
            "created_at": _utc_now_iso(),
        },
    )
    return _safe_rel_ref(diag_path, artifact_root)


def prepare_environment(
    *,
    artifact_root: Path,
    requirement_profile: Path | None = None,
    requirement_profile_ids: Sequence[str] = (),
    profile: str | None = "analysis-display",
    domain: str = "mas",
    prepare_timeout_ms: int = 600_000,
    apply: bool = False,
) -> PreparedEnvironment:
    """Validate and cache a MAS analysis/display environment manifest without global mutation."""
    root = artifact_root.resolve()
    req_path = (requirement_profile or _default_requirement_profile_path()).resolve()
    if not req_path.is_file():
        diag_ref = _write_dependency_diagnostic(
            root,
            "requirement_profile_missing",
            f"Requirement profile does not exist: {req_path}",
            {"requirement_profile": str(req_path)},
        )
        raise EnvironmentPreparationError(
            "requirement_profile_missing",
            f"Requirement profile does not exist: {req_path}",
            diagnostic_ref=diag_ref,
        )

    try:
        doc, selected_entries, normalized_ids = _load_and_select_profiles(
            req_path,
            requirement_profile_ids,
            profile,
        )
    except EnvironmentPreparationError as err:
        diag_ref = _write_dependency_diagnostic(
            root,
            err.code,
            str(err),
            {
                "requirement_profile": str(req_path),
                "requested_profile_ids": list(requirement_profile_ids),
            },
        )
        raise EnvironmentPreparationError(err.code, str(err), diagnostic_ref=diag_ref) from err

    required_binaries: dict[str, bool] = {}
    py_pkgs: dict[str, str] = {}
    r_pkgs: dict[str, str] = {}

    for entry in selected_entries:
        for bin_spec in entry.get("runtime_binaries", []) or []:
            if isinstance(bin_spec, str) and bin_spec.strip():
                bname = bin_spec.strip()
                required_binaries[bname] = required_binaries.get(bname, False) or True
            elif isinstance(bin_spec, dict) and isinstance(bin_spec.get("name"), str):
                bname = bin_spec["name"].strip()
                req_flag = bool(bin_spec.get("required", True))
                required_binaries[bname] = required_binaries.get(bname, False) or req_flag

        lang_pkgs = entry.get("language_packages")
        if isinstance(lang_pkgs, dict):
            for lang, target_map in (("python", py_pkgs), ("r", r_pkgs)):
                for raw_pkg in lang_pkgs.get(lang, []) or []:
                    if isinstance(raw_pkg, dict) and raw_pkg.get("required") is False:
                        continue
                    pkg_spec = (
                        raw_pkg.strip()
                        if isinstance(raw_pkg, str)
                        else str(raw_pkg.get("name") or "").strip()
                        if isinstance(raw_pkg, dict)
                        else ""
                    )
                    if not pkg_spec:
                        continue
                    base_name = pkg_spec.split("==")[0].split(">=")[0].split("<=")[0].strip()
                    prev = target_map.get(base_name)
                    if prev is not None and prev != pkg_spec:
                        msg = f"Conflicting {lang} requirement for '{base_name}': '{prev}' vs '{pkg_spec}'."
                        diag_ref = _write_dependency_diagnostic(
                            root,
                            "conflicting_package_requirements",
                            msg,
                            {"language": lang, "package": base_name, "specs": [prev, pkg_spec]},
                        )
                        raise EnvironmentPreparationError(
                            "conflicting_package_requirements",
                            msg,
                            diagnostic_ref=diag_ref,
                        )
                    target_map[base_name] = pkg_spec

    if py_pkgs and "python" not in required_binaries:
        required_binaries["python3"] = True
    if r_pkgs:
        required_binaries["Rscript"] = True
    resolved_binaries: dict[str, str] = {}
    missing_binaries: list[str] = []
    for bname, is_required in sorted(required_binaries.items()):
        resolved = _resolve_binary(bname, root)
        if resolved:
            resolved_binaries[bname] = resolved
        elif is_required:
            missing_binaries.append(bname)

    if missing_binaries:
        msg = f"Missing required runtime binaries for profile {list(normalized_ids)}: {missing_binaries}"
        diag_ref = _write_dependency_diagnostic(
            root,
            "missing_runtime_binary",
            msg,
            {"missing_binaries": missing_binaries, "profile_ids": list(normalized_ids)},
        )
        raise EnvironmentPreparationError("missing_runtime_binary", msg, diagnostic_ref=diag_ref)

    uv_bin = _resolve_binary("uv", root)
    deadline = time.monotonic() + prepare_timeout_ms / 1000

    def check(cmd: list[str]) -> None:
        subprocess.run(cmd, cwd=root, timeout=max(0.001, deadline - time.monotonic()),
                       capture_output=True, text=True, check=True)

    root.mkdir(parents=True, exist_ok=True)
    try:
        if py_pkgs:
            if apply and uv_bin:
                local = root / ".venv" / "bin" / "python"
                if not local.exists():
                    check([uv_bin, "venv", str(root / ".venv")])
                check([uv_bin, "pip", "install", "--python", str(local), "--", *py_pkgs.values()])
                for name in ("python", "python3"):
                    if name in resolved_binaries:
                        resolved_binaries[name] = str(local)
            python = resolved_binaries.get("python") or resolved_binaries["python3"]
            check([python, "-c", _PYTHON_DEP_CHECK_SCRIPT, *py_pkgs.values()])
        if r_pkgs:
            rscript = resolved_binaries["Rscript"]
            if apply and (root / "renv.lock").is_file():
                check([rscript, "-e", "renv::restore(project=getwd(), prompt=FALSE)"])
            check([rscript, "-e", """p <- commandArgs(TRUE)
missing <- p[!vapply(p, requireNamespace, logical(1), quietly=TRUE)]
if (length(missing)) stop(paste("Missing R packages", paste(missing, collapse=", ")))""", *r_pkgs])
    except (subprocess.TimeoutExpired, subprocess.CalledProcessError, OSError) as exc:
        code = "preparation_timeout" if isinstance(exc, subprocess.TimeoutExpired) else "dependency_unavailable"
        message = str(getattr(exc, "stderr", None) or exc).strip()
        ref = _write_dependency_diagnostic(root, code, message, {"profiles": normalized_ids})
        raise EnvironmentPreparationError(code, message, ref) from exc
    renv_lock = root / "renv.lock"
    pyproject_file = root / "pyproject.toml"
    req_bytes = req_path.read_bytes()
    key_material = json.dumps(
        {
            "domain": domain,
            "profile_file_sha256": _sha256_prefixed(req_bytes),
            "selected_profile_ids": list(normalized_ids),
            "resolved_binaries": resolved_binaries,
            "python_packages": sorted(py_pkgs.values()),
            "r_packages": sorted(r_pkgs.values()),
            "renv_lock_sha256": _sha256_prefixed(renv_lock.read_bytes()) if renv_lock.is_file() else None,
            "pyproject_sha256": _sha256_prefixed(pyproject_file.read_bytes()) if pyproject_file.is_file() else None,
        },
        sort_keys=True,
    ).encode("utf-8")
    profile_key = hashlib.sha256(key_material).hexdigest()[:16]

    env_dir = root / "artifacts" / "env"
    manifest_path = env_dir / f"env-{profile_key}.manifest.json"
    manifest_ref = _safe_rel_ref(manifest_path, root)

    if manifest_path.is_file():
        existing_bytes = manifest_path.read_bytes()
        return PreparedEnvironment(
            profile_key=profile_key,
            selected_profile_ids=normalized_ids,
            requirement_profile_path=req_path,
            manifest_path=manifest_path,
            manifest_ref=manifest_ref,
            manifest_sha256=_sha256_prefixed(existing_bytes),
            resolved_binaries=resolved_binaries,
            python_packages=tuple(sorted(py_pkgs.values())),
            r_packages=tuple(sorted(r_pkgs.values())),
            reused_cached_manifest=True,
        )

    binary_versions = {name: _probe_binary_version(bpath, max(0.001, min(5, deadline - time.monotonic())))
                       for name, bpath in sorted(resolved_binaries.items())}
    manifest_payload: dict[str, Any] = {
        "surface_kind": ENV_MANIFEST_SURFACE_KIND,
        "version": ENV_MANIFEST_VERSION,
        "owner": "MedAutoScience",
        "domain_id": str(doc.get("domain_id") or domain),
        "profile_key": profile_key,
        "selected_profile_ids": list(normalized_ids),
        "requirement_profile_sha256": _sha256_prefixed(req_bytes),
        "toolchains": {
            "python_executable": resolved_binaries.get("python3") or resolved_binaries.get("python") or sys.executable,
            "uv_available": bool(uv_bin),
            "renv_lock_present": renv_lock.is_file(),
            "resolved_binaries": resolved_binaries,
            "binary_versions": binary_versions,
        },
        "language_packages": {
            "python": sorted(py_pkgs.values()),
            "r": sorted(r_pkgs.values()),
        },
        "prepared_at": _utc_now_iso(),
    }
    manifest_sha = _atomic_write_json(manifest_path, manifest_payload)
    return PreparedEnvironment(
        profile_key=profile_key,
        selected_profile_ids=normalized_ids,
        requirement_profile_path=req_path,
        manifest_path=manifest_path,
        manifest_ref=manifest_ref,
        manifest_sha256=manifest_sha,
        resolved_binaries=resolved_binaries,
        python_packages=tuple(sorted(py_pkgs.values())),
        r_packages=tuple(sorted(r_pkgs.values())),
        reused_cached_manifest=False,
    )


def _validate_mount_specs(specs: Sequence[str], flag_name: str) -> tuple[str, ...]:
    if isinstance(specs, (str, bytes)):
        raise ValueError(f"{flag_name} must be a sequence of '<host>:<container>' strings.")
    validated: list[str] = []
    for raw in specs:
        if not isinstance(raw, str):
            raise ValueError(f"{flag_name} entries must be strings.")
        if not raw or not raw.strip():
            raise ValueError(f"{flag_name} entry must be non-empty.")
        if "\n" in raw or "\r" in raw or "\x00" in raw:
            raise ValueError(f"{flag_name} entry contains forbidden newline or NUL byte.")
        if ":" not in raw:
            raise ValueError(f"{flag_name} entry '{raw}' must use '<host>:<container>' format.")
        if ":/" in raw:
            host_part, dst_tail = raw.rsplit(":/", 1)
            container_part = "/" + dst_tail
        else:
            host_part, container_part = raw.rsplit(":", 1)
        if not host_part.strip() or not container_part.strip():
            raise ValueError(f"{flag_name} entry '{raw}' must have non-empty host and container segments.")
        validated.append(raw)
    return tuple(validated)


def _validate_cap_allow(cap_allow: Sequence[str]) -> tuple[str, ...]:
    if isinstance(cap_allow, (str, bytes)):
        raise ValueError("cap_allow must be a sequence of capability names, not a string.")
    validated: list[str] = []
    for raw in cap_allow:
        if not isinstance(raw, str):
            raise ValueError("cap_allow entries must be strings.")
        if not raw or not raw.strip():
            raise ValueError("cap_allow must not contain empty or whitespace-only entries.")
        if any(ch.isspace() or ch in {",", "\x00"} for ch in raw):
            raise ValueError(f"cap_allow entry contains invalid whitespace, comma, or NUL character: {raw!r}")
        validated.append(raw)
    return tuple(validated)


def _parse_cap_allow_cli(raw: str) -> tuple[str, ...]:
    if not raw or not raw.strip():
        raise ValueError("--cap-allow must not be empty or whitespace-only.")
    parts: list[str] = []
    for segment in raw.split(","):
        cleaned = segment.strip()
        if not cleaned:
            raise ValueError(f"--cap-allow contains empty or whitespace-only segment: {raw!r}")
        if any(ch.isspace() or ch == "\x00" for ch in cleaned):
            raise ValueError(f"--cap-allow capability contains invalid whitespace or NUL character: {cleaned!r}")
        parts.append(cleaned)
    return tuple(parts)


def validate_execution_options(
    *,
    execution_backend: str = "native",
    isolation_mode: str = "native",
    network_mode: str = "none",
    mount_ro: Sequence[str] = (),
    mount_rw: Sequence[str] = (),
    cap_allow: Sequence[str] = (),
    cap_max_requests: int | None = None,
) -> tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...], str]:
    validated_mount_ro = _validate_mount_specs(mount_ro, "mount_ro")
    validated_mount_rw = _validate_mount_specs(mount_rw, "mount_rw")
    validated_cap_allow = _validate_cap_allow(cap_allow)

    if execution_backend == "native" and isolation_mode != "native":
        raise ValueError("isolation_mode must be 'native' when execution_backend='native'.")
    if (validated_mount_ro or validated_mount_rw) and execution_backend != "sandbox":
        raise ValueError("mount_ro/mount_rw require execution_backend='sandbox'.")
    if validated_cap_allow and (execution_backend != "sandbox" or network_mode != "gateway-only"):
        raise ValueError("cap_allow requires execution_backend='sandbox' and network_mode='gateway-only'.")
    if cap_max_requests is not None:
        if not validated_cap_allow:
            raise ValueError("cap_max_requests requires cap_allow.")
        if isinstance(cap_max_requests, bool) or not isinstance(cap_max_requests, int) or not (1 <= cap_max_requests <= 10000):
            raise ValueError("cap_max_requests must be in 1..=10000.")

    effective_isolation = isolation_mode if (execution_backend != "sandbox" or isolation_mode != "native") else "sandbox"
    return validated_mount_ro, validated_mount_rw, validated_cap_allow, effective_isolation


def run_in_environment(
    command: Sequence[str],
    *,
    artifact_root: Path,
    requirement_profile: Path | None = None,
    requirement_profile_ids: Sequence[str] = (),
    profile: str | None = "analysis-display",
    domain: str = "mas",
    timeout_ms: int | None = None,
    prepare_timeout_ms: int = 600_000,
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
) -> dict[str, Any]:
    """Prepare/reuse a MAS environment and run `command` with provenance env bindings."""
    if not command:
        raise ValueError("run_in_environment requires a non-empty command sequence.")

    validated_mount_ro, validated_mount_rw, validated_cap_allow, effective_isolation = validate_execution_options(
        execution_backend=execution_backend,
        isolation_mode=isolation_mode,
        network_mode=network_mode,
        mount_ro=mount_ro,
        mount_rw=mount_rw,
        cap_allow=cap_allow,
        cap_max_requests=cap_max_requests,
    )

    root = artifact_root.resolve()
    prepared = prepare_environment(
        artifact_root=root,
        requirement_profile=requirement_profile,
        requirement_profile_ids=requirement_profile_ids,
        profile=profile,
        domain=domain,
        prepare_timeout_ms=prepare_timeout_ms,
    )

    execution_id = f"mas_env_exec_{uuid.uuid4().hex[:16]}"
    cmd_list = list(command)
    if execution_backend == "sandbox":
        cmd_list = [
            "opl-fleet",
            "run",
            "--isolation",
            effective_isolation,
            "--network",
            network_mode,
            *(["--profile", image_profile] if image_profile else []),
            *[arg for spec in validated_mount_ro for arg in ("--mount-ro", spec)],
            *[arg for spec in validated_mount_rw for arg in ("--mount-rw", spec)],
            *(["--cap-allow", ",".join(validated_cap_allow)] if validated_cap_allow else []),
            *(["--cap-max-requests", str(cap_max_requests)] if cap_max_requests is not None else []),
            "--",
            *cmd_list,
        ]
    elif cmd_list[0] in prepared.resolved_binaries:
        cmd_list[0] = prepared.resolved_binaries[cmd_list[0]]
    elif cmd_list[0] in {"python", "python3"}:
        cmd_list[0] = _resolve_binary(cmd_list[0], root) or sys.executable

    child_env = os.environ.copy()
    extra_path_dirs = [str(Path(b).parent) for b in prepared.resolved_binaries.values()]
    for prefix in ("/opt/homebrew/bin", "/Library/Frameworks/R.framework/Resources/bin"):
        if Path(prefix).is_dir() and prefix not in extra_path_dirs:
            extra_path_dirs.append(prefix)
    if extra_path_dirs:
        child_env["PATH"] = os.pathsep.join([*extra_path_dirs, child_env.get("PATH", "")])
    child_env["OPL_ENV_EXECUTION_ID"] = execution_id
    child_env["OPL_ENV_MANIFEST_REF"] = prepared.manifest_ref

    started_at = _utc_now_iso()
    timeout_sec = (timeout_ms / 1000.0) if (timeout_ms and timeout_ms > 0) else None
    timed_out = False
    try:
        proc = subprocess.run(
            cmd_list,
            cwd=str(root),
            env=child_env,
            capture_output=True,
            text=True,
            timeout=timeout_sec,
            check=False,
        )
        exit_code = int(proc.returncode)
        stdout_text = proc.stdout
        stderr_text = proc.stderr
    except subprocess.TimeoutExpired as exc:
        timed_out = True
        exit_code = 124
        stdout_text = (exc.stdout.decode("utf-8", errors="replace") if isinstance(exc.stdout, bytes) else exc.stdout) or ""
        stderr_text = (exc.stderr.decode("utf-8", errors="replace") if isinstance(exc.stderr, bytes) else exc.stderr) or ""
    except OSError as exc:
        exit_code, stdout_text, stderr_text = 127, "", str(exc)

    finished_at = _utc_now_iso()
    receipt_path = root / "artifacts" / "env" / "executions" / f"{execution_id}.receipt.json"
    receipt_ref = _safe_rel_ref(receipt_path, root)
    receipt_payload: dict[str, Any] = {
        "surface_kind": ENV_RECEIPT_SURFACE_KIND,
        "execution_id": execution_id,
        "manifest_ref": prepared.manifest_ref,
        "manifest_sha256": prepared.manifest_sha256,
        "selected_profile_ids": list(prepared.selected_profile_ids),
        "reused_cached_manifest": prepared.reused_cached_manifest,
        "execution_backend": execution_backend,
        "isolation_mode": effective_isolation,
        "network_mode": network_mode,
        "analysis_cache_hit": analysis_cache_hit,
        "panel_data_sha256": panel_data_sha256,
        "analysis_hash": analysis_hash,
        "cache_key": dict(cache_key) if cache_key is not None else None,
        "geometry_audit": dict(geometry_audit) if geometry_audit is not None else None,
        "failure_phase": None if exit_code == 0 else "command_execution",
        "timed_out": timed_out,
        "exit_code": exit_code,
        "started_at": started_at,
        "finished_at": finished_at,
    }
    _atomic_write_json(receipt_path, receipt_payload)
    return {
        **receipt_payload,
        "receipt_ref": receipt_ref,
        "stdout": stdout_text,
        "stderr": stderr_text,
    }


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python3 -m med_autoscience.env_runner")
    sub = parser.add_subparsers(dest="subcommand", required=True)

    for mode in ("prepare", "run"):
        p = sub.add_parser(mode)
        p.add_argument("--domain", default="mas")
        p.add_argument("--profile", default="analysis-display")
        p.add_argument("--requirement-profile", dest="requirement_profile", default=None)
        p.add_argument(
            "--requirement-profile-id",
            dest="requirement_profile_ids",
            action="append",
            default=[],
        )
        p.add_argument("--artifact-root", dest="artifact_root", default=".")
        p.add_argument("--prepare-timeout-ms", dest="prepare_timeout_ms", type=int, default=600_000)
        if mode == "prepare":
            p.add_argument("--apply", action="store_true", default=False)
            p.add_argument("--json", action="store_true", default=False)
        else:
            p.add_argument("--timeout-ms", dest="timeout_ms", type=int, default=None)
            p.add_argument("--backend", dest="execution_backend", default="native", choices=("native", "kernel", "sandbox", "fleet_burst"))
            p.add_argument("--isolation", dest="isolation_mode", default="native", choices=("native", "sandbox", "microvm"))
            p.add_argument("--network", dest="network_mode", default="none", choices=("none", "gateway-only", "full"))
            p.add_argument("--image-profile", dest="image_profile", default=None)
            p.add_argument("--mount-ro", dest="mount_ro", action="append", default=[])
            p.add_argument("--mount-rw", dest="mount_rw", action="append", default=[])
            p.add_argument("--cap-allow", dest="cap_allow", default=None)
            p.add_argument("--cap-max-requests", dest="cap_max_requests", type=int, default=None)
            p.add_argument("--json", action="store_true", default=False)
            p.add_argument("command", nargs=argparse.REMAINDER)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    artifact_root = Path(args.artifact_root).resolve()
    req_profile = Path(args.requirement_profile).resolve() if args.requirement_profile else None

    try:
        if args.subcommand == "prepare":
            prepared = prepare_environment(
                artifact_root=artifact_root,
                requirement_profile=req_profile,
                requirement_profile_ids=args.requirement_profile_ids,
                profile=args.profile,
                domain=args.domain,
                apply=args.apply,
                prepare_timeout_ms=args.prepare_timeout_ms,
            )
            summary = {
                "ok": True,
                "profile_key": prepared.profile_key,
                "selected_profile_ids": list(prepared.selected_profile_ids),
                "manifest_ref": prepared.manifest_ref,
                "manifest_sha256": prepared.manifest_sha256,
                "reused_cached_manifest": prepared.reused_cached_manifest,
            }
            sys.stdout.write(json.dumps(summary, ensure_ascii=False) + "\n")
            return 0

        cmd = list(args.command or [])
        if cmd and cmd[0] == "--":
            cmd = cmd[1:]
        if not cmd:
            sys.stderr.write("env_runner run requires `-- <command> [args...]`.\n")
            return 2

        parsed_cap_allow = _parse_cap_allow_cli(args.cap_allow) if args.cap_allow is not None else ()

        outcome = run_in_environment(
            cmd,
            artifact_root=artifact_root,
            requirement_profile=req_profile,
            requirement_profile_ids=args.requirement_profile_ids,
            profile=args.profile,
            domain=args.domain,
            timeout_ms=args.timeout_ms,
            prepare_timeout_ms=args.prepare_timeout_ms,
            execution_backend=args.execution_backend,
            isolation_mode=args.isolation_mode,
            network_mode=args.network_mode,
            image_profile=args.image_profile,
            mount_ro=args.mount_ro,
            mount_rw=args.mount_rw,
            cap_allow=parsed_cap_allow,
            cap_max_requests=args.cap_max_requests,
        )
        if args.json:
            sys.stdout.write(json.dumps(outcome, ensure_ascii=False) + "\n")
        else:
            if outcome["stdout"]:
                sys.stdout.write(outcome["stdout"])
            if outcome["stderr"]:
                sys.stderr.write(outcome["stderr"])
        return int(outcome["exit_code"])
    except ValueError as err:
        err_payload = {
            "ok": False,
            "failure_phase": "argument_validation",
            "code": "invalid_sandbox_arguments",
            "message": str(err),
        }
        sys.stderr.write(json.dumps(err_payload, ensure_ascii=False) + "\n")
        return 2
    except EnvironmentPreparationError as err:
        err_payload = {
            "ok": False,
            "failure_phase": "environment_preparation",
            "code": err.code,
            "message": str(err),
            "diagnostic_ref": err.diagnostic_ref,
        }
        sys.stderr.write(json.dumps(err_payload, ensure_ascii=False) + "\n")
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
