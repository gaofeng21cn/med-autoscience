# MAS Bootstrap

Owner: `MedAutoScience`
Purpose: `bootstrap_boundary`
State: `current_reference`
Machine boundary: 本文解释 package/environment handoff。可执行真相归 OPL installer/environment substrate、MAS contracts 与 generated interfaces。

## 结论

MAS 不再提供 repo-local workspace initializer、editable import bootstrap、Python/R
environment builder、Codex plugin installer 或 runtime healthcheck。MAS owner 独立发布
完整 Package bytes 到自己的 GHCR repository，并只推进自己的 `latest-stable`。安装
MAS 时，配置的 carrier/runtime adapter 对
MAS 与 `mas-scholar-skills` required dependency closure 只核验 identity presence 与
callability；缺失或不可调用只阻断
MAS，不阻断其他 Package。共享 Release Set 只服务 Full/offline/integration/QA snapshot，不定义
普通安装、更新或 currentness。环境 owner 仍是 OPL Base，依赖环境、uv cache 与
bytecode 全部位于 source checkout 外。

当前 bootstrap 是两部分：

1. MAS 声明 domain pack、actions、schemas 与环境 requirements。
2. OPL 发现 package，生成 interfaces，并准备 hosted runtime/environment。

## Package discovery

OPL 读取：

- `contracts/domain_descriptor.json`
- `contracts/pack_compiler_input.json`
- `contracts/action_catalog.json`
- `contracts/generated_surface_handoff.json`
- `agent/`

canonical agent/package id 是 `mas`，machine domain id 是 `medautoscience`。`med-autoscience` 仅作为 repo/package/plugin locator。

用户与 operator 只使用 OPL Package lifecycle：

```bash
opl pack install mas --json
opl pack update mas --json
opl pack list --json
opl pack inspect mas --json
```

`required=true` 的 `mas-scholar-skills` 是 MAS 的 hard runtime dependency。carrier 对
MAS 与 ScholarSkills 分别执行其原生 install/update/remove，并以 fresh physical
installed/callable readback 作为结果；Framework 只聚合状态和 projected actions，不
建立跨 Package version/ABI resolver、exact lock、payload、atomic closure、lifecycle
receipt、LKG、materialization 或 rollback manager。上述命令都不写 MAS domain truth、不
生成 MAS owner receipt，也不授权 domain 或 production ready。

## Python packaging

依赖通过标准 packaging/`uv sync` 或 OPL workspace override 安装。MAS import 不改写 `sys.path`、package `__path__` 或 `sys.modules`，也不尝试在 import 时发现 sibling checkout。

## Runtime environment

MAS 的环境声明在 `contracts/runtime_environment_requirements.json`。默认 `analysis-display`
只要求 Rscript；额外分析包由具体任务声明。绘图使用当前 Scholar provider 的模板
`requirement_profile_ids`。在研究目录将 `MAS_ROOT` 指向含 `opl-package.json` 的 MAS 包目录。
普通 R 分析通过包内脚本执行。

```bash
python3 "$MAS_ROOT/src/med_autoscience/env_runner.py" run \
  --domain mas \
  --profile analysis-display \
  --requirement-profile "$MAS_ROOT/contracts/runtime_environment_requirements.json" \
  --requirement-profile-id analysis-display \
  --artifact-root <artifact_root> \
  -- Rscript <analysis_script>
```

绘图把 `--profile` 设为 `display`，`--requirement-profile` 设为当前 Scholar provider 的
`packs/medical-display-core/renderer_dependency_profile.json`，并为选中模板声明的每个
ID 重复传入 `--requirement-profile-id <id>`。同一任务的多个模板使用配置 ID 并集。
临时分析则传入本次分析自己的 profile 文件与 ID；不要在脚本里安装依赖。

运行前会检查所选依赖。需要准备环境时，用同一脚本和配置执行 `prepare --apply`，通过 uv 安装至研究目录的 `.venv` 或用 renv 恢复已有 `renv.lock`。依赖准备默认限时十分钟，`--prepare-timeout-ms` 和 `--timeout-ms` 分别控制准备与命令执行时限。
结果读取 `OPL_ENV_EXECUTION_ID`、`OPL_ENV_MANIFEST_REF` 绑定本次执行与环境版本。
任务内批量执行与科学边界见 [执行策略](../agent/skills/medical_research_execution.md#task-environment-routing)。

Requirement profile 或 prepare success 不等于 MAS domain ready、paper progress、visual quality 或 production ready。

## Generated interfaces

CLI、MCP、Skill、product-entry、status 与 workbench 由 OPL 从 action catalog/schema 生成或托管。MAS 不提供第二套 installer、parser、JSON-RPC transport 或 hosted shell。

Direct Codex 使用 repo-tracked primary skill；plugin 分发使用受控 carrier mirror。两者 currentness 由 capability map/carrier projection contract 约束，不由 bootstrap 脚本复制。

## Workspace boundary

Study workspace lifecycle、locator、StateIndex、retention/restore 与 hosted workbench 归 OPL。MAS domain handlers 可以读取受权 refs并写 MAS-owned truth/receipt surface，但不得创建通用 workspace/platform authority。

## 验收

- OPL 能解析 descriptor、pack、当前 V2 action catalog 与 schemas；
- OPL 能解析 runtime requirement profile；
- MAS import 不依赖 checkout path mutation；
- generated interfaces 不依赖 repo-local installer/workspace initializer；
- runtime/paper/readiness claim 仍由 fresh live/readback/owner evidence 证明。

## 相关入口

- [Project](../docs/project.md)
- [Architecture](../docs/architecture.md)
- [Contracts](../contracts/README.md)
- [Runtime boundary](../docs/runtime/runtime_boundary.md)
