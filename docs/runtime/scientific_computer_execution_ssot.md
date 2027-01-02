# MAS Scientific Computer 执行与渲染解耦 SSOT

Owner: `MedAutoScience`
Purpose: `mas_scientific_computer_execution_blueprint`
State: `real_cohort_container_e2e_verified`（Stage 1 PR `#77`、Stage 2 PR `#78` 与 `--backend sandbox` 挂载/令牌收尾已落地源码基线；本阶段已完成 `opl-sci-{core,biomed,slides}` 不可变双架构镜像消费、`scripts/run_real_cohort_scientific_computer_e2e.py` 真实公开队列 `R survival::veteran`（`n=137`）无网容器全链路 E2E、Early Cutoff 缓存复用与 `:18946` 受控网桥 `gateway-only` 实测；见 §7.1 与 §8）
Machine boundary: 当前可执行真相归 `contracts/runtime_environment_requirements.json`、`src/med_autoscience/env_runner.py`、`src/med_autoscience/scientific_computer.py`、`src/med_autoscience/research_codemode.py`、`mas-scholar-skills/packs/medical-display-core/renderer_dependency_profile.json` 与真实运行 receipt。本文档不签发医学结论、PHI 合规证明、视觉审阅 verdict 或投稿/出版授权。

本文定义 **MedAutoScience (MAS)** 落地 `OPL Scientific Computer`（`opl.scientific_computer.v1`，见 `one-person-lab/docs/specs/scientific-agent-computer.md`）的运行规范与后续演进基线，连接 `opl-flow`（`opl-fleet run` 隔离执行与 `:18945` 网关能力令牌）和 `med-scholar-skills`（分层科学镜像与 `geometry_audit.v1` 确定性几何审计）。

## 已落地 vs 待落地

| 组件 / 能力 | 状态 | 位置与边界（含 PR 记录） |
| --- | --- | --- |
| 依赖声明源 | **已落地** | `contracts/runtime_environment_requirements.json` 指向 `mas-scholar-skills/packs/medical-display-core/renderer_dependency_profile.json` |
| `env_runner.py` 隔离/挂载/能力令牌与回执 | **已落地**（PR `#78` + 本次收尾） | `src/med_autoscience/env_runner.py`：解析 `uv`/`Rscript` 与 Profile；`run_in_environment()` 与 `env_runner run` 支持 `--backend`、`--isolation`、`--network`、`--image-profile`、`--mount-ro`、`--mount-rw`、`--cap-allow`、`--cap-max-requests` 参数 Fail-Closed 校验与透传，回执写入规范化 `isolation_mode`（含 `sandbox`）及 `execution_backend`/`analysis_cache_hit`/`panel_data_sha256`/`analysis_hash`/`cache_key`/`geometry_audit` 扩展字段 |
| `scientific_computer.py` 核心运行时 | **已落地**（PR `#78` + 本次收尾） | `src/med_autoscience/scientific_computer.py`：`ScientificWorkspace` 四层目录、`compute_cache_key()` Early Cutoff 缓存、`build_panel_data_v1()`、`WarmPythonKernelPool`（600s 空闲驱逐与单次命名空间隔离）、`build_sandbox_command()`（Display 禁止挂载 `/data/raw` 与禁止 `cap_allow`）、`execute_native_command()`（透传 `mount_ro`/`mount_rw`/`cap_allow`/`cap_max_requests`）及 `run_geometry_audit()`（优先调用 `med-scholar-skills/geometry_audit.py`，回退纯标准库 SVG 审计并支持 `<= 2` 轮自动修复） |
| `research_codemode.py` 批量探索与 PHI 闸门 | **已落地**（PR `#78`） | `src/med_autoscience/research_codemode.py`：只读 CSV 探索、`inspect_cohort()`/`profile_missingness()`/`build_table1_summary()`（默认 `max_bytes = 65536` 与最小单元格抑制 `< 5`）及 `assert_panel_data_deidentified()` Fail-Closed PHI 校验 |
| 合成临床队列与边界回归测试 | **已落地**（PR `#78` + 本次收尾） | `tests/test_scientific_computer.py`：覆盖 Early Cutoff 命中/失效、`/data/raw` 只读与 PHI 阻断、`WarmPythonKernelPool` 隔离与驱逐、Display `geometry_audit.v1` 自动修复、`env_runner` & `execute_native_command` `--backend sandbox` 参数透传与 Fail-Closed 负测 |
| `opl-sci-biomed` 真实容器无网渲染 | **已落地** | `scripts/run_real_cohort_scientific_computer_e2e.py` 消费 `ghcr.io/gaofeng21cn/opl-sci-biomed@sha256:0bfb74e284982c66bd5c661431e023192536999cd1f86892488c35ba6da21bba` 在 `--isolation sandbox --network none --read-only` 下完成 R/Python 渲染、容器内 `svg_fontconfig` + PyMuPDF 72 dpi 光栅化几何审计（`status: "pass"`、`confirmed_blank_pages: []`、`authority: false`） |
| 网关 `gateway-only` 与 `oplcap_<hex>` 实测 | **已落地（受控网桥实测）** | 通过 `env_runner.run_in_environment(..., execution_backend="sandbox", network_mode="gateway-only", cap_allow=("tts.zh",), cap_max_requests=2)` 与 `opl-sci-core@sha256:88d0c685bd22651674985a59b621aaa5b1117ed19744f2b77acdc10e2e93022a` 完成实测：`oplcap_` 自动注入、越权能力返回 `403 cap_token_scope_denied`、退出自动撤销、回执零令牌明文泄漏 |
| 真实公开队列端到端 E2E 实测 | **已落地（`R survival::veteran`, `n=137`）** | 公开去标识临床试验队列完成 `Analysis -> panel_data.v1 (verified_deidentified) -> Display (lancet) -> Early Cutoff Display (nejm, analysis_cache_hit: true)` 闭环（零 PHI）；真实私有医院队列与跨节点 `fleet_burst` 溢出仍按项目授权边界另行推进 |

