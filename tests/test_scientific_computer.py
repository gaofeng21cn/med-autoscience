"""End-to-end synthetic clinical cohort tests for Scientific Computer & Research Codemode."""

from __future__ import annotations

import csv
import json
from pathlib import Path
import time

import pytest

from med_autoscience import env_runner
from med_autoscience.research_codemode import (
    PhiRedactionError,
    assert_panel_data_deidentified,
    build_table1_summary,
    inspect_cohort,
    load_csv_rows_readonly,
    profile_missingness,
)
from med_autoscience.scientific_computer import (
    ScientificWorkspace,
    WarmPythonKernelPool,
    build_panel_data_v1,
    build_sandbox_command,
    execute_native_command,
    hash_file,
    hash_raw_inputs,
    run_analysis,
    run_display,
)


def _write_synthetic_cohort(raw_dir: Path, n_rows: int = 240, *, extra_value: float = 0.0) -> Path:
    raw_dir.mkdir(parents=True, exist_ok=True)
    csv_path = raw_dir / "synthetic_cohort.csv"
    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["arm", "age", "biomarker", "stage", "time_month", "event"])
        writer.writeheader()
        for i in range(n_rows):
            arm = "treatment" if i % 2 == 0 else "control"
            writer.writerow({
                "arm": arm,
                "age": "" if i % 30 == 0 else f"{52 + (i % 25) + extra_value:.1f}",
                "biomarker": f"{1.2 + (i % 10) * 0.3:.2f}",
                "stage": ["I", "II", "III", "IV"][i % 4],
                "time_month": f"{4 + (i % 36)}",
                "event": "1" if i % 3 == 0 else "0",
            })
    return csv_path


def _render_svg(panel: dict, figures_dir: Path, *, palette: str = "#185ca8", font_pt: float = 10.0) -> Path:
    svg_path = figures_dir / f"{panel['figure_id']}.svg"
    summary = panel["summary_stats"]
    svg_path.write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" width="518.4pt" height="360pt" viewBox="0 0 518.4 360">'
        f'<rect x="50" y="45" width="420" height="240" fill="#f7f9fc" stroke="{palette}" stroke-width="2"/>'
        f'<text id="fig_title" x="260" y="28" font-size="12" text-anchor="middle" fill="{palette}">'
        f'Synthetic Cohort n={summary["n_total"]}</text>'
        f'<text id="axis_x" x="260" y="330" font-size="{font_pt}" text-anchor="middle">Follow-up Months</text>'
        f'<text id="tick_0" x="90" y="302" font-size="{font_pt}" text-anchor="middle">0</text>'
        f'<text id="tick_1" x="260" y="302" font-size="{font_pt}" text-anchor="middle">18</text>'
        f'<text id="tick_2" x="430" y="302" font-size="{font_pt}" text-anchor="middle">36</text>'
        f"</svg>",
        encoding="utf-8",
    )
    return svg_path


