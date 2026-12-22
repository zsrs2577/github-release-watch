# Agent 固定工作流

- 工作语言：简体中文。
- 开发分支：`dev-dev`（仅本地，不推送）；`dev` 只做里程碑合并与版本提升；`main` 仅大版本里程碑。
- 版本同步四处：`VERSION.md`、`backend/pyproject.toml`、`backend/uv.lock`、`frontend/package.json`/`package-lock.json`。
- 提交前必须通过：`cd backend && uv run pytest`、`cd frontend && npm run type-check && npm run build`、`backend/.venv/bin/python backend/tests/regression/test_version_sync.py`。
- **发布已长期授权**：用户明确表示「后面推送 github 仓库并且触发 cicd 之类的操作，不需要我审核了，写入固定工作流程里面」。因此测试通过后，**不需要再询问用户确认**，直接提交、合并、推送 `dev`、等待并验证 GitHub Actions、拉取 CI 镜像替换本地测试容器、同步 `dev-dev` 并记录发布验证。
- 约束：只 `git add` 本次相关文件；不推送 `dev-dev`；不得跳过测试或部署未通过 CI 的镜像；密钥/TOTP/密码不得进入日志、提交或回复。
- 完整发布步骤与分支规则见 `docs/DEVELOPMENT.md` 第 8 节、`VERSION.md`。