## 1. 模块现状与职责边界

1. **`src/med_autoscience/env_runner.py`**（保持既有 CLI `prepare`/`run` 与 `OPL_ENV_EXECUTION_ID`/`OPL_ENV_MANIFEST_REF` 向后兼容）：
   - `run` 子命令支持 `--backend native|kernel|sandbox|fleet_burst`、`--isolation native|sandbox|microvm`、`--network none|gateway-only|full`、`--image-profile <profile_id|image>`、`--mount-ro <host>:<dst>`、`--mount-rw <host>:<dst>`、`--cap-allow <cap1,cap2>`、`--cap-max-requests <1..10000>`；
   - 执行前完成 Fail-Closed 参数校验（如 `mount_ro/mount_rw` 仅允许 `sandbox`、`cap_allow` 仅允许 `sandbox + gateway-only`、拒绝空白/空片段 capability、不隐式自动挂载 `artifact_root` 或 `raw/`）；参数非法时向 `stderr` 输出 `{"ok": false, "failure_phase": "argument_validation", "code": "invalid_sandbox_arguments", ...}` 并返回退出码 `2`；
   - `execution_backend == "sandbox"` 且未显式覆盖 `--isolation` 时规范化 `effective_isolation = "sandbox"` 并写入 `execution.receipt.json` 的 `isolation_mode`；
   - 扩展 `mas_runtime_environment_execution_receipt`（`execution.receipt.json`）写入 §5 定义的新增字段；缺省保持 `null` 或基线值，不破坏旧消费者解析。
2. **`src/med_autoscience/scientific_computer.py`**：
   - 通过 `ScientificWorkspace` 管理四层工作区契约：`/data/raw`（`:ro`）、`/work/derived/<analysis_hash>/`、`/work/figures/`、`/work/scratch/`；
   - 通过 `compute_cache_key()` 计算 Early Cutoff 三元组缓存键并原子写入 `analysis_manifest.json` + `panel_data.json`（同级临时文件 + `fsync` + `os.replace`，沿用 `env_runner._atomic_write_json`）；
   - 调用 `assert_panel_data_deidentified()` 在 Analysis 导出前与 Display 启动前双端 Fail-Closed 校验；
   - 提供 `WarmPythonKernelPool`（`600s` 空闲自释 + 单次命名空间重置）、`build_sandbox_command()`（`opl-fleet run --isolation sandbox`，Display 强制 `--network none` 且禁止 `cap_allow`）与 `execute_native_command()`（透传全部沙箱挂载与能力令牌参数至 `env_runner.run_in_environment()`）；
   - 调用 `med-scholar-skills` 提供的 `geometry_audit.v1` 审计器（缺省回退纯标准库 SVG 审计），在 `fail` 且未超修复预算（默认 `2` 轮）时仅重跑 Display 阶段。
