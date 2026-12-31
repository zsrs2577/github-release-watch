# 文档索引

- [PROJECT_INIT.md](PROJECT_INIT.md) — 设计与实现说明 v0.2：架构、认证与 GitHub OAuth、数据模型、
  设置项、抓取/调度/LLM 流程、前端页面、部署与 CI/CD、安全与实施阶段。
- [ARCHITECTURE.md](ARCHITECTURE.md) — **可复刻的前后端架构与通用设计**：分层、运行时装配、数据层与迁移、
  设置系统、任务调度、前端架构、API 约定、部署与 CI、常见坑；并给出新项目「账号密码 + 用户权限分割」
  认证方案（参考 OpenList 基础设计）。
- [API.md](API.md) — REST API 契约：认证、设置、GitHub OAuth、仓库、版本、复核、报告、搜索、
  运行记录、状态、审计日志与静态托管约定。
- [DEVELOPMENT.md](DEVELOPMENT.md) — 本地环境准备、运行/测试命令、CLI、环境变量与版本分支流程。
- [部署说明](../deploy/README.md) — Compose、GHCR 镜像拉取、代理、数据卷、升级与备份。
- [版本规则](../VERSION.md) — 分支模型、版本更迭逻辑、四处版本文件与变更记录。
