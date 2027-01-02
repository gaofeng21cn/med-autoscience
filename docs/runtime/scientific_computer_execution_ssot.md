# MAS Scientific Computer 执行与渲染解耦 SSOT

Owner: `MedAutoScience`
Purpose: `mas_scientific_computer_execution_blueprint`
State: `target_architecture_ssot`（施工蓝图；基线为现有 `env_runner.py`，新增模块与字段按分期落地）
Machine boundary: 当前可执行真相归 `contracts/runtime_environment_requirements.json`、`src/med_autoscience/env_runner.py`、`mas-scholar-skills/packs/medical-display-core/renderer_dependency_profile.json` 与真实运行 receipt。本文档不签发医学结论、PHI 合规证明、视觉审阅 verdict 或投稿/出版授权。

本文定义 **MedAutoScience (MAS)** 落地 `OPL Scientific Computer`（`opl.scientific_computer.v1`，见 `one-person-lab/docs/specs/scientific-agent-computer.md`）的施工蓝图，连接 `opl-flow`（`opl-fleet run` 隔离执行与 `:18945` 网关能力令牌）和 `med-scholar-skills`（分层科学镜像与 `geometry_audit.v1` 确定性几何审计）。

## 已落地 vs 目标态

| 组件 | 状态 | 位置与边界 |
| --- | --- | --- |
| `env_runner.py` 环境准备与回执 | 已落地（基线） | `src/med_autoscience/env_runner.py`（`mas_runtime_environment_execution_receipt`，解析 `uv`/`Rscript` 与依赖 Profile） |
| 依赖声明源 | 已落地（基线） | `contracts/runtime_environment_requirements.json` 指向 `mas-scholar-skills/packs/medical-display-core/renderer_dependency_profile.json` |
| `scientific_computer.py` 编排器 | 目标态 | 工作区四层绑定、Early Cutoff 缓存、`panel_data.v1` 校验、三级后端派发与 `geometry_audit.v1` 闭环 |
| `research_codemode.py` 批量探索器 | 目标态 | 受控只读 Python/R 聚合脚本执行器、有界 JSON 摘要与 PHI 行级阻断 |
| `execution.receipt.json` 扩展字段 | 目标态 | 向后兼容扩展 `execution_backend`、`analysis_cache_hit`、`panel_data_sha256`、`geometry_audit` |

## 1. 模块改造清单

1. **扩展 `src/med_autoscience/env_runner.py`**（保持既有 CLI `prepare`/`run` 与 `OPL_ENV_EXECUTION_ID`/`OPL_ENV_MANIFEST_REF` 向后兼容）：
   - 增加可选 `--backend native|kernel|sandbox|fleet_burst`（默认兼容既有本地 subprocess 行为）；
   - 增加可选 `--isolation native|sandbox|microvm`、`--network none|gateway-only|full`、`--image-profile <profile_id|image>`，在 `sandbox` 模式下组装 `opl-fleet run` 调用；
   - 扩展 `mas_runtime_environment_execution_receipt`（`execution.receipt.json`）写入 §5 定义的新增字段；缺省保持 `null` 或基线值，不破坏旧消费者解析。
2. **新增 `src/med_autoscience/scientific_computer.py`**：
   - 管理四层工作区契约：`/data/raw`（`:ro`）、`/work/derived/<analysis_hash>/`、`/work/figures/`、`/work/scratch/`；
   - 计算 Early Cutoff 三元组缓存键并原子写入 `analysis_manifest.json` + `panel_data.json`（同级临时文件 + `fsync` + `os.replace`，沿用 `env_runner._atomic_write_json`）；
   - 实现 `validate_panel_data_v1()` 与 `check_phi_redaction()`（在 Analysis 导出前与 Display 启动前双端 fail closed 校验）；
   - 调度三级后端：`kernel`（预热 Python/R 内核池，`600s` 空闲自释 + 单次命名空间重置）、`sandbox`（`opl-fleet run --isolation sandbox --network none`）、`fleet_burst`（溢出 `:18945` / HPC / Colab，强制数据分级门禁）；
   - 调用 `med-scholar-skills` 提供的 `geometry_audit.v1` 审计器，在 `fail` 且未超修复预算（默认 `2` 轮）时仅重跑 Display 阶段。
3. **新增 `src/med_autoscience/research_codemode.py`**：
   - 封装只读批量探索脚本提交（单脚本一次性完成缺失率、分组分布、基线统计与异常值检查）；
   - 强制 `/data/raw:ro`、超时按进程组回收、输出字节/行数/类别数上限截断与 PHI 抑制（最小单元格计数）。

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

## 7. 端到端合成临床队列验收标准

Stage 2 施工完成时，必须在无网络、无真实 PHI 的合成临床队列（例如 `n=240` 合成生存/基线数据，不含个人姓名或真实标识）上通过以下 6 项可复现验收：

1. **首跑全链路（Analysis → Display）**：`sandbox` 无网执行（`--isolation sandbox --network none --profile opl-sci-biomed`），生成 `/work/derived/<analysis_hash>/panel_data.json`（`phi_redaction.status == "synthetic"`）及 `/work/figures/{PDF,SVG,PNG,layout_sidecar.json,geometry_audit.json}`；回执含 `analysis_cache_hit: false`、`panel_data_sha256`、`execution_backend: "sandbox"` 与 `geometry_audit.status: "pass"`。
2. **Early Cutoff 改图复用**：仅修改图例位置/配色/标题文字后重跑 Display，断言 `analysis_cache_hit: true`、`/work/derived/<analysis_hash>/panel_data.json` 字节 SHA-256 与修改时间不变，且 Display 挂载表中不含 `/data/raw`。
3. **缓存失效重算**：修改合成原始数据 1 个值或 Analysis 脚本 1 行注释/逻辑，断言生成新 `<analysis_hash>` 且 `analysis_cache_hit: false`，旧缓存目录未被覆写。
4. **PHI 阻断负测**：在测试输入中注入 `patient_id` 列与身份证/邮箱模式字符串，断言 `check_phi_redaction()` 返回 `status: "blocked"` 且 Display 拒绝执行（非零退出、不生成渲染产物、不泄漏原文值进日志）。
5. **0-Token 几何审计闭环负测**：构造存在 `< 6pt` 过小字号或文本框严重重叠的 SVG/layout 夹具，断言 `geometry_audit.v1` 返回 `status: "fail"` 并给出 `suggested_fix[]`；经有界自动修复（`<= 2` 轮）后仅重跑 Display 恢复 `pass`，且 Analysis 零重算。
6. **Research Codemode 截断与脱敏负测**：对 10,000 行合成表发起批量探索，断言返回 JSON `<= 65536` 字节、`truncated: true`、零行级标识泄漏且超长脚本按超时组回收。

## 相关文档

- 跨仓基座规范：`one-person-lab/docs/specs/scientific-agent-computer.md`
- 隔离与网关契约：`opl-flow/docs/fleet-sandbox-and-gateway-ssot.md`
- 镜像与几何审计：`med-scholar-skills/docs/scientific-display-container-and-geometry-audit-ssot.md`
- 现有环境边界：[Runtime 边界](./runtime_boundary.md) · [医学图表交付边界](../delivery/medical_display_boundary.md) · [架构概览](../architecture.md)
