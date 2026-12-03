# Med Auto Science (MAS)

医学研究领域智能体（`opl.package.v2`，`identity.id=mas`），覆盖选题、文献证据、统计分析、手稿撰写、同行审稿、返修与投稿交付，共享底座为 `mas-scholar-skills`。

## 核心边界与验证
- **单一包真源**：包身份与宿主贡献由 `opl-package.json` 声明，阶段编排由 `agent/stages/manifest.json` 声明，不维护周期性定检或无消费治理契约。
- **本地编辑自由**：研究数据说明、手稿草稿、图表与回复信允许研究者直接手工修订，不设防用户编辑的本地哈希锁。
- **验证入口**：运行 `bash scripts/verify.sh source`。