def test_end_to_end_early_cutoff_cache_invalidation_and_receipt(tmp_path: Path) -> None:
    raw_dir = tmp_path / "raw"
    work_root = tmp_path / "work"
    script_path = tmp_path / "analyze_km.py"
    script_path.write_text("# synthetic cohort analysis v1\n", encoding="utf-8")
    _write_synthetic_cohort(raw_dir, n_rows=240)

    ws = ScientificWorkspace(raw_dir=raw_dir, work_root=work_root)
    profile_sha = "sha256:" + "1" * 64
    calls = {"analysis": 0}

    def analyzer(ro_raw: Path) -> dict:
        calls["analysis"] += 1
        rows = load_csv_rows_readonly(ro_raw, "synthetic_cohort.csv")
        tbl = build_table1_summary(
            rows,
            group_col="arm",
            numeric_cols=("age", "biomarker"),
            categorical_cols=("stage",),
            synthetic=True,
        )
        raw_sha = hash_raw_inputs(ro_raw)
        script_sha = hash_file(script_path)
        from med_autoscience.scientific_computer import compute_cache_key

        ck, ahash = compute_cache_key(raw_inputs_sha256=raw_sha, script_sha256=script_sha, profile_sha256=profile_sha)
        return build_panel_data_v1(
            analysis_hash=ahash,
            cache_key=ck,
            domain_id="medautoscience",
            figure_id="fig1_synthetic",
            panel_id="panel_a",
            template_id="kaplan_meier_grouped",
            script_ref=script_path.name,
            execution_backend="kernel",
            environment_manifest_ref=None,
            phi_status="synthetic",
            units={"time_month": "months"},
            series=[{"arm": "treatment", "mean_age": tbl["summary"]["numeric"]["age"]["treatment"]["mean"]}],
            tables={"table1": tbl["summary"]},
            summary_stats={"n_total": tbl["summary"]["n_total"]},
        )

    # First run: cold Analysis -> Display -> geometry_audit pass.
    a1 = run_analysis(workspace=ws, script_path=script_path, profile_sha256=profile_sha, analyzer=analyzer)
    assert a1["analysis_cache_hit"] is False
    assert calls["analysis"] == 1
    d1 = run_display(
        workspace=ws,
        analysis_hash=a1["analysis_hash"],
        expected_panel_sha256=a1["panel_data_sha256"],
        renderer=lambda panel, fig_dir, _fixes: _render_svg(panel, fig_dir, palette="#185ca8"),
        cache_key=a1["cache_key"],
        analysis_cache_hit=a1["analysis_cache_hit"],
        execution_backend="kernel",
    )
    assert d1["geometry_audit"]["status"] == "pass"
    assert d1["geometry_audit"]["authority"] is False
    receipt = json.loads(d1["receipt_path"].read_text(encoding="utf-8"))
    assert receipt["execution_backend"] == "kernel"
    assert receipt["analysis_cache_hit"] is False
    assert receipt["panel_data_sha256"] == a1["panel_data_sha256"]
    assert receipt["geometry_audit"]["status"] == "pass"
    assert receipt["geometry_audit"]["authority"] is False

    # Second run: only change palette in Display -> Early Cutoff hits cache, Analysis NOT rerun!
    a2 = run_analysis(workspace=ws, script_path=script_path, profile_sha256=profile_sha, analyzer=analyzer)
    assert a2["analysis_cache_hit"] is True
    assert a2["analysis_hash"] == a1["analysis_hash"]
    assert a2["panel_data_sha256"] == a1["panel_data_sha256"]
    assert calls["analysis"] == 1
    d2 = run_display(
        workspace=ws,
        analysis_hash=a2["analysis_hash"],
        expected_panel_sha256=a2["panel_data_sha256"],
        renderer=lambda panel, fig_dir, _fixes: _render_svg(panel, fig_dir, palette="#b3261e"),
        cache_key=a2["cache_key"],
        analysis_cache_hit=a2["analysis_cache_hit"],
        execution_backend="kernel",
    )
    assert "#b3261e" in d2["svg_path"].read_text(encoding="utf-8")
    assert d2["receipt"]["analysis_cache_hit"] is True
    assert d2["receipt"]["geometry_audit"]["status"] == "pass"

    # Third run: mutate raw data -> cache invalidated, new analysis_hash created, old dir kept!
    _write_synthetic_cohort(raw_dir, n_rows=240, extra_value=1.0)
    a3 = run_analysis(workspace=ws, script_path=script_path, profile_sha256=profile_sha, analyzer=analyzer)
    assert a3["analysis_cache_hit"] is False
    assert a3["analysis_hash"] != a1["analysis_hash"]
    assert calls["analysis"] == 2
    assert a1["panel_data_path"].is_file()


def test_readonly_raw_guard_and_phi_block(tmp_path: Path) -> None:
    raw_dir = tmp_path / "raw"
    _write_synthetic_cohort(raw_dir, n_rows=10)
    ws = ScientificWorkspace(raw_dir=raw_dir, work_root=tmp_path / "work")

    with pytest.raises(PermissionError):
        ws.assert_not_in_raw(raw_dir / "forbidden.txt")
    with pytest.raises(PermissionError):
        load_csv_rows_readonly(raw_dir, "../escape.csv")

    bad_panel = {
        "schema_version": "panel_data.v1",
        "phi_redaction": {"status": "verified_deidentified", "row_level_exposed": False},
        "series": [{"patient_id": "P-999", "contact": "secret.person@example.org"}],
        "tables": {},
        "summary_stats": {},
        "annotations": [],
        "units": {},
    }
    with pytest.raises(PhiRedactionError) as exc_info:
        assert_panel_data_deidentified(bad_panel)
    # Raw PHI must never be echoed into exception text.
    assert "secret.person@example.org" not in str(exc_info.value)
    assert "P-999" not in str(exc_info.value)