3. **`src/med_autoscience/research_codemode.py`**：
   - 封装只读批量探索辅助（`load_csv_rows_readonly()`、`inspect_cohort()`、`profile_missingness()`、`build_table1_summary()`，一次性完成缺失率、分组分布与基线统计）；
   - 强制限制路径不可逃逸出 `raw_dir`、输出字节/行数/类别数上限截断与 PHI 抑制（最小单元格计数）。

## 2. 工作区映射与两阶段执行契约

沿用 `opl.scientific_computer.v1` 四层逻辑挂载，在 Study workspace 下按逻辑根绑定：

| 沙箱逻辑路径 | Analysis 阶段 | Display 阶段 | 内容说明 |
| --- | --- | --- | --- |
| `/data/raw` | `--mount-ro <host_raw_dir>:/data/raw` | **禁止挂载** | 原始临床队列/导出数据，只读不可变 |
| `/work/derived/<analysis_hash>/` | `--mount-rw <host_derived_dir>:/work/derived/<analysis_hash>` | `--mount-ro <host_derived_dir>:/work/derived/<analysis_hash>` | 统计中间表、`analysis_manifest.json`、`panel_data.json` |
| `/work/figures/` | 不挂载 | `--mount-rw <host_figures_dir>:/work/figures` | `PDF`/`SVG`/`PNG`、`layout_sidecar.json`、`geometry_audit.json` 与渲染脚本 |
| `/work/scratch/` | `--mount-rw <host_scratch_dir>:/work/scratch` | `--mount-rw <host_scratch_dir>:/work/scratch` | 非权威临时空间，结束后可清理 |

`sandbox` 调用参数与 `opl-flow` 严格一致：

```bash
# Analysis（推荐默认 --network none；仅获授权的算力溢出走 fleet_burst + gateway-only）
opl-fleet run \
  --isolation sandbox \
  --network none \
  --profile opl-sci-biomed \
  --mount-ro <host_raw_dir>:/data/raw \
  --mount-rw <host_derived_dir>:/work/derived/<analysis_hash> \
  --mount-rw <host_scratch_dir>:/work/scratch \
  -- <analysis_cmd>

# Display（严禁挂 /data/raw；derived 为 :ro；禁用运行时联网与安装包）
opl-fleet run \
  --isolation sandbox \
  --network none \
  --profile opl-sci-biomed \
  --mount-ro <host_derived_dir>:/work/derived/<analysis_hash> \
  --mount-rw <host_figures_dir>:/work/figures \
  --mount-rw <host_scratch_dir>:/work/scratch \
  -- <display_cmd>
```

若 `fleet_burst` 阶段需通过 `:18945` 网关调用受控能力（如模型推理或跨节点 GPU 调度），仅使用 `--network gateway-only` 配合 `oplcap_<hex>` 短时能力令牌（`--cap-allow`、`--cap-max-requests`，经 `X-Opl-Cap-Token` 或 `Authorization: Bearer oplcap_...` 携带），沙箱内零主密钥；未脱敏临床原始数据禁止溢出至外部云端 Tier 3。

## 3. `panel_data.v1` JSON 结构与 PHI 脱敏校验

`panel_data.json` 是 Analysis → Display 之间的唯一数据契约文件。`panel_data_sha256` 针对落盘后的 `panel_data.json` 原始 UTF-8 字节计算（记录在 `analysis_manifest.json` 与 `execution.receipt.json` 中，避免自引用哈希）。

