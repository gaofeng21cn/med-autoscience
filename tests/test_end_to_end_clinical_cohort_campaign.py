from __future__ import annotations

import csv
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker
import pytest
from referencing import Registry, Resource

from med_autoscience.env_runner import (
    ENV_DIAGNOSTIC_SURFACE_KIND,
    ENV_MANIFEST_SURFACE_KIND,
    ENV_RECEIPT_SURFACE_KIND,
    EnvironmentPreparationError,
    prepare_environment,
    run_in_environment,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
OPL_FRAMEWORK_ROOT = REPO_ROOT.parent / "one-person-lab"

# R survival 3.8-12, veteran, original row IDs. Per arm take
# rows[round(seq(1, length(rows), length.out=30))]. Scripted review fixture.
VA_LUNG_COHORT_ROWS: list[tuple[int, int, str, int, int, int, int, int, int]] = [
    (1, 1, "squamous", 72, 1, 60, 7, 69, 0),
    (3, 1, "squamous", 228, 1, 60, 3, 38, 0),
    (6, 1, "squamous", 10, 1, 20, 5, 49, 0),
    (8, 1, "squamous", 110, 1, 80, 29, 68, 0),
    (10, 1, "squamous", 100, 0, 70, 6, 70, 0),
    (13, 1, "squamous", 144, 1, 30, 4, 63, 0),
    (15, 1, "squamous", 11, 1, 70, 11, 48, 10),
    (17, 1, "smallcell", 384, 1, 60, 9, 42, 0),
    (20, 1, "smallcell", 13, 1, 60, 4, 56, 0),
    (22, 1, "smallcell", 97, 0, 60, 5, 67, 0),
    (24, 1, "smallcell", 59, 1, 30, 2, 65, 0),
    (27, 1, "smallcell", 151, 1, 50, 12, 69, 0),
    (29, 1, "smallcell", 56, 1, 80, 12, 43, 10),
    (31, 1, "smallcell", 18, 1, 20, 15, 42, 0),
    (34, 1, "smallcell", 31, 1, 75, 3, 65, 0),
    (36, 1, "smallcell", 287, 1, 60, 25, 66, 10),
    (39, 1, "smallcell", 122, 1, 80, 28, 53, 0),
    (41, 1, "smallcell", 54, 1, 70, 1, 67, 0),
    (43, 1, "smallcell", 63, 1, 50, 11, 48, 0),
    (46, 1, "adeno", 8, 1, 20, 19, 61, 10),
    (48, 1, "adeno", 35, 1, 40, 6, 62, 0),
    (50, 1, "adeno", 132, 1, 80, 5, 50, 0),
    (53, 1, "adeno", 3, 1, 30, 3, 43, 0),
    (55, 1, "large", 177, 1, 50, 16, 66, 10),
    (57, 1, "large", 216, 1, 50, 15, 52, 0),
    (60, 1, "large", 12, 1, 40, 12, 68, 10),
    (62, 1, "large", 200, 1, 80, 12, 41, 10),
    (64, 1, "large", 182, 0, 90, 2, 62, 0),
    (67, 1, "large", 103, 1, 80, 5, 38, 0),
    (69, 1, "large", 100, 1, 60, 13, 37, 10),
    (70, 2, "squamous", 999, 1, 90, 12, 54, 10),
    (72, 2, "squamous", 87, 0, 80, 3, 48, 0),
    (75, 2, "squamous", 991, 1, 70, 7, 50, 10),
    (77, 2, "squamous", 1, 1, 20, 21, 65, 10),
    (79, 2, "squamous", 389, 1, 90, 2, 62, 0),
    (82, 2, "squamous", 357, 1, 70, 13, 58, 0),
    (84, 2, "squamous", 201, 1, 80, 28, 52, 10),
    (86, 2, "squamous", 30, 1, 70, 11, 63, 0),
    (88, 2, "squamous", 283, 1, 90, 2, 51, 0),
    (91, 2, "smallcell", 103, 0, 70, 22, 36, 10),
    (93, 2, "smallcell", 13, 1, 30, 2, 62, 0),
    (95, 2, "smallcell", 2, 1, 40, 36, 44, 10),
    (98, 2, "smallcell", 24, 1, 60, 8, 49, 0),
    (100, 2, "smallcell", 8, 1, 80, 2, 68, 0),
    (102, 2, "smallcell", 61, 1, 70, 2, 71, 0),
    (105, 2, "smallcell", 80, 1, 50, 17, 71, 0),
    (107, 2, "smallcell", 29, 1, 40, 8, 67, 0),
    (109, 2, "adeno", 18, 1, 40, 5, 69, 10),
    (112, 2, "adeno", 51, 1, 60, 5, 62, 0),
    (114, 2, "adeno", 52, 1, 60, 3, 43, 0),
    (116, 2, "adeno", 8, 1, 50, 5, 66, 0),
    (119, 2, "adeno", 7, 1, 40, 4, 58, 0),
    (121, 2, "adeno", 186, 1, 90, 3, 60, 0),
    (123, 2, "adeno", 19, 1, 50, 10, 42, 0),
    (125, 2, "adeno", 80, 1, 40, 4, 63, 0),
    (128, 2, "large", 19, 1, 30, 4, 39, 10),
    (130, 2, "large", 15, 1, 30, 5, 63, 0),
    (132, 2, "large", 340, 1, 80, 10, 64, 10),
    (135, 2, "large", 231, 1, 70, 18, 67, 10),
    (137, 2, "large", 49, 1, 30, 3, 37, 0),
]


def _trajectory_validator() -> Draft202012Validator:
    schema_dir = REPO_ROOT / "contracts/schemas/v2"
    schemas = [
        json.loads(path.read_text(encoding="utf-8"))
        for path in schema_dir.glob("mas-*.schema.json")
    ]
    registry = Registry().with_resources(
        (schema["$id"], Resource.from_contents(schema)) for schema in schemas
    )
    schema = next(
        item
        for item in schemas
        if item["$id"].endswith("/mas-research-trajectory-snapshot-v2.schema.json")
    )
    return Draft202012Validator(schema, registry=registry, format_checker=FormatChecker())


def test_env_runner_from_uninstalled_study_directory(tmp_path: Path) -> None:
    profile = tmp_path / "study.json"
    profile.write_text(json.dumps({"profiles": [{"profile_id": "python",
        "runtime_binaries": ["python3"]}]}), encoding="utf-8")
    result = subprocess.run([
        sys.executable, str(REPO_ROOT / "src/med_autoscience/env_runner.py"), "run",
        "--requirement-profile", str(profile), "--requirement-profile-id", "python",
        "--", "python3", "-c", "import os; print(os.environ['OPL_ENV_MANIFEST_REF'])",
    ], cwd=tmp_path, env={k: v for k, v in os.environ.items() if k != "PYTHONPATH"},
       check=True, text=True, capture_output=True)
    assert result.stdout.strip() and (tmp_path / result.stdout.strip()).is_file()

    req_contract = json.loads(
        (REPO_ROOT / "contracts/runtime_environment_requirements.json").read_text(encoding="utf-8")
    )
    assert req_contract["ownership_boundary"]["runtime_environment_owner"] == "MedAutoScience"

    manifest = json.loads((REPO_ROOT / "agent/stages/manifest.json").read_text(encoding="utf-8"))
    review_stage = next(
        stage for stage in manifest["stages"] if stage["stage_id"] == "review_and_quality_gate"
    )
    assert review_stage["role"] == "reviewer"
    assert set(review_stage["review_write_domain"]) == {
        "reviews",
        "artifacts/review",
        "artifacts/closeout",
        "artifacts/research_trajectory",
    }


def test_mas_env_runner_prepares_caches_unions_profiles_and_isolates_failures(tmp_path: Path) -> None:
    profile_path = tmp_path / "study_env_profiles.json"
    profile_path.write_text(
        json.dumps(
            {
                "surface_kind": "opl_runtime_environment_requirement_profile",
                "version": "opl-runtime-environment-requirement-profile.v1",
                "domain_id": "medautoscience",
                "profile_id": "python-survival",
                "profiles": [
                    {
                        "profile_id": "python-survival",
                        "runtime_binaries": [{"name": "python3", "required": True}],
                        "language_packages": {"python": ["jsonschema>=4.0"], "r": []},
                    },
                    {
                        "profile_id": "svg-display",
                        "runtime_binaries": [{"name": "python3", "required": True}],
                        "language_packages": {"python": ["referencing>=0.30"], "r": []},
                    },
                    {
                        "profile_id": "conflicting-display",
                        "runtime_binaries": [{"name": "python3", "required": True}],
                        "language_packages": {"python": ["jsonschema==3.0.0"], "r": []},
                    },
                    {
                        "profile_id": "missing-binary",
                        "runtime_binaries": [{"name": "nonexistent_mas_binary_xyz", "required": True}],
                        "language_packages": {"python": [], "r": []},
                    },
                ],
            }
        ),
        encoding="utf-8",
    )

    first = prepare_environment(
        artifact_root=tmp_path,
        requirement_profile=profile_path,
        requirement_profile_ids=("python-survival", "svg-display"),
    )
    assert first.reused_cached_manifest is False
    assert first.selected_profile_ids == ("python-survival", "svg-display")
    manifest_doc = json.loads(first.manifest_path.read_text(encoding="utf-8"))
    assert manifest_doc["surface_kind"] == ENV_MANIFEST_SURFACE_KIND
    assert manifest_doc["language_packages"]["python"] == ["jsonschema>=4.0", "referencing>=0.30"]

    second = prepare_environment(
        artifact_root=tmp_path,
        requirement_profile=profile_path,
        requirement_profile_ids=("python-survival", "svg-display"),
    )
    assert second.reused_cached_manifest is True
    assert second.manifest_sha256 == first.manifest_sha256

    probe_script = tmp_path / "probe_env.py"
    probe_script.write_text(
        "import json, os\n"
        "print(json.dumps({'exec_id': os.environ.get('OPL_ENV_EXECUTION_ID'), 'manifest_ref': os.environ.get('OPL_ENV_MANIFEST_REF')}))\n",
        encoding="utf-8",
    )
    run_res = run_in_environment(
        ["python3", str(probe_script)],
        artifact_root=tmp_path,
        requirement_profile=profile_path,
        requirement_profile_ids=("python-survival", "svg-display"),
    )
    assert run_res["exit_code"] == 0
    assert run_res["failure_phase"] is None
    assert run_res["surface_kind"] == ENV_RECEIPT_SURFACE_KIND
    emitted = json.loads(run_res["stdout"].strip())
    assert emitted["exec_id"] == run_res["execution_id"]
    assert emitted["manifest_ref"] == first.manifest_ref

    with pytest.raises(EnvironmentPreparationError) as conflict_exc:
        prepare_environment(
            artifact_root=tmp_path,
            requirement_profile=profile_path,
            requirement_profile_ids=("python-survival", "conflicting-display"),
        )
    assert conflict_exc.value.code == "conflicting_package_requirements"
    assert conflict_exc.value.diagnostic_ref is not None
    diag_doc = json.loads((tmp_path / conflict_exc.value.diagnostic_ref).read_text(encoding="utf-8"))
    assert diag_doc["surface_kind"] == ENV_DIAGNOSTIC_SURFACE_KIND

    with pytest.raises(EnvironmentPreparationError) as missing_bin_exc:
        prepare_environment(
            artifact_root=tmp_path,
            requirement_profile=profile_path,
            requirement_profile_ids=("missing-binary",),
        )
    assert missing_bin_exc.value.code == "missing_runtime_binary"


@pytest.mark.skipif(
    not OPL_FRAMEWORK_ROOT.is_dir() or shutil.which("node") is None,
    reason="Requires sibling one-person-lab framework checkout and Node.js runtime",
)
def test_public_cohort_campaign_with_scripted_review_and_runway_route_back(
    tmp_path: Path,
) -> None:
    study_ws = tmp_path / "va_lung_study_workspace"
    (study_ws / "data").mkdir(parents=True, exist_ok=True)
    cohort_csv = study_ws / "data" / "va_lung_cancer_cohort.csv"
    with cohort_csv.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            [
                "patient_id",
                "trt",
                "celltype",
                "time_days",
                "status",
                "karno",
                "diagtime_months",
                "age",
                "prior_therapy",
            ]
        )
        writer.writerows(VA_LUNG_COHORT_ROWS)

    # Python stage-worker invoked by the OPL Runway executor for each MAS StageRun.
    # Performs real clinical statistics via `med_autoscience.env_runner`, SVG figure rendering,
    # manuscript authoring, independent statistical audit + route_back, reanalysis, and handoff.
    stage_worker = tmp_path / "mas_clinical_stage_worker.py"
    stage_worker.write_text(
        r"""from __future__ import annotations
import csv
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import sys

ws = Path(sys.argv[1]).resolve()
stage_id = sys.argv[2]
role = sys.argv[3]
prompt_file = Path(sys.argv[4])
prompt_text = prompt_file.read_text(encoding="utf-8")
mas_src = sys.argv[5]


def sha256_file(p: Path) -> str:
    return "sha256:" + hashlib.sha256(p.read_bytes()).hexdigest()


def make_narrative(latest_finding: str, evidence_judgment: str, route_adjustment: str, next_step: str) -> dict:
    return {
        "surface_kind": "mas_medical_research_narrative",
        "version": "mas-medical-narrative.v1",
        "audience": "clinical_and_scientific_readers",
        "style": "medical_manuscript",
        "language": "zh-CN",
        "title": "退伍军人肺癌试验方案与生存结局的体能状态混杂校正研究",
        "research_question": "在晚期不可切除肺癌队列中，校正基线卡氏体能评分与年龄后，试验化疗方案是否改善患者生存时间？",
        "current_hypothesis": "基线卡氏体能评分是主要预后决定因素，单变量粗比较会受组间基线体能分布影响。",
        "validation_method": "采用泊松指数比例风险回归与牛顿迭代最大似然估计对比粗效应与多变量校正风险比。",
        "main_findings": latest_finding,
        "evidence_judgment": evidence_judgment,
        "route_adjustment": route_adjustment,
        "next_research_step": next_step,
        "limitations": ["样本量为六十例公开基准队列，组织学亚型分层功效有限。"],
        "sources_and_basis": ["基于退伍军人肺癌临床试验公开队列数据进行可复现生存建模。"],
    }


def write_trajectory(revision: int, status: str, latest_finding: str, evidence_judgment: str, route_adjustment: str, next_step: str, nodes: list[dict], edges: list[dict], focus_id: str, branch_nodes: list[str]) -> None:
    traj_dir = ws / "artifacts" / "research_trajectory"
    traj_dir.mkdir(parents=True, exist_ok=True)
    primary_hyp = "试验化疗方案相较标准方案的总生存风险比受基线卡氏体能评分混杂影响，需在多变量比例风险框架下评估真实治疗效应。"
    narrative = make_narrative(latest_finding, evidence_judgment, route_adjustment, next_step)
    enriched_nodes = [{**n, "details": narrative} for n in nodes]
    snapshot = {
        "surface_kind": "mas_research_trajectory_snapshot",
        "version": "mas-research-trajectory-snapshot.v2",
        "study_id": "va-lung-karno-2026",
        "study_ref": {"kind": "mas_study", "ref": "mas-study:va-lung-karno-2026"},
        "revision": revision,
        "status": status,
        "summary": {
            "primary_hypothesis": primary_hyp,
            "latest_finding": latest_finding,
            "current_judgment": evidence_judgment,
            "next_research_step": next_step,
            "updated_at": "2026-12-12T00:10:00Z",
        },
        "current_focus": {
            "node_id": focus_id,
            "primary_hypothesis": primary_hyp,
        },
        "active_branch": {
            "branch_id": "primary-survival-branch",
            "label": "生存分析主路线",
        },
        "current_focus_node_refs": [focus_id],
        "active_branch_node_refs": branch_nodes,
        "nodes": enriched_nodes,
        "edges": edges,
        "medical_narrative": narrative,
        "source_refs": [{"kind": "study_protocol", "ref": "mas-study:va-lung-karno-2026/protocol"}],
        "conditions": [],
    }
    (traj_dir / "snapshot.json").write_text(json.dumps(snapshot, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    md = "\n".join([
        "# 退伍军人肺癌队列研究演进轨迹",
        "",
        "## 研究问题",
        narrative["research_question"],
        "",
        "## 当前假设",
        primary_hyp,
        "",
        "## 验证方法",
        narrative["validation_method"],
        "",
        "## 主要发现",
        latest_finding,
        "",
        "## 证据判断",
        evidence_judgment,
        "",
        "## 路线调整",
        route_adjustment,
        "",
        "## 下一步研究",
        next_step,
        "",
        "## 局限性",
        narrative["limitations"][0],
        "",
        "## 来源与依据",
        narrative["sources_and_basis"][0],
        "",
    ])
    (traj_dir / "TRAJECTORY.md").write_text(md, encoding="utf-8")


if stage_id == "direction_and_route_selection":
    out = ws / "artifacts" / "direction"
    out.mkdir(parents=True, exist_ok=True)
    (out / "study_charter.json").write_text(
        json.dumps(
            {
                "study_id": "va-lung-karno-2026",
                "primary_endpoint": "overall_survival_days",
                "exposure": "test_regimen_vs_standard",
                "prespecified_confounders": ["karno", "age", "prior_therapy"],
            },
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )
    write_trajectory(
        revision=1,
        status="active",
        latest_finding="已完成研究问题界定，预设基线卡氏体能评分与年龄为关键混杂变量。",
        evidence_judgment="立项方向成立，进入基线冻结与队列核查。",
        route_adjustment="按标准六阶段主路线启动基线与证据准备。",
        next_step="冻结六十例肺癌队列基线特征并核查组间协变量平衡性。",
        nodes=[
            {
                "id": "n-direction",
                "kind": "hypothesis",
                "branch_id": "primary-survival-branch",
                "status": "proposed",
                "label": "立项与混杂假设界定",
                "summary": "确立总生存主终点与卡氏体能评分混杂控制策略。",
                "occurred_at": "2026-12-12T00:00:00Z",
                "source_refs": [{"kind": "study_protocol", "ref": "mas-study:va-lung-karno-2026/protocol"}],
            }
        ],
        edges=[],
        focus_id="n-direction",
        branch_nodes=["n-direction"],
    )

elif stage_id == "baseline_and_evidence_setup":
    rows = list(csv.DictReader((ws / "data" / "va_lung_cancer_cohort.csv").open(encoding="utf-8")))
    std = [r for r in rows if int(r["trt"]) == 1]
    tst = [r for r in rows if int(r["trt"]) == 2]
    mean_karno_std = sum(float(r["karno"]) for r in std) / len(std)
    mean_karno_tst = sum(float(r["karno"]) for r in tst) / len(tst)
    mean_age_std = sum(float(r["age"]) for r in std) / len(std)
    mean_age_tst = sum(float(r["age"]) for r in tst) / len(tst)

    tables_dir = ws / "tables"
    tables_dir.mkdir(parents=True, exist_ok=True)
    with (tables_dir / "table1_baseline.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["characteristic", "standard_arm_n30", "test_arm_n30", "abs_diff"])
        w.writerow(["mean_karno_score", f"{mean_karno_std:.2f}", f"{mean_karno_tst:.2f}", f"{abs(mean_karno_std - mean_karno_tst):.2f}"])
        w.writerow(["mean_age_years", f"{mean_age_std:.2f}", f"{mean_age_tst:.2f}", f"{abs(mean_age_std - mean_age_tst):.2f}"])

    base_dir = ws / "artifacts" / "baseline"
    base_dir.mkdir(parents=True, exist_ok=True)
    (base_dir / "cohort_freeze.json").write_text(
        json.dumps(
            {
                "n_total": len(rows),
                "n_standard": len(std),
                "n_test": len(tst),
                "dataset_sha256": sha256_file(ws / "data" / "va_lung_cancer_cohort.csv"),
                "mean_karno_standard": round(mean_karno_std, 2),
                "mean_karno_test": round(mean_karno_tst, 2),
                "karno_imbalance_detected": abs(mean_karno_std - mean_karno_tst) >= 2.0,
            },
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )

elif stage_id == "bounded_analysis_campaign":
    is_rework = "Active route-back repair instructions" in prompt_text
    env_profile = ws / "artifacts" / "baseline" / "analysis_env_profile.json"
    env_profile.parent.mkdir(parents=True, exist_ok=True)
    env_profile.write_text(
        json.dumps(
            {
                "surface_kind": "opl_runtime_environment_requirement_profile",
                "version": "opl-runtime-environment-requirement-profile.v1",
                "domain_id": "medautoscience",
                "profile_id": "python-clinical-stats",
                "profiles": [
                    {
                        "profile_id": "python-clinical-stats",
                        "runtime_binaries": [{"name": "python3", "required": True}],
                        "language_packages": {"python": [], "r": []},
                    }
                ],
            },
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )

    analysis_script = ws / "artifacts" / "analysis" / "run_survival_model.py"
    analysis_script.parent.mkdir(parents=True, exist_ok=True)
    analysis_script.write_text(
        '''import csv, json, math, os, sys
from pathlib import Path

ws = Path(sys.argv[1])
adjust_confounders = sys.argv[2] == "adjusted"
rows = list(csv.DictReader((ws / "data" / "va_lung_cancer_cohort.csv").open(encoding="utf-8")))

# Crude person-time hazard ratio
ev_std = sum(int(r["status"]) for r in rows if int(r["trt"]) == 1)
pt_std = sum(max(float(r["time_days"]), 0.5) for r in rows if int(r["trt"]) == 1)
ev_tst = sum(int(r["status"]) for r in rows if int(r["trt"]) == 2)
pt_tst = sum(max(float(r["time_days"]), 0.5) for r in rows if int(r["trt"]) == 2)
crude_hr = (ev_tst / pt_tst) / (ev_std / pt_std)
crude_se = math.sqrt(1.0 / ev_tst + 1.0 / ev_std)
crude_ci = [math.exp(math.log(crude_hr) - 1.96 * crude_se), math.exp(math.log(crude_hr) + 1.96 * crude_se)]

# Fit multivariable exponential proportional-hazards GLM via Newton-Raphson when adjusted
# log(E[status]) = log(time_days) + b0 + b_trt * I(trt==2) + b_karno * ((karno-60)/10) + b_age * ((age-60)/10) + b_prior * (prior/10)
if adjust_confounders:
    X = []
    y = []
    offset = []
    for r in rows:
        X.append([
            1.0,
            1.0 if int(r["trt"]) == 2 else 0.0,
            (float(r["karno"]) - 60.0) / 10.0,
            (float(r["age"]) - 60.0) / 10.0,
            float(r["prior_therapy"]) / 10.0,
        ])
        y.append(float(r["status"]))
        offset.append(math.log(max(float(r["time_days"]), 0.5)))

    p = 5
    beta = [-5.0, 0.0, 0.0, 0.0, 0.0]
    def solve_linear(A, b):
        n = len(b)
        M = [row[:] + [b[i]] for i, row in enumerate(A)]
        for col in range(n):
            piv = max(range(col, n), key=lambda r: abs(M[r][col]))
            M[col], M[piv] = M[piv], M[col]
            div = M[col][col]
            for j in range(col, n + 1):
                M[col][j] /= div
            for r in range(n):
                if r != col:
                    factor = M[r][col]
                    for j in range(col, n + 1):
                        M[r][j] -= factor * M[col][j]
        return [M[i][n] for i in range(n)]

    info = [[0.0] * p for _ in range(p)]
    for _ in range(30):
        grad = [0.0] * p
        info = [[0.0] * p for _ in range(p)]
        for xi, yi, off in zip(X, y, offset):
            eta = off + sum(bj * xj for bj, xj in zip(beta, xi))
            mu = math.exp(min(max(eta, -20.0), 20.0))
            diff = yi - mu
            for j in range(p):
                grad[j] += diff * xi[j]
                for k in range(p):
                    info[j][k] += mu * xi[j] * xi[k]
        step = solve_linear(info, grad)
        beta = [bj + sj for bj, sj in zip(beta, step)]
        if max(abs(s) for s in step) < 1e-9:
            break

    # Invert Fisher information for standard errors
    cov_cols = []
    for col in range(p):
        e = [1.0 if i == col else 0.0 for i in range(p)]
        cov_cols.append(solve_linear(info, e))
    se = [math.sqrt(max(cov_cols[i][i], 1e-12)) for i in range(p)]

    def erfc_p(z):
        return math.erfc(abs(z) / math.sqrt(2.0))

    adj_hr = math.exp(beta[1])
    adj_ci = [math.exp(beta[1] - 1.96 * se[1]), math.exp(beta[1] + 1.96 * se[1])]
    adj_p = erfc_p(beta[1] / se[1])
    karno_hr_per10 = math.exp(beta[2])
    karno_ci = [math.exp(beta[2] - 1.96 * se[2]), math.exp(beta[2] + 1.96 * se[2])]
    karno_p = erfc_p(beta[2] / se[2])
else:
    adj_hr = None
    adj_ci = None
    adj_p = None
    karno_hr_per10 = None
    karno_ci = None
    karno_p = None

result = {
    "model_generation": 2 if adjust_confounders else 1,
    "adjusted_for_karnofsky": adjust_confounders,
    "n_patients": len(rows),
    "n_events": ev_std + ev_tst,
    "crude_treatment_hr": round(crude_hr, 3),
    "crude_treatment_ci95": [round(crude_ci[0], 3), round(crude_ci[1], 3)],
    "adjusted_treatment_hr": round(adj_hr, 3) if adj_hr is not None else None,
    "adjusted_treatment_ci95": [round(adj_ci[0], 3), round(adj_ci[1], 3)] if adj_ci is not None else None,
    "adjusted_treatment_p": round(adj_p, 4) if adj_p is not None else None,
    "karnofsky_per_10pt_hr": round(karno_hr_per10, 3) if karno_hr_per10 is not None else None,
    "karnofsky_per_10pt_ci95": [round(karno_ci[0], 3), round(karno_ci[1], 3)] if karno_ci is not None else None,
    "karnofsky_per_10pt_p": karno_p,
    "env_execution_id": os.environ.get("OPL_ENV_EXECUTION_ID"),
    "env_manifest_ref": os.environ.get("OPL_ENV_MANIFEST_REF"),
}
(ws / "artifacts" / "analysis" / "survival_analysis.json").write_text(
    json.dumps(result, indent=2), encoding="utf-8"
)

# Generate publication SVG forest/survival plot
fig_dir = ws / "figures"
fig_dir.mkdir(parents=True, exist_ok=True)
subtitle = (
    f"Gen 2 Multivariable Adjusted HR={result['adjusted_treatment_hr']:.3f}; Karnofsky/10pt HR={result['karnofsky_per_10pt_hr']:.3f}"
    if adjust_confounders
    else f"Gen 1 Unadjusted Crude HR={result['crude_treatment_hr']:.3f} (Unadjusted for Karnofsky)"
)
adj_line = (
    f"  <text x='24' y='168' font-family='Helvetica, Arial, sans-serif' font-size='13' fill='#102a43'>"
    f"Adjusted Treatment HR: {result['adjusted_treatment_hr']:.3f} "
    f"({result['adjusted_treatment_ci95'][0]:.3f}-{result['adjusted_treatment_ci95'][1]:.3f}), "
    f"Karnofsky HR={result['karnofsky_per_10pt_hr']:.3f}</text>"
    if adjust_confounders
    else ""
)
svg = "\\\n".join([
    "<svg xmlns='http://www.w3.org/2000/svg' width='680' height='240' viewBox='0 0 680 240'>",
    "  <rect width='680' height='240' fill='#ffffff'/>",
    "  <text x='24' y='36' font-family='Helvetica, Arial, sans-serif' font-size='16' font-weight='bold' fill='#102a43'>VA Lung Cancer Cohort Survival Hazard Ratio Forest Summary</text>",
    f"  <text x='24' y='60' font-family='Helvetica, Arial, sans-serif' font-size='13' fill='#334e68'>{subtitle}</text>",
    "  <line x1='340' y1='85' x2='340' y2='205' stroke='#829ab1' stroke-dasharray='4,4'/>",
    f"  <text x='24' y='120' font-family='Helvetica, Arial, sans-serif' font-size='13' fill='#102a43'>Crude Treatment HR: {result['crude_treatment_hr']:.3f} ({result['crude_treatment_ci95'][0]:.3f}-{result['crude_treatment_ci95'][1]:.3f})</text>",
    f"  <circle cx='{int(340 + math.log(result['crude_treatment_hr']) * 90)}' cy='116' r='5' fill='#1f7a8c'/>",
    adj_line,
    "</svg>",
    "",
])
(fig_dir / "fig1_survival_forest.svg").write_text(svg, encoding="utf-8")
''',
        encoding="utf-8",
    )

    child_env = os.environ.copy()
    child_env.pop("PYTHONPATH", None)
    proc = subprocess.run(
        [
            sys.executable,
            str(Path(mas_src) / "med_autoscience" / "env_runner.py"),
            "run",
            "--domain",
            "mas",
            "--requirement-profile",
            str(env_profile),
            "--requirement-profile-id",
            "python-clinical-stats",
            "--artifact-root",
            str(ws),
            "--",
            "python3",
            str(analysis_script),
            str(ws),
            "adjusted" if is_rework else "crude",
        ],
        env=child_env,
        capture_output=True,
        text=True,
        check=True,
    )

elif stage_id == "manuscript_authoring":
    stats = json.loads((ws / "artifacts" / "analysis" / "survival_analysis.json").read_text(encoding="utf-8"))
    ms_dir = ws / "manuscript"
    ms_dir.mkdir(parents=True, exist_ok=True)
    if not stats["adjusted_for_karnofsky"]:
        draft = (
            "# Chemotherapy Regimen and Survival in Advanced Lung Cancer (Draft v1)\n\n"
            "## Results\n"
            f"Across {stats['n_patients']} patients ({stats['n_events']} deaths), "
            f"the crude treatment hazard ratio was {stats['crude_treatment_hr']:.3f} "
            f"(95% CI {stats['crude_treatment_ci95'][0]:.3f} to {stats['crude_treatment_ci95'][1]:.3f}).\n"
            "See Figure 1 (`figures/fig1_survival_forest.svg`) and Table 1 (`tables/table1_baseline.csv`).\n"
        )
    else:
        draft = (
            "# Chemotherapy Regimen and Survival in Advanced Lung Cancer (Revised Draft v2)\n\n"
            "## Methods\n"
            "We fitted a multivariable proportional-hazards model adjusting for baseline Karnofsky performance score, age, and prior therapy.\n\n"
            "## Results\n"
            f"Across {stats['n_patients']} patients ({stats['n_events']} deaths), the crude treatment HR was "
            f"{stats['crude_treatment_hr']:.3f} (95% CI {stats['crude_treatment_ci95'][0]:.3f}-{stats['crude_treatment_ci95'][1]:.3f}). "
            f"After multivariable adjustment for Karnofsky score, age, and prior therapy, the adjusted treatment HR was "
            f"{stats['adjusted_treatment_hr']:.3f} (95% CI {stats['adjusted_treatment_ci95'][0]:.3f}-{stats['adjusted_treatment_ci95'][1]:.3f}, "
            f"p={stats['adjusted_treatment_p']:.4f}). Higher Karnofsky scores were associated with lower mortality hazard per 10 points "
            f"(HR {stats['karnofsky_per_10pt_hr']:.3f}, 95% CI {stats['karnofsky_per_10pt_ci95'][0]:.3f}-{stats['karnofsky_per_10pt_ci95'][1]:.3f}, "
            f"p={stats['karnofsky_per_10pt_p']:.3g}).\n\n"
            "## Limitations\n"
            "This 60-patient cohort has bounded statistical power for histological subtype interactions.\n"
        )
    (ms_dir / "manuscript.md").write_text(draft, encoding="utf-8")

elif stage_id == "review_and_quality_gate":
    assert role == "reviewer", f"Expected reviewer role, got {role}"
    stats = json.loads((ws / "artifacts" / "analysis" / "survival_analysis.json").read_text(encoding="utf-8"))
    freeze = json.loads((ws / "artifacts" / "baseline" / "cohort_freeze.json").read_text(encoding="utf-8"))
    manuscript_text = (ws / "manuscript" / "manuscript.md").read_text(encoding="utf-8")
    svg_text = (ws / "figures" / "fig1_survival_forest.svg").read_text(encoding="utf-8")

    rev_dir = ws / "reviews"
    closeout_dir = ws / "artifacts" / "closeout"
    rev_dir.mkdir(parents=True, exist_ok=True)
    closeout_dir.mkdir(parents=True, exist_ok=True)

    if not stats["adjusted_for_karnofsky"]:
        packet = {
            "surface_kind": "mas_independent_review_packet",
            "round": 1,
            "verdict": "route_back",
            "findings": [
                {
                    "finding_id": "STAT-001",
                    "severity": "high",
                    "owner_stage_id": "bounded_analysis_campaign",
                    "summary": "Study charter prespecified Karnofsky score and age adjustment, and baseline freeze shows imbalanced Karnofsky scores, but survival_analysis.json only fitted an unadjusted crude model.",
                }
            ],
            "reviewed_hashes": {
                "manuscript/manuscript.md": sha256_file(ws / "manuscript" / "manuscript.md"),
                "artifacts/analysis/survival_analysis.json": sha256_file(ws / "artifacts" / "analysis" / "survival_analysis.json"),
                "figures/fig1_survival_forest.svg": sha256_file(ws / "figures" / "fig1_survival_forest.svg"),
            },
        }
        (rev_dir / "independent_review_packet.json").write_text(json.dumps(packet, indent=2) + "\n", encoding="utf-8")

        write_trajectory(
            revision=2,
            status="route_reconsideration",
            latest_finding="独立统计评审发现首轮生存分析未校正基线卡氏体能评分混杂，单变量估计不足以支撑疗效结论。",
            evidence_judgment="现有结果不足以排除基线体能状态混杂，需退回分析阶段补充多变量比例风险模型。",
            route_adjustment="从独立评审阶段主动退修至有界分析阶段，重跑多变量模型并同步更新图一与全文。",
            next_step="执行校正卡氏评分、年龄与既往治疗的多变量比例风险回归并刷新手稿。",
            nodes=[
                {
                    "id": "n-direction",
                    "kind": "hypothesis",
                    "branch_id": "primary-survival-branch",
                    "status": "superseded",
                    "label": "立项与混杂假设界定",
                    "summary": "确立总生存主终点与卡氏体能评分混杂控制策略。",
                    "occurred_at": "2026-12-12T00:00:00Z",
                    "source_refs": [{"kind": "study_protocol", "ref": "mas-study:va-lung-karno-2026/protocol"}],
                },
                {
                    "id": "n-unadjusted-attempt",
                    "kind": "finding",
                    "branch_id": "unadjusted-crude-branch",
                    "status": "inconclusive",
                    "label": "首轮未校正粗生存比较",
                    "summary": "仅报告粗风险比，未控制基线卡氏体能评分混杂。",
                    "occurred_at": "2026-12-12T00:05:00Z",
                    "source_refs": [{"kind": "primary_analysis_result", "ref": "mas-study:va-lung-karno-2026/crude"}],
                },
                {
                    "id": "n-adjusted-plan",
                    "kind": "hypothesis",
                    "branch_id": "primary-survival-branch",
                    "status": "refined",
                    "label": "退修补充多变量比例风险回归",
                    "summary": "独立评审触发主动退回分析阶段校正体能评分与年龄。",
                    "occurred_at": "2026-12-12T00:06:00Z",
                    "source_refs": [{"kind": "route_decision", "ref": "mas-study:va-lung-karno-2026/route-back"}],
                },
            ],
            edges=[
                {
                    "id": "e-1",
                    "source": "n-unadjusted-attempt",
                    "target": "n-direction",
                    "kind": "inconclusive",
                    "label": "首轮粗比较未控制体能评分混杂，无法确定真实关联。",
                    "status": "historical",
                    "source_refs": [{"kind": "primary_analysis_result", "ref": "mas-study:va-lung-karno-2026/crude"}],
                },
                {
                    "id": "e-2",
                    "source": "n-adjusted-plan",
                    "target": "n-direction",
                    "kind": "revises",
                    "label": "退回有界分析阶段补充多变量混杂校正。",
                    "status": "active",
                    "source_refs": [{"kind": "route_decision", "ref": "mas-study:va-lung-karno-2026/route-back"}],
                },
            ],
            focus_id="n-adjusted-plan",
            branch_nodes=["n-direction", "n-adjusted-plan"],
        )

        closeout = {
            "surface_kind": "stage_attempt_closeout_packet",
            "status": "route_back",
            "review_verdict": "repair_required",
            "summary": "Unadjusted survival comparison omits prespecified Karnofsky confounder; route back to bounded_analysis_campaign.",
            "closeout_refs": ["reviews/independent_review_packet.json"],
            "route_impact": {
                "stage_route_decision": {
                    "decision_kind": "route_back",
                    "target_stage_id": "bounded_analysis_campaign",
                    "reason": "missing_karnofsky_multivariable_adjustment",
                    "summary": "Fit multivariable proportional-hazards model adjusting for Karnofsky score, age, and prior therapy, regenerate Figure 1, and revise manuscript.",
                    "evidence_refs": ["reviews/independent_review_packet.json"],
                }
            },
        }
        (closeout_dir / "review_closeout.json").write_text(json.dumps(closeout, indent=2) + "\n", encoding="utf-8")
    else:
        expected_hr_str = f"{stats['adjusted_treatment_hr']:.3f}"
        assert expected_hr_str in manuscript_text, "Manuscript out of sync with adjusted HR"
        assert expected_hr_str in svg_text, "Figure 1 SVG out of sync with adjusted HR"
        assert stats["env_execution_id"] and stats["env_manifest_ref"], "Missing env_runner provenance bindings"

        packet = {
            "surface_kind": "mas_independent_review_packet",
            "round": 2,
            "verdict": "pass",
            "findings": [],
            "verified_Synchronization": {
                "adjusted_treatment_hr": stats["adjusted_treatment_hr"],
                "karnofsky_per_10pt_hr": stats["karnofsky_per_10pt_hr"],
                "env_execution_id": stats["env_execution_id"],
                "dataset_sha256": freeze["dataset_sha256"],
            },
        }
        (rev_dir / "independent_review_packet.json").write_text(json.dumps(packet, indent=2) + "\n", encoding="utf-8")

        write_trajectory(
            revision=3,
            status="completed",
            latest_finding="多变量比例风险模型证实基线卡氏体能评分显著预测生存结局，校正后试验方案与标准方案生存差异接近无效值（效应估计接近无效值）。",
            evidence_judgment="多变量模型、图一森林图与修订版手稿数值完全一致，证据支持中性疗效结论。",
            route_adjustment="统计缺陷已在第二轮分析与写作中闭环修复，独立评审通过并进入定稿交接。",
            next_step="组装供研究者最终审阅的成套论文、统计结果与图表交接包。",
            nodes=[
                {
                    "id": "n-direction",
                    "kind": "hypothesis",
                    "branch_id": "primary-survival-branch",
                    "status": "refined",
                    "label": "立项与混杂假设界定",
                    "summary": "确立总生存主终点与卡氏体能评分混杂控制策略。",
                    "occurred_at": "2026-12-12T00:00:00Z",
                    "source_refs": [{"kind": "study_protocol", "ref": "mas-study:va-lung-karno-2026/protocol"}],
                },
                {
                    "id": "n-unadjusted-attempt",
                    "kind": "finding",
                    "branch_id": "unadjusted-crude-branch",
                    "status": "inconclusive",
                    "label": "首轮未校正粗生存比较",
                    "summary": "仅报告粗风险比，未控制基线卡氏体能评分混杂。",
                    "occurred_at": "2026-12-12T00:05:00Z",
                    "source_refs": [{"kind": "primary_analysis_result", "ref": "mas-study:va-lung-karno-2026/crude"}],
                },
                {
                    "id": "n-adjusted-result",
                    "kind": "finding",
                    "branch_id": "primary-survival-branch",
                    "status": "does_not_support",
                    "label": "多变量比例风险回归与全文同步修订",
                    "summary": "校正基线卡氏体能评分后试验方案未见显著总生存获益，阴性/中性发现已严谨写入全文。",
                    "occurred_at": "2026-12-12T00:10:00Z",
                    "source_refs": [{"kind": "primary_analysis_result", "ref": "mas-study:va-lung-karno-2026/adjusted"}],
                },
            ],
            edges=[
                {
                    "id": "e-1",
                    "source": "n-unadjusted-attempt",
                    "target": "n-direction",
                    "kind": "inconclusive",
                    "label": "首轮粗比较未控制体能评分混杂，无法确定真实关联。",
                    "status": "historical",
                    "source_refs": [{"kind": "primary_analysis_result", "ref": "mas-study:va-lung-karno-2026/crude"}],
                },
                {
                    "id": "e-2",
                    "source": "n-adjusted-result",
                    "target": "n-direction",
                    "kind": "revises",
                    "label": "多变量回归校正基线卡氏评分后明确总体疗效接近无效值。",
                    "status": "active",
                    "source_refs": [{"kind": "primary_analysis_result", "ref": "mas-study:va-lung-karno-2026/adjusted"}],
                },
            ],
            focus_id="n-adjusted-result",
            branch_nodes=["n-direction", "n-adjusted-result"],
        )

        closeout = {
            "surface_kind": "stage_attempt_closeout_packet",
            "status": "completed",
            "review_verdict": "pass",
            "resolves_debt_ids": ["rb-bounded_analysis_campaign-r1"],
            "summary": "Multivariable survival reanalysis, SVG Figure 1, and revised manuscript v2 passed independent review.",
            "closeout_refs": ["reviews/independent_review_packet.json"],
            "route_impact": {
                "stage_route_decision": {
                    "decision_kind": "advance",
                    "target_stage_id": "finalize_and_publication_handoff",
                    "evidence_refs": ["reviews/independent_review_packet.json"],
                }
            },
        }
        (closeout_dir / "review_closeout.json").write_text(json.dumps(closeout, indent=2) + "\n", encoding="utf-8")

elif stage_id == "finalize_and_publication_handoff":
    deliverables = [
        "tables/table1_baseline.csv",
        "artifacts/analysis/survival_analysis.json",
        "figures/fig1_survival_forest.svg",
        "manuscript/manuscript.md",
        "reviews/independent_review_packet.json",
        "artifacts/research_trajectory/snapshot.json",
        "artifacts/research_trajectory/TRAJECTORY.md",
    ]
    inventory = [
        {"path": rel, "sha256": sha256_file(ws / rel), "size_bytes": (ws / rel).stat().st_size}
        for rel in deliverables
    ]
    (ws / "STATUS.json").write_text(
        json.dumps(
            {
                "study_id": "va-lung-karno-2026",
                "status": "ready_for_researcher_review",
                "external_submission_executed": False,
                "deliverable_count": len(inventory),
            },
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )
    audit_dir = ws / "audit"
    audit_dir.mkdir(parents=True, exist_ok=True)
    (audit_dir / "submission_manifest.json").write_text(
        json.dumps(
            {
                "surface_kind": "mas_submission_projection_manifest",
                "study_id": "va-lung-karno-2026",
                "generation": 2,
                "members": inventory,
            },
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )
""",
        encoding="utf-8",
    )

    # Node driver running the real OPL Framework DaemonRuntime against the real MAS package
    node_driver = tmp_path / "run_live_opl_mas_campaign.mts"
    node_driver.write_text(
        """import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { pathToFileURL } from 'node:url';

const [oplRoot, stateDir, masRepoDir, studyWsDir, pyExe, workerScript, masSrcDir] = process.argv.slice(2);
const { queryDebts, queryReceipts } = await import(
  pathToFileURL(path.join(oplRoot!, 'packages/ledger/src/index.ts')).href
);
const { DaemonRuntime } = await import(
  pathToFileURL(path.join(oplRoot!, 'packages/daemon/src/state/runtime.ts')).href
);

const runtime = DaemonRuntime.start({ stateDir });
try {
  const executedTrajectory: Array<{ stage_id: string; role: string; sandbox_mode: string }> = [];

  runtime.executorRegistry.register({
    executorId: 'codex',
    capabilities: {
      executor_id: 'codex',
      display_name: 'MAS Clinical Acceptance Executor',
      supports_streaming: false,
      supports_session_resume: true,
      supports_reconcile_after_restart: false,
      supports_mcp_tools: true,
      supports_sandbox_modes: ['read-only', 'workspace-write'],
      models: [],
    },
    async healthCheck() {
      return { available: true };
    },
    async execute(req) {
      executedTrajectory.push({
        stage_id: req.stage_id,
        role: req.role,
        sandbox_mode: req.sandbox_mode,
      });
      const promptTmp = path.join(stateDir!, `prompt-${executedTrajectory.length}.txt`);
      fs.writeFileSync(promptTmp, req.prompt, 'utf8');
      execFileSync(
        pyExe!,
        [workerScript!, req.workspace_root, req.stage_id, req.role, promptTmp, masSrcDir!],
        { cwd: req.workspace_root, stdio: 'pipe' },
      );
      return {
        status: 'succeeded',
        session_ref: `sess-${req.stage_id}-${executedTrajectory.length}`,
        artifact_refs: [],
      };
    },
    async reconcile() {
      return { state: 'lost' };
    },
  });

  await runtime.linkPackage({ dir: masRepoDir!, syncCodex: false });
  const ws = runtime.workspaceService.initWorkspace({
    root_path: studyWsDir!,
    name: 'VA Lung Cancer Survival Study',
    domain_id: 'medautoscience',
  });

  const selection = runtime.resolveAgentTrackSelection('mas', {
    title: 'VA Lung Cancer Survival Study',
    goalPrompt: 'Evaluate test chemotherapy regimen association with survival adjusting for Karnofsky score',
  });
  const created = runtime.runwayRuntime.createTask({
    workspace_id: ws.workspace_id,
    agent_id: 'mas',
    title: 'VA Lung Cancer Survival Study',
    goal_prompt: 'Evaluate test chemotherapy regimen association with survival adjusting for Karnofsky score',
    stages: [...selection.stages],
  });

  // Run the entire 6-stage + route_back campaign unattended in one background loop!
  await runtime.launchNextStageInBackground(created.task_id);

  const finalTask = runtime.runwayRuntime.getTask(created.task_id);
  const lineage = runtime.verifyLedgerTask(created.task_id, true);
  const unresolvedDebts = queryDebts(runtime.db, { task_id: created.task_id, unresolved_only: true });
  const receipts = queryReceipts(runtime.db, { task_id: created.task_id });

  process.stdout.write(
    JSON.stringify({
      task_status: finalTask.status,
      selected_track: selection.track_id,
      executed_trajectory: executedTrajectory,
      stage_statuses: finalTask.stage_runs.map((s) => ({ stage_id: s.stage_id, status: s.status })),
      attempts: finalTask.attempts.map((a) => ({
        attempt_id: a.attempt_id,
        stage_run_id: a.stage_run_id,
        role: a.role,
        reviewed_attempt_id: a.reviewed_attempt_id,
        status: a.status,
      })),
      lineage_ok: lineage.ok,
      unresolved_debt_count: unresolvedDebts.length,
      receipt_states: receipts.map((r) => ({
        stage_id: r.payload.stage_id,
        completion_state: r.payload.completion_state,
        domain_accepted: r.payload.domain_accepted,
      })),
    }) + '\\n',
  );
} finally {
  await runtime.shutdown();
}
""",
        encoding="utf-8",
    )

    state_dir = tmp_path / "opl_state"
    state_dir.mkdir(parents=True, exist_ok=True)
    node_env = os.environ.copy()
    node_env["NODE_NO_WARNINGS"] = "1"
    node_env["OPL_STATE_DIR"] = str(state_dir)
    node_env["OPL_HOME"] = str(tmp_path / "opl_home")
    node_env["CODEX_HOME"] = str(tmp_path / "codex_home")

    proc = subprocess.run(
        [
            shutil.which("node") or "/opt/homebrew/bin/node",
            "--conditions=opl-source",
            "--experimental-strip-types",
            str(node_driver),
            str(OPL_FRAMEWORK_ROOT),
            str(state_dir),
            str(REPO_ROOT),
            str(study_ws),
            sys.executable,
            str(stage_worker),
            str(REPO_ROOT / "src"),
        ],
        cwd=str(OPL_FRAMEWORK_ROOT),
        env=node_env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert proc.returncode == 0, f"Live Runway MAS campaign failed:\nSTDOUT: {proc.stdout}\nSTDERR: {proc.stderr}"

    summary: dict[str, Any] = json.loads(proc.stdout.strip().splitlines()[-1])
    assert summary["task_status"] == "completed", json.dumps(summary, indent=2)
    assert summary["selected_track"] == "full_research_campaign"
    assert summary["lineage_ok"] is True
    assert summary["unresolved_debt_count"] == 0

    # Unattended execution trajectory MUST reflect autonomous route_back after Round 1 review:
    # direction -> baseline -> analysis(r1) -> authoring(v1) -> review(r1 route_back)
    # -> analysis(r2) -> authoring(v2) -> review(r2 pass) -> finalize_and_publication_handoff
    executed_stages = [step["stage_id"] for step in summary["executed_trajectory"]]
    assert executed_stages == [
        "direction_and_route_selection",
        "baseline_and_evidence_setup",
        "bounded_analysis_campaign",
        "manuscript_authoring",
        "review_and_quality_gate",
        "bounded_analysis_campaign",
        "manuscript_authoring",
        "review_and_quality_gate",
        "finalize_and_publication_handoff",
    ]

    # Independent reviewer executed with role='reviewer', workspace-write scoped to review_write_domain,
    # and automatically bound reviewed_attempt_id to the upstream manuscript_authoring Attempt!
    review_steps = [step for step in summary["executed_trajectory"] if step["stage_id"] == "review_and_quality_gate"]
    assert all(step["role"] == "reviewer" and step["sandbox_mode"] == "workspace-write" for step in review_steps)
    reviewer_attempts = [a for a in summary["attempts"] if a["role"] == "reviewer"]
    assert len(reviewer_attempts) == 2
    assert reviewer_attempts[0]["reviewed_attempt_id"] is not None
    assert reviewer_attempts[1]["reviewed_attempt_id"] is not None
    assert reviewer_attempts[0]["reviewed_attempt_id"] != reviewer_attempts[1]["reviewed_attempt_id"]

    # Verify real multivariable statistical results, SVG figure, revised manuscript, trajectory v2 schema, and handoff manifest
    stats = json.loads((study_ws / "artifacts" / "analysis" / "survival_analysis.json").read_text(encoding="utf-8"))
    assert stats["model_generation"] == 2
    assert stats["adjusted_for_karnofsky"] is True
    assert stats["n_patients"] == 60
    # R glm(status ~ treatment + karno/10 + age/10 + prior/10 + offset(log(time)), family=poisson()).
    assert stats["adjusted_treatment_hr"] == pytest.approx(1.45237517, abs=0.0005)
    assert stats["karnofsky_per_10pt_hr"] == pytest.approx(0.63752250, abs=0.0005)
    assert stats["env_execution_id"].startswith("mas_env_exec_")
    assert (study_ws / stats["env_manifest_ref"]).is_file()

    svg_content = (study_ws / "figures" / "fig1_survival_forest.svg").read_text(encoding="utf-8")
    assert "Gen 2 Multivariable Adjusted HR=" in svg_content

    manuscript_text = (study_ws / "manuscript" / "manuscript.md").read_text(encoding="utf-8")
    assert "Revised Draft v2" in manuscript_text
    assert f"{stats['adjusted_treatment_hr']:.3f}" in manuscript_text
    assert f"{stats['karnofsky_per_10pt_hr']:.3f}" in manuscript_text

    snapshot = json.loads(
        (study_ws / "artifacts" / "research_trajectory" / "snapshot.json").read_text(encoding="utf-8")
    )
    assert snapshot["revision"] == 3
    _trajectory_validator().validate(snapshot)

    handoff_manifest = json.loads(
        (study_ws / "audit" / "submission_manifest.json").read_text(encoding="utf-8")
    )
    assert handoff_manifest["generation"] == 2
    assert len(handoff_manifest["members"]) == 7