def test_sandbox_command_and_display_auto_repair(tmp_path: Path) -> None:
    raw_dir = tmp_path / "raw"
    work_root = tmp_path / "work"
    script_path = tmp_path / "analysis.py"
    script_path.write_text("# v1\n", encoding="utf-8")
    _write_synthetic_cohort(raw_dir, n_rows=40)
    ws = ScientificWorkspace(raw_dir=raw_dir, work_root=work_root)
    ahash = "sha256:" + "a" * 64

    ana_cmd = build_sandbox_command(stage_phase="analysis", workspace=ws, analysis_hash=ahash, command=["python3", "a.py"])
    disp_cmd = build_sandbox_command(stage_phase="display", workspace=ws, analysis_hash=ahash, command=["Rscript", "d.R"])
    assert "--isolation" in ana_cmd and "sandbox" in ana_cmd and "--network" in ana_cmd and "none" in ana_cmd
    assert any(":/data/raw" in tok for tok in ana_cmd)
    assert not any(":/data/raw" in tok for tok in disp_cmd)
    assert any(f":/work/derived/{ahash}" in tok for tok in disp_cmd)
    with pytest.raises(ValueError, match="network none"):
        build_sandbox_command(stage_phase="display", workspace=ws, analysis_hash=ahash, command=["Rscript", "d.R"], network_mode="gateway-only")

    # Bounded Display auto-repair loop fixes < 6pt font without re-running Analysis.
    from med_autoscience.scientific_computer import compute_cache_key

    profile_sha = "sha256:" + "2" * 64
    raw_sha = hash_raw_inputs(raw_dir)
    script_sha = hash_file(script_path)
    expected_ck, expected_ahash = compute_cache_key(
        raw_inputs_sha256=raw_sha, script_sha256=script_sha, profile_sha256=profile_sha
    )
    res = run_analysis(
        workspace=ws,
        script_path=script_path,
        profile_sha256=profile_sha,
        analyzer=lambda _ro: build_panel_data_v1(
            analysis_hash=expected_ahash,
            cache_key=expected_ck,
            domain_id="medautoscience",
            figure_id="fig_repair",
            panel_id="panel_a",
            template_id=None,
            script_ref="analysis.py",
            execution_backend="kernel",
            environment_manifest_ref=None,
            phi_status="synthetic",
            units={},
            series=[],
            tables={},
            summary_stats={"n_total": 40},
        ),
    )
    attempts = {"count": 0}

    def flaky_renderer(panel: dict, fig_dir: Path, fixes: list) -> Path:
        attempts["count"] += 1
        return _render_svg(panel, fig_dir, font_pt=4.5 if not fixes else 9.0)

    disp = run_display(
        workspace=ws,
        analysis_hash=res["analysis_hash"],
        expected_panel_sha256=res["panel_data_sha256"],
        renderer=flaky_renderer,
        max_auto_repair_rounds=2,
    )
    assert attempts["count"] == 2
    assert disp["geometry_audit"]["status"] == "pass"
    assert disp["geometry_audit"]["repair_loop_budget"]["round_index"] == 1


def test_warm_kernel_pool_isolation_and_idle_eviction() -> None:
    pool = WarmPythonKernelPool(idle_timeout_sec=0.15)
    try:
        r1 = pool.execute("secret_x = 42\nRESULT = secret_x + PAYLOAD['n']", payload={"n": 8})
        assert r1["ok"] is True and r1["result"] == 50
        # Next call must NOT see `secret_x` from task 1.
        r2 = pool.execute("RESULT = 'secret_x' in globals()")
        assert r2["ok"] is True and r2["result"] is False
        assert pool.start_count == 1
        time.sleep(0.22)
        assert pool.evict_if_idle() is True
        assert pool.eviction_count == 1
    finally:
        pool.close()