```json
{
  "schema_version": "panel_data.v1",
  "analysis_hash": "sha256:<64-hex>",
  "cache_key": {
    "raw_inputs_sha256": "sha256:<64-hex>",
    "script_sha256": "sha256:<64-hex>",
    "profile_sha256": "sha256:<64-hex>"
  },
  "domain_id": "medautoscience",
  "figure_id": "fig2_survival",
  "panel_id": "panel_a",
  "template_id": "kaplan_meier_grouped",
  "created_at": "2027-01-02T00:00:00Z",
  "phi_redaction": {
    "status": "verified_deidentified",
    "scanner_version": "mas-phi-gate.v1",
    "checked_fields": ["group", "time_month", "n_at_risk", "surv_prob"],
    "row_level_exposed": false,
    "min_cell_count": 5,
    "suppressed_cell_count": 0,
    "blocked_reasons": []
  },
  "provenance": {
    "script_ref": "analysis/km_survival.R",
    "script_sha256": "sha256:<64-hex>",
    "raw_inputs_sha256": "sha256:<64-hex>",
    "profile_sha256": "sha256:<64-hex>",
    "execution_backend": "sandbox",
    "environment_manifest_ref": "artifacts/env/env-<key>.manifest.json"
  },
  "units": {
    "time_month": "months",
    "surv_prob": "proportion_0_1"
  },
  "series": [],
  "tables": {},
  "summary_stats": {},
  "annotations": []
}
```

### PHI 脱敏硬红线（Fail-Closed）

`check_phi_redaction()` 在 Analysis 写入前与 Display 读取前执行双重校验，任一命中即置 `status: "blocked"` 并拒绝进入 Display 或画图 LLM 上下文：
1. **字段名黑名单**：禁止出现 `patient_id`、`mrn`、`id_card`、`ssn`、`name`、`phone`、`email`、`address`、`dob`、`birth_date`、`accession_no`、`encounter_id` 等直接标识符（或对应中文列名）。
2. **模式扫描**：对所有字符串值正则检测身份证/电话/邮箱/具体出生日期（如 `YYYY-MM-DD` 精细到日且伴随个体粒度）及疑似自由文本病历长段落。
3. **行级暴露检查**：`row_level_exposed` 必须为 `false`；禁止输出与原始队列行数一致且包含唯一键的个体级明细数组（允许经过分箱/平滑/聚合的曲线坐标与 `n_at_risk` 计数；生存阶梯曲线需保证不包含可回溯个体的精确日期与唯一协变量组合）。
4. **最小单元格计数抑制**：分类汇总计数 `< min_cell_count`（默认 `5`，合成测试数据集在 `status: "synthetic"` 时可显式豁免）必须抑制或合并，并累加 `suppressed_cell_count`。

## 4. Early Cutoff 缓存键

```python
cache_key = {
    "raw_inputs_sha256": "sha256:<hex>",  # 有序 (relpath, sha256) 清单的规范 JSON 摘要
    "script_sha256": "sha256:<hex>",      # Analysis 入口脚本与本地引用依赖树摘要
    "profile_sha256": "sha256:<hex>",     # 镜像 digest 或 requirement profile + lockfile 摘要
}
analysis_hash = "sha256:" + sha256(canonical_json(cache_key))
```

- 命中条件：`/work/derived/<analysis_hash>/analysis_manifest.json` 与 `panel_data.json` 均存在、字节哈希匹配 `manifest.panel_data_sha256` 且 `phi_redaction.status in {"verified_deidentified", "synthetic"}`。
- 行为保证：修改配色、字体、图例、宽高比例、标题换行或渲染模板仅重跑 Display，`analysis_cache_hit: true`；修改原始输入、分析脚本或依赖 Profile 中任一项都会生成新的 `<analysis_hash>` 并重算 Analysis（`analysis_cache_hit: false`）。
- 兼容现有 `env_runner.py`：现有 `profile_key` 继续用于环境 manifest 缓存，不与 `analysis_hash` 混淆。

## 5. `execution.receipt.json` 扩展字段

在 `env_runner.py` 现有 `mas_runtime_environment_execution_receipt` 字段（`execution_id`、`manifest_ref`、`manifest_sha256`、`selected_profile_ids`、`reused_cached_manifest`、`failure_phase`、`timed_out`、`exit_code`、`started_at`、`finished_at`）基础上，向后兼容追加以下字段：