def test_research_codemode_bounds_and_suppression() -> None:
    rows = [
        {"patient_id": f"P{i}", "group": "A" if i < 2 else "B", "score": str(i * 1.5)}
        for i in range(120)
    ]
    cohort = inspect_cohort(rows, synthetic=False, min_cell_count=5)
    assert cohort["byte_length"] <= cohort["max_bytes"]
    assert "patient_id" in cohort["summary"]["suppressed_identifier_columns"]
    assert cohort["summary"]["columns"]["group"]["categories"]["A"] == "<5"
    assert cohort["summary"]["suppressed_cell_count"] >= 1

    miss = profile_missingness(rows)
    assert "patient_id" not in miss["summary"]["missingness"]
    assert miss["byte_length"] <= miss["max_bytes"]


def _make_stub_prepared(artifact_root: Path) -> env_runner.PreparedEnvironment:
    manifest_path = artifact_root / "artifacts" / "env" / "env-stub1234.manifest.json"
    return env_runner.PreparedEnvironment(
        profile_key="stub1234",
        selected_profile_ids=("analysis-display",),
        requirement_profile_path=artifact_root / "req.json",
        manifest_path=manifest_path,
        manifest_ref="artifacts/env/env-stub1234.manifest.json",
        manifest_sha256="sha256:" + "0" * 64,
        resolved_binaries={"python3": "/usr/bin/python3"},
        python_packages=(),
        r_packages=(),
        reused_cached_manifest=True,
    )