| 新增字段 | 类型 | 取值与语义 |
| --- | --- | --- |
| `execution_backend` | `string` | `"kernel" \| "sandbox" \| "fleet_burst"`（旧本地直跑路径兼容标记为 `"subprocess"` 或在迁移后统一映射） |
| `analysis_cache_hit` | `boolean \| null` | Analysis 命中 Early Cutoff 为 `true`、重算为 `false`；纯 Display 或非分析命令为 `null` |
| `panel_data_sha256` | `string \| null` | `"sha256:<64-hex>"`；关联的 `panel_data.json` 原始字节摘要 |
| `geometry_audit` | `object \| null` | 0-Token 审计摘要：`{schema_version: "geometry_audit.v1", status: "pass"\|"warn"\|"fail"\|"skipped", report_ref: string\|null, finding_counts: {fail: int, warn: int}, authority: false}` |
| `analysis_hash` | `string \| null` | 关联的 Early Cutoff 缓存目录哈希（`"sha256:<64-hex>"`） |
| `cache_key` | `object \| null` | `{raw_inputs_sha256, script_sha256, profile_sha256}` |
| `isolation_mode` | `string` | `"native" \| "sandbox" \| "microvm"`（对应 `opl-fleet run --isolation`） |
| `network_mode` | `string` | `"none" \| "gateway-only" \| "full"`（对应 `opl-fleet run --network`） |

所有新字段均为执行证据，不构成质量 verdict、医学结论或出版授权；`geometry_audit.authority` 恒为 `false`。

## 6. Research Codemode 批量探索（MAS 约束）

`src/med_autoscience/research_codemode.py` 面向 `bounded_analysis_campaign` 与 `baseline_and_evidence_setup` 的快速数据摸底：
- 限制输入路径为 `/data/raw:ro` 与 `/work/derived/<analysis_hash>/:ro`；
- 一次脚本调用返回有界 JSON 摘要（默认 `max_bytes = 65536`、`max_rows_preview = 20`、`max_categories_per_col = 30`、`truncated`、`dropped_fields`）；
- 复用 §3 PHI 脱敏检查，严禁返回病历自由文本或可标识患者行；
- 探索脚本不得覆盖 `panel_data.json` 或写入正式 `manuscript/` 交付目录。

## 7. 合成临床队列验收与当前测试覆盖

`tests/test_scientific_computer.py` 已在无网络、无真实 PHI 的合成临床队列（`n=240` 合成生存/基线数据）及桩测环境下落地以下可复现回归验证：

1. **Early Cutoff 改图复用与缓存失效**：冷跑 `run_analysis()` -> `run_display()` -> `geometry_audit.v1` 通过后，仅修改配色重跑 Display 命中 `analysis_cache_hit: true` 且 Analysis 零重算；修改合成原始数据后生成新 `<analysis_hash>` 且旧缓存目录保留。
2. **只读 `/data/raw` 与 PHI 阻断负测**：`assert_not_in_raw()`、`load_csv_rows_readonly()` 拦截越权路径写与目录穿越；`assert_panel_data_deidentified()` 对含 `patient_id`/邮箱等标识的数据 Fail-Closed 抛出 `PhiRedactionError`，且异常文本不泄漏原文值。
3. **0-Token 几何审计闭环**：构造 `< 6pt` 过小字号 SVG 夹具，`run_display()` 触发 `geometry_audit.v1` `fail` 并经有界自动修复（`<= 2` 轮）后在不重算 Analysis 的前提下恢复 `pass`。
4. **Warm Kernel 隔离与空闲驱逐**：`WarmPythonKernelPool` 验证单次任务命名空间完全隔离与超时后自动驱逐。
5. **`env_runner` 与 `execute_native_command` 沙箱透传及 Fail-Closed 校验**：覆盖 `--backend sandbox` 下 `--mount-ro`、`--mount-rw`、`--cap-allow`、`--cap-max-requests` 全量透传与 `isolation_mode == "sandbox"` 回执写入，验证缺省不隐式挂载 `artifact_root`/`raw/`，以及非法挂载/空 capability/越界 `cap_max_requests` 返回退出码 `2` 或抛出 `ValueError`。
6. **Research Codemode 截断与抑制**：验证 `inspect_cohort()` 与 `profile_missingness()` 满足 `<= 65536` 字节上限、标识列抑制及 `< 5` 单元格抑制。