def test_env_runner_sandbox_mounts_and_capabilities_positive(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    captured: list[list[str]] = []

    monkeypatch.setattr(
        env_runner,
        "prepare_environment",
        lambda **kwargs: _make_stub_prepared(kwargs["artifact_root"]),
    )

    class _Proc:
        returncode = 0
        stdout = "ok\n"
        stderr = ""

    def _fake_run(cmd: list[str], **kwargs: object) -> _Proc:
        captured.append(list(cmd))
        return _Proc()

    monkeypatch.setattr(env_runner.subprocess, "run", _fake_run)

    raw_host = tmp_path / "raw"
    derived_host = tmp_path / "derived"
    res = env_runner.run_in_environment(
        ["python3", "analyze.py"],
        artifact_root=tmp_path,
        execution_backend="sandbox",
        network_mode="gateway-only",
        image_profile="opl-sci-biomed",
        mount_ro=[f"{raw_host}:/data/raw"],
        mount_rw=[f"{derived_host}:/work/derived/abc"],
        cap_allow=["llm.rp_local", "tts.zh"],
        cap_max_requests=12,
    )
    assert res["exit_code"] == 0
    assert res["isolation_mode"] == "sandbox"
    assert captured[-1] == [
        "opl-fleet",
        "run",
        "--isolation",
        "sandbox",
        "--network",
        "gateway-only",
        "--profile",
        "opl-sci-biomed",
        "--mount-ro",
        f"{raw_host}:/data/raw",
        "--mount-rw",
        f"{derived_host}:/work/derived/abc",
        "--cap-allow",
        "llm.rp_local,tts.zh",
        "--cap-max-requests",
        "12",
        "--",
        "python3",
        "analyze.py",
    ]
    receipt_on_disk = json.loads((tmp_path / res["receipt_ref"]).read_text(encoding="utf-8"))
    assert receipt_on_disk["isolation_mode"] == "sandbox"

    # Without explicit mounts, sandbox must NOT implicitly auto-mount artifact_root or raw/.
    res_no_mount = env_runner.run_in_environment(
        ["python3", "noop.py"],
        artifact_root=tmp_path,
        execution_backend="sandbox",
    )
    assert res_no_mount["isolation_mode"] == "sandbox"
    assert "--mount-ro" not in captured[-1]
    assert "--mount-rw" not in captured[-1]
    assert captured[-1] == [
        "opl-fleet",
        "run",
        "--isolation",
        "sandbox",
        "--network",
        "none",
        "--",
        "python3",
        "noop.py",
    ]

    # CLI `env_runner.main` forwards sandbox mounts, capabilities, and writes sandbox receipt.
    rc = env_runner.main([
        "run",
        "--artifact-root",
        str(tmp_path),
        "--backend",
        "sandbox",
        "--network",
        "gateway-only",
        "--image-profile",
        "opl-sci-biomed",
        "--mount-ro",
        f"{raw_host}:/data/raw",
        "--mount-rw",
        f"{derived_host}:/work/derived/abc",
        "--cap-allow",
        "tts.zh,llm.rp_local",
        "--cap-max-requests",
        "25",
        "--json",
        "--",
        "python3",
        "cli_step.py",
    ])
    assert rc == 0
    cli_out = json.loads(capsys.readouterr().out)
    assert cli_out["isolation_mode"] == "sandbox"
    assert captured[-1] == [
        "opl-fleet",
        "run",
        "--isolation",
        "sandbox",
        "--network",
        "gateway-only",
        "--profile",
        "opl-sci-biomed",
        "--mount-ro",
        f"{raw_host}:/data/raw",
        "--mount-rw",
        f"{derived_host}:/work/derived/abc",
        "--cap-allow",
        "tts.zh,llm.rp_local",
        "--cap-max-requests",
        "25",
        "--",
        "python3",
        "cli_step.py",
    ]


def test_env_runner_sandbox_validation_fail_closed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def _must_not_run(**kwargs: object) -> object:
        raise AssertionError("prepare_environment should not run on invalid arguments")

    monkeypatch.setattr(env_runner, "prepare_environment", _must_not_run)

    invalid_api_cases: list[dict[str, object]] = [
        {"execution_backend": "native", "isolation_mode": "microvm"},
        {"execution_backend": "native", "isolation_mode": "sandbox"},
        {"execution_backend": "native", "mount_ro": [f"{tmp_path}:/data/raw"]},
        {"execution_backend": "native", "mount_rw": [f"{tmp_path}:/work/out"]},
        {"execution_backend": "sandbox", "network_mode": "none", "cap_allow": ["tts.zh"]},
        {"execution_backend": "native", "network_mode": "gateway-only", "cap_allow": ["tts.zh"]},
        {"execution_backend": "sandbox", "network_mode": "gateway-only", "cap_max_requests": 5},
        {"execution_backend": "sandbox", "network_mode": "gateway-only", "cap_allow": ["tts.zh"], "cap_max_requests": 0},
        {"execution_backend": "sandbox", "network_mode": "gateway-only", "cap_allow": ["tts.zh"], "cap_max_requests": 10001},
        {"execution_backend": "sandbox", "mount_ro": [""]},
        {"execution_backend": "sandbox", "mount_ro": ["/no_colon"]},
        {"execution_backend": "sandbox", "mount_ro": [":/data/raw"]},
        {"execution_backend": "sandbox", "mount_rw": [f"{tmp_path}:"]},
        {"execution_backend": "sandbox", "mount_ro": [f"{tmp_path}\n:/data/raw"]},
        {"execution_backend": "sandbox", "mount_rw": [f"{tmp_path}:/work/out\x00"]},
        {"execution_backend": "sandbox", "network_mode": "gateway-only", "cap_allow": [""]},
        {"execution_backend": "sandbox", "network_mode": "gateway-only", "cap_allow": [" "]},
        {"execution_backend": "sandbox", "network_mode": "gateway-only", "cap_allow": ["a,b"]},
    ]
    for kwargs in invalid_api_cases:
        with pytest.raises(ValueError):
            env_runner.run_in_environment(["python3", "x.py"], artifact_root=tmp_path, **kwargs)  # type: ignore[arg-type]

    invalid_cli_cases = [
        ["run", "--artifact-root", str(tmp_path), "--backend", "native", "--isolation", "microvm", "--", "echo", "hi"],
        ["run", "--artifact-root", str(tmp_path), "--backend", "native", "--mount-ro", f"{tmp_path}:/data/raw", "--", "echo", "hi"],
        ["run", "--artifact-root", str(tmp_path), "--backend", "sandbox", "--network", "none", "--cap-allow", "tts.zh", "--", "echo", "hi"],
        ["run", "--artifact-root", str(tmp_path), "--backend", "sandbox", "--network", "gateway-only", "--cap-allow", "", "--", "echo", "hi"],
        ["run", "--artifact-root", str(tmp_path), "--backend", "sandbox", "--network", "gateway-only", "--cap-allow", "a,,b", "--", "echo", "hi"],
        ["run", "--artifact-root", str(tmp_path), "--backend", "sandbox", "--network", "gateway-only", "--cap-allow", "a, ,b", "--", "echo", "hi"],
        ["run", "--artifact-root", str(tmp_path), "--backend", "sandbox", "--network", "gateway-only", "--cap-max-requests", "5", "--", "echo", "hi"],
        ["run", "--artifact-root", str(tmp_path), "--backend", "sandbox", "--network", "gateway-only", "--cap-allow", "tts.zh", "--cap-max-requests", "0", "--", "echo", "hi"],
        ["run", "--artifact-root", str(tmp_path), "--backend", "sandbox", "--network", "gateway-only", "--cap-allow", "tts.zh", "--cap-max-requests", "10001", "--", "echo", "hi"],
    ]
    for argv in invalid_cli_cases:
        rc = env_runner.main(argv)
        assert rc == 2
        captured_io = capsys.readouterr()
        err_doc = json.loads(captured_io.err)
        assert err_doc["ok"] is False
        assert err_doc["failure_phase"] == "argument_validation"
        assert err_doc["code"] == "invalid_sandbox_arguments"


def test_execute_native_command_sandbox_forwarding(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: list[list[str]] = []

    monkeypatch.setattr(
        "med_autoscience.scientific_computer.shutil.which",
        lambda name: "/usr/local/bin/opl-fleet" if name == "opl-fleet" else None,
    )
    monkeypatch.setattr(
        env_runner,
        "prepare_environment",
        lambda **kwargs: _make_stub_prepared(kwargs["artifact_root"]),
    )

    class _Proc:
        returncode = 0
        stdout = "done\n"
        stderr = ""

    def _fake_run(cmd: list[str], **kwargs: object) -> _Proc:
        captured.append(list(cmd))
        return _Proc()

    monkeypatch.setattr(env_runner.subprocess, "run", _fake_run)

    raw_host = tmp_path / "raw"
    derived_host = tmp_path / "derived"
    out = execute_native_command(
        ["python3", "step.py"],
        artifact_root=tmp_path,
        execution_backend="sandbox",
        network_mode="gateway-only",
        image_profile="opl-sci-biomed",
        mount_ro=[f"{raw_host}:/data/raw"],
        mount_rw=[f"{derived_host}:/work/derived/abc"],
        cap_allow=["llm.rp_local"],
        cap_max_requests=8,
    )
    assert out["exit_code"] == 0
    assert out["isolation_mode"] == "sandbox"
    assert captured[-1] == [
        "opl-fleet",
        "run",
        "--isolation",
        "sandbox",
        "--network",
        "gateway-only",
        "--profile",
        "opl-sci-biomed",
        "--mount-ro",
        f"{raw_host}:/data/raw",
        "--mount-rw",
        f"{derived_host}:/work/derived/abc",
        "--cap-allow",
        "llm.rp_local",
        "--cap-max-requests",
        "8",
        "--",
        "python3",
        "step.py",
    ]

    monkeypatch.setattr("med_autoscience.scientific_computer.shutil.which", lambda _name: None)
    with pytest.raises(ValueError, match="mount_ro"):
        execute_native_command(
            ["python3", "step.py"],
            artifact_root=tmp_path,
            execution_backend="sandbox",
            mount_ro=("/bad",),
        )
    with pytest.raises(FileNotFoundError, match="opl-fleet"):
        execute_native_command(
            ["python3", "step.py"],
            artifact_root=tmp_path,
            execution_backend="sandbox",
        )


def test_build_sandbox_command_cap_allow_validation(tmp_path: Path) -> None:
    ws = ScientificWorkspace(raw_dir=tmp_path / "raw", work_root=tmp_path / "work")
    ahash = "sha256:" + "b" * 64

    cmd = build_sandbox_command(
        stage_phase="analysis",
        workspace=ws,
        analysis_hash=ahash,
        command=["python3", "a.py"],
        network_mode="gateway-only",
        cap_allow=["llm.rp_local", "tts.zh"],
        cap_max_requests=10,
    )
    assert "--cap-allow" in cmd
    assert cmd[cmd.index("--cap-allow") + 1] == "llm.rp_local,tts.zh"
    assert cmd[cmd.index("--cap-max-requests") + 1] == "10"

    with pytest.raises(ValueError, match="isolation_mode"):
        build_sandbox_command(
            stage_phase="analysis",
            workspace=ws,
            analysis_hash=ahash,
            command=["python3", "a.py"],
            isolation_mode="native",
        )
    with pytest.raises(ValueError, match="Display phase"):
        build_sandbox_command(
            stage_phase="display",
            workspace=ws,
            analysis_hash=ahash,
            command=["Rscript", "d.R"],
            network_mode="none",
            cap_allow=["tts.zh"],
        )
    with pytest.raises(ValueError, match="gateway-only"):
        build_sandbox_command(
            stage_phase="analysis",
            workspace=ws,
            analysis_hash=ahash,
            command=["python3", "a.py"],
            network_mode="none",
            cap_allow=["tts.zh"],
        )
    for bad_caps in ([""], [" "], ["a", " "], ["a,b"]):
        with pytest.raises(ValueError):
            build_sandbox_command(
                stage_phase="analysis",
                workspace=ws,
                analysis_hash=ahash,
                command=["python3", "a.py"],
                network_mode="gateway-only",
                cap_allow=bad_caps,
            )
    with pytest.raises(ValueError, match="cap_max_requests"):
        build_sandbox_command(
            stage_phase="analysis",
            workspace=ws,
            analysis_hash=ahash,
            command=["python3", "a.py"],
            network_mode="gateway-only",
            cap_max_requests=5,
        )
    for bad_max in (0, 10001):
        with pytest.raises(ValueError, match="1..=10000"):
            build_sandbox_command(
                stage_phase="analysis",
                workspace=ws,
                analysis_hash=ahash,
                command=["python3", "a.py"],
                network_mode="gateway-only",
                cap_allow=["tts.zh"],
                cap_max_requests=bad_max,
            )


def test_real_cohort_veteran_container_e2e_optional(tmp_path: Path) -> None:
    """Docker-gated real VA Lung Cancer cohort E2E (skips cleanly in CI without Docker/opt-in)."""
    import os
    import shutil
    import sys

    if os.environ.get("OPL_RUN_DOCKER_E2E") != "1":
        pytest.skip("Set OPL_RUN_DOCKER_E2E=1 to run container-backed real cohort E2E.")
    if shutil.which("docker") is None or shutil.which("opl-fleet") is None:
        pytest.skip("docker and opl-fleet are required for real cohort container E2E.")

    scripts_dir = Path(__file__).resolve().parents[1] / "scripts"
    if str(scripts_dir) not in sys.path:
        sys.path.insert(0, str(scripts_dir))
    import run_real_cohort_scientific_computer_e2e as e2e_mod

    biomed_image = os.environ.get("OPL_SCI_BIOMED_IMAGE", e2e_mod.DEFAULT_BIOMED_IMAGE)
    core_image = os.environ.get("OPL_SCI_CORE_IMAGE", e2e_mod.DEFAULT_CORE_IMAGE)
    summary = e2e_mod.run_e2e(
        output_root=tmp_path / "veteran_e2e",
        biomed_image=biomed_image,
        core_image=core_image,
        skip_gateway=not bool(os.environ.get("OPL_FLEET_GATEWAY_BRIDGE_URL")),
    )
    assert summary["stage2_display"]["status"] == "pass"
    assert summary["stage2_display"]["bbox_source"] == "svg_fontconfig"
    assert summary["stage2_display"]["confirmed_blank_pages"] == []
    assert summary["stage2_display"]["authority"] is False
    assert summary["stage3_early_cutoff"]["analysis_cache_hit"] is True
    assert summary["stage3_early_cutoff"]["panel_data_sha256_identical"] is True