真实容器镜像、`:18945` 网关令牌与真实研究队列的实机联动验收见 §8。

## 7.1 真实公开队列容器端到端验收（`R survival::veteran`, `n=137`）

`scripts/run_real_cohort_scientific_computer_e2e.py`（配合 `tests/test_scientific_computer.py` 中 `OPL_RUN_DOCKER_E2E=1` 门控测试，CI 无 Docker 时自动跳过）在公开去标识 VA Lung Cancer Study 队列（零 PHI）上完成以下 4 阶段实机验证：

1. **Stage 1 Analysis（`--isolation sandbox --network none`，`opl-sci-biomed@sha256:0bfb74e284982c66bd5c661431e023192536999cd1f86892488c35ba6da21bba`）**：仅挂载 `/data/raw:ro`、`/work/derived/<analysis_hash>:rw` 与 `/work/scratch:rw`，运行 `research_codemode` 与 R `survival`（KM、log-rank、Cox HR 与组织学亚组），输出 `panel_data.json`（`verified_deidentified`、`row_level_exposed: false`）与 `analysis_manifest.json`（`analysis_cache_hit: false`）。
2. **Stage 2 Display（`--network none`，零 `/data/raw` 挂载、`/work/derived/<analysis_hash>:ro`）**：使用 R `ggplot2` + `ggsci`（`lancet`）+ `patchwork` + `svglite` 输出 PDF/SVG/PNG 与 `layout_sidecar.json`；容器内 `geometry_audit.py` 输出 `status: "pass"`、`bbox_source: "svg_fontconfig"`、`pdf_raster_backend: "pymupdf_72dpi"`、`confirmed_blank_pages: []`、`authority: false`。
3. **Stage 3 Early Cutoff**：仅切换配色（`lancet` → `nejm`）与标题并重跑 Display，确认 `analysis_cache_hit: true`、Analysis 未重算、`panel_data_sha256` 完全一致，并落盘完整 `execution.receipt.json`。
4. **Stage 4 Gateway-only（`opl-sci-core@sha256:88d0c685bd22651674985a59b621aaa5b1117ed19744f2b77acdc10e2e93022a`）**：经受控网桥验证 `--cap-allow tts.zh --cap-max-requests 2` 注入 `oplcap_` 作用域令牌、允许能力通过令牌鉴权（下游未在线返回 `503` 而非 `401/403`）、越权能力返回 `403 cap_token_scope_denied`、容器退出自动撤销且回执零明文令牌泄漏。

> 注：`env_runner._validate_mount_specs()` 现同步支持 `:/` 边界切分，兼容容器内含冒号的不可变路径 `/work/derived/sha256:<hex>`。

## 8. 后续演进计划

| 阶段事项 | 落地方案与跨仓依赖 | 验收退出条件（对齐 `mas-ideal-state-gap-plan.md`） |
| --- | --- | --- |
| **1. 跨节点 `fleet_burst` GPU/大内存溢出实测** | 在受控网桥与 `opl-flow` 调度节点均在线的环境中实测 `--backend fleet_burst` 作业溢出、配额截止与撤销可观测性。 | 跨节点 `fleet_burst` 作业完成端到端回执、零主密钥入沙箱且未脱敏数据零外泄。 |
| **2. 授权私有临床队列与完整 StageRun/Attempt 验收** | 在获授权且通过 `research_codemode` PHI 闸门的私有医学队列上运行同一闭环，对接 `mas-ideal-state-gap-plan.md` 要求的 StageRun/Attempt 与 MAS owner receipt。 | 真实研究队列形成完整账本、`panel_data.v1`（`verified_deidentified`）、图表交付物与 owner receipt。 |

## 相关文档

- 跨仓基座规范：`one-person-lab/docs/specs/scientific-agent-computer.md`
- 隔离与网关契约：`opl-flow/docs/fleet-sandbox-and-gateway-ssot.md`
- 镜像与几何审计：`med-scholar-skills/docs/scientific-display-container-and-geometry-audit-ssot.md`
- 现有环境边界：[Runtime 边界](./runtime_boundary.md) · [医学图表交付边界](../delivery/medical_display_boundary.md) · [架构概览](../architecture.md) · [开放差距计划](../active/mas-ideal-state-gap-plan.md)
