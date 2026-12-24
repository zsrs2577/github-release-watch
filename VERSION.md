# 版本更新文件

当前版本：**0.50.1**（dev-dev 分支，0.50.x 开发线）

> 本文件的版本管理规则继承自同作者的 Self-Live-Recorder 与
> Self-Bilibili-Follow-And-Favorite 项目（三位版本号 / 开发线 /
> `main`-`dev`-`dev-dev` 分支模型），并按本项目「backend/ + frontend/ + deploy/」
> 的分目录布局做了路径适配。
> **版本号以 `backend/pyproject.toml` 为唯一硬编码来源**，本文件、`backend/uv.lock`
> 与 `frontend/package.json` 跟随同步。

## 分支规则（版本号三位 x.y.z ↔ 分支）

| 分支 | 归属 | 版本号位 | 说明 |
|---|---|---|---|
| `main` | 远端 | `X.0.0` | 主版本，里程碑发布（v1.0.0 为第一个正式版）；当前停留于初始脚手架提交 |
| `dev` | 远端 | `X.Y.0` | 次版本，**只做对 `dev-dev` 的合并与版本提升**，不做实际修改 |
| `dev-dev` | **仅本地** | `X.Y.Z` | 修订/开发步进，**唯一活跃开发分支**，每个提交递增 Z；**不上云** |

> **当前状态（2026-12-20）**：仓库已恢复 public；`main` 仍停留于初始脚手架提交 `ecf7f1c`；
> `dev` 已合并 `0.1.x`、`0.2.x`、`0.3.x`、`0.4.x`、`0.5.x`、`0.6.x`、`0.7.x`、`0.8.x`、`0.9.x`、`0.10.x`、`0.11.x`、`0.12.x`、`0.13.x`、`0.14.x`、`0.15.x`、`0.16.x`、`0.17.x` 与 `0.18.x` 开发线（`0.4.2` 新增
> GitHub OAuth 配置教程子路由与设置页入口，`0.4.3` 修复网络请求期间占用 SQLite 写锁导致页面卡死的缺陷，
> `0.5.2` 新增待审队列自动通过与设置页右侧悬浮树形目录，`0.6.2` 新增失败审核自动重试，`0.7.2` 修复
> OAuth token 过期导致抓取 API 401 的问题并支持 refresh token 自动续期，`0.8.2` 新增正文缺失有上限
> 自动重取、耗尽转人工审核与空白版本禁止自动通过，`0.9.2` 新增审核任务记录可见性，`0.10.2` 将仓库
> 详情页的最近运行移到基线/版本时间线下方，`0.11.2` 修复原文更新后旧审核不失效的问题，`0.12.2`
> 新增审核时自动生成版本概要并在结构化审核结果上方展示，`0.13.2` 仓库卡片 owner/repo 可直接跳转
> GitHub 仓库，`0.14.2` 仓库卡片精简、支持分组折叠与项目图标，`0.15.2` 版本时间线条目内嵌小字号
> 版本概要，`0.16.2` 分组支持上移/下移排序、项目图标支持官网抓取/图片链接/本地上传/Iconify 图标库，
> 仓库新增官网地址与卡片跳转图标，`0.17.2` 分组与仓库卡片均用上下箭头单步排序并写入固定发布工作流，
> `0.18.2` 修复版本号规则重置导致的最近版本/时间线错位，`0.19.2` 登录密码与 TOTP 输入框兼容
> Bitwarden 自动填充，`0.20.2` 仓库卡片图标移到仓库名与 `owner/repo` 左侧，`0.21.2` SVG 图标
> 清洗保留安全 CSS 颜色，`0.22.2` 详情页改为原路返回并保持待审/搜索/运行列表筛选状态），版本号
> 提升至 `0.23.0` 并推送远端触发 GitHub Actions；GHCR 镜像公开可匿名拉取；0.23.2 自动通过忽略项目
> 风险标记、置信度只衡量审核忠实度；0.24.2 发布说明为空壳时改用 commit 描述补充审核；0.25.2 安装包
> 挑选与仓库简介；`dev-dev` 从 `0.50.2` 继续本地步进（不推送）。
> 推送 `dev` / `main`、触发/等待 CI/CD、拉取镜像替换本地容器为**已获长期授权的固定工作流，不再逐次
> 确认**（见 `AGENTS.md`、`docs/DEVELOPMENT.md` 8.3）；本次推送依据用户「审核如果是固定且已知的失败，要自动重试、
> 不能等」「分析并修复 12-19 抓取失败」「空白版本需有重试上限后转人工审核、不得自动通过」以及
> 「审核任务 #229 在界面看不到记录」「最近运行放到基线下面」「明明有原文但审核没变化」
> 「在结构化审核上面增加一个版本概要，审核时顺便自动总结核心概要」「仓库卡片下面的
> owner/repo 直接跳转到对应 GitHub 仓库」，以及「精简卡片和宽度、增加分组折叠、新增仓库可设置分组、
> 未分组不可删除、卡片可手动导入项目图标」以及「版本概要应以小一号字放在版本时间线条目内，便于
> 快速查看」「分组可上移下移排序、图标支持官网自动抓取/图标链接缓存/本地上传/图标库、编辑可设置
> 官网地址并在仓库名旁显示跳转小图标」「排序按钮用上下箭头、一次调整一位」「后续推送 GitHub/
> 触发 CI/CD 不需要用户审核，写入固定工作流程」「检查当前数据，出现严重仓库错位」的需求，沿用其
> 「新容器通过 dev/main CI/CD 镜像制作并直接替换」的指示执行。

> ⚠️ 任何 git 提交/推送之前，**必须先在 git 操作前同步更新本文件及下方所有涉及版本号的文件**。

## 分支职责

- **`dev-dev` 是唯一活跃开发分支** —— 所有实际修改（源码、依赖、测试、文档、版本号文件）
  都在 `dev-dev` 进行，稳定后合并回 `dev`。
- **`dev` 只做合并，不做实际修改** —— 只承载「`dev-dev` 合并回 `dev`」的 merge 提交，
  以及随之而来的版本提升 chore 提交。
- **`main` 只在里程碑更新** —— 由 `dev` 合并而来；v1.0.0 为第一个正式版，之后
  v2.0.0、v3.0.0 等主版本同样只在里程碑时推进。

**推送规则**：只有 `main` / `dev` 推送远端；**推送 GitHub、触发/等待 CI/CD、拉取 CI 镜像替换本地容器为已获用户长期授权的固定发布工作流，不再逐次确认**（见 `docs/DEVELOPMENT.md` 8.3）。
**`dev-dev` 不上云** —— 只存在于本地，既不该被推送，也不该有远端分支。

## 版本更迭逻辑（开发线模型）

以**次版本号**界定一条开发线：

```
0.50.x（当前）→ 1.0.x（第一个正式版）→ 1.1.x → …
```

1. **dev-dev 逐提交步进**：每个提交末尾携带版本号，修订位逐提交递增
   （`v0.1.0` → `v0.1.1` → `v0.1.2` …）。
2. **开发线收尾合并回 dev**：chore 提交将版本提升至下一条开发线起点 `X.Y.0`，提交信息固定格式：
   `版本号提升至 X.Y.0 - dev-dev(vX.(Y-1).a~vX.(Y-1).b)合并回dev, 结束X.(Y-1).x步进, 进入X.Y.0开发线, uv.lock同步`
   （如 `v0.2.0`）。
3. **合并后 dev-dev 从 `X.Y.1` 继续步进**（如 dev 取走 `0.2.0` 后，dev-dev 从 `0.2.1` 继续）。
4. **main 仅在里程碑时更新**：v1.0.0（第一个正式版）及后续 v2.0.0 / v3.0.0 主版本，由 `dev` 合并而来。
5. **0.x 阶段说明**：进入正式版之前主版本号保持 0；`0.1.0` 是本项目的起始版本（种子提交）；
   `0.1.x`、`0.2.x`、`0.3.x`、`0.4.x`、`0.5.x`、`0.6.x`、`0.7.x`、`0.8.x`、`0.9.x`、`0.10.x`、`0.11.x`、`0.12.x`、`0.13.x`、`0.14.x`、`0.15.x`、`0.16.x`、`0.17.x`、`0.18.x`、`0.19.x`、`0.20.x`、`0.21.x`、`0.22.x`、`0.23.x`、`0.24.x`、`0.25.x`、`0.26.x`、`0.27.x`、`0.28.x`、`0.29.x`、`0.30.x`、`0.31.x`、`0.32.x`、`0.33.x`、`0.34.x`、`0.35.x`、`0.36.x`、`0.37.x`～`0.49.x` 开发线已收尾合并到 `dev`（当前 `0.50.0`），`main` 仍停留于初始脚手架提交，
   待 v1.0.0 里程碑时由 `dev` 合入。

## 提交规范

- **一个提交一次 patch 版本号递增**，且四处同步，缺一不可：
  1. `VERSION.md` —— 顶部「当前版本」+ 当前开发线标题下新增 changelog 条目；
  2. `backend/pyproject.toml` —— `[project].version`；
  3. `backend/uv.lock` —— 改完 `backend/pyproject.toml` 后在 `backend/` 执行 `uv lock` 同步；
  4. `frontend/package.json` —— 前端版本号（与项目版本保持一致）。
- 提交信息带类型前缀（`feat:` / `fix:` / `docs:` / `test:` / `refactor:` / `chore:`），
  末尾携带版本号（如 `(v0.1.1)`）。
- 只 `git add` 本次实际改动的文件，**严禁 `git add -A` / `git add .`**。

## 涉及版本号的文件清单

| 序号 | 文件 | 位置 | 修改点 |
|---|---|---|---|
| 1 | `VERSION.md`（本文件） | 仓库根 | 当前版本号 + 变更记录 |
| 2 | `backend/pyproject.toml` | `backend/` | `[project].version`（唯一硬编码版本源） |
| 3 | `backend/uv.lock` | `backend/` | 包版本元数据（改 `backend/pyproject.toml` 后执行 `uv lock` 自动同步） |
| 4 | `frontend/package.json` | `frontend/` | 前端版本号（与项目版本保持一致） |

- **版本升级操作**：改 `VERSION.md` → 改 `backend/pyproject.toml` → 改 `frontend/package.json`
  → 在 `backend/` 执行 `uv lock` → 提交。
- **自动校验**：`backend/tests/regression/test_version_sync.py` 断言四处版本一致、变更条目唯一、
  头部版本等于最大条目、条目归属与「当前开发线」标题一致；改完版本号后跑一次：

  ```bash
  backend/.venv/bin/python backend/tests/regression/test_version_sync.py
  ```

- **本地临时目录**：`temp/` 用于存放参考库克隆等本地资料，已在 `.gitignore` 中忽略，
  **不进入版本库**。

## 版本变更记录

### 0.50.x（当前开发线）

- **0.50.1**（dev-dev）：**0.50.0 发布验证与可配置长按时长实测**。

  · `dev` 0.50.0 已推送（`fc31a62`）；GitHub Actions 运行 `51624158127` 成功；GHCR 镜像
    `ghcr.io/zsrs2577/github-release-watch:0.50.0` digest 为
    `sha256:eccefc398b1c94140b7eb040c9be3b8d28904ef3661bf8b7f65bc76cfe3b996f`；
  · 测试容器升级 0.50.0：`/healthz` 0.50.0、healthy、日志 0 错误；
  · 线上实测默认 300ms：按住 180ms 不弹、450ms 弹出「一次移动多位」，面板提示「按住 ↑ / ↓ 按钮
    0.3 秒 可打开此面板」；设置页「仓库与调度」显示「排序按钮长按时长」默认 300 毫秒；
  · 设置页改为 800 并保存后立即生效：按住 450ms 不弹、950ms 弹出，面板提示同步变为「0.8 秒」；
    验证后恢复默认 300；页面无 JS 错误；
  · 后端 239 项测试、前端 type-check/build 通过；版本 0.50.1。

- **0.50.0**（dev）：**结束 0.49.x 开发线，合并 dev-dev 并进入 0.50.0**。

  · 排序按钮长按时长改为可配置设置项 `repo_move_long_press_ms`（默认 300 毫秒，范围 100–2000），
    位于设置页「仓库与调度」，保存后立即生效；
  · 按钮悬停提示、「一次移动多位」面板说明文案与按压光圈动画时长均随该设置动态变化；
  · 包含 0.49.x 全部改动（纯左侧栏布局、卡片文本压缩、长按多步排序等）；
  · 后端 239 项测试、前端 type-check/build、Playwright 默认与自定义阈值实测通过；版本号提升至 0.50.0。

### 0.49.x

- **0.49.2**（dev-dev）：**排序按钮长按时长改为可配置设置项（默认 0.3 秒）**。

  · 仓库页卡片 ↑/↓ 排序按钮弹出「一次移动多位」面板的长按阈值从固定 1 秒改为可配置：

  · 新增设置项 `repo_move_long_press_ms`（整数，默认 **300**，范围 100–2000 毫秒），位于设置页

    「仓库与调度」分组；保存后立即生效（阈值以 getter 传入组合函数，无需刷新页面）；

  · 前端 `useLongPress` 支持 `number | Ref<number> | (() => number)` 阈值，非法或小于 100 的

    值回退默认 300ms；`DEFAULT_LONG_PRESS_MS` 导出供卡片与仓库页共用；

  · 卡片按钮悬停提示与「一次移动多位」面板说明文案按当前阈值动态显示（如「0.3 秒」「0.6 秒」）；

    按压进度光圈动画时长改用 CSS 变量 `--grw-press-ms`，与阈值保持一致；

  · 后端设置规格、前端字段定义与 `SettingsValues` 类型同步；单元测试设置键总数 50 → 51，

    集成测试新增默认值断言与越界校验（50、2001、300.5 均返回 422）；

  · 后端 239 项测试、前端 type-check/build、Playwright 实测：默认 300ms 下按住 150/250ms 不弹、

    450ms 弹出；设置改为 600ms 后 450ms 不弹、750ms 弹出；短按仍为单步移动；无 JS 错误。

- **0.49.1**（dev-dev）：**0.49.0 发布验证与纯左侧栏布局实测**。

  · `dev` 0.49.0 已推送（`75ad98e`）；GitHub Actions 运行 `51605391014` 成功；GHCR 镜像
    `ghcr.io/zsrs2577/github-release-watch:0.49.0` digest 为
    `sha256:63139477f814de9be8867dbb5ca636c466444491c61a02d911c85ca0ac45f7b0`；
  · 测试容器升级 0.49.0：`/healthz` 0.49.0、healthy、日志 0 错误；
  · 线上实测（1600×1000）：横向顶栏数量为 0；左侧栏 236×1000 全高，顶部为图标 + 项目名 +
    「版本监控与中文审核整理」，中部导航 8 项，底部依次为二次验证状态、前后端版本（一行）、退出登录；
    仓库页与总览页均直接从页面自身的标题开始，无重复品牌/标题；页面无 JS 错误；
  · 窄屏（420px）实测：左侧栏隐藏、移动栏可见（项目名 + 验证状态），抽屉可展开完整导航；
  · 后端 236 项测试、前端 type-check/build 通过；版本 0.49.1。

- **0.49.0**（dev）：**结束 0.48.x 开发线，合并 dev-dev 并进入 0.49.0**。

  · 全局布局改为纯左侧栏：移除横向顶栏，品牌/导航/二次验证状态/前后端版本/退出登录统一收在左侧栏；
  · 窄屏保留细窄移动栏 + 抽屉导航；设置页吸顶偏移同步调整；
  · 包含 0.48.x 全部改动（仓库卡片文本压缩、长按多步排序等）；
  · 后端 236 项测试、前端 type-check/build、Playwright 桌面与窄屏实测通过；版本号提升至 0.49.0，uv.lock 同步。

### 0.48.x

- **0.48.2**（dev-dev）：**整理全局布局：去掉横向顶栏，融合为纯左侧栏**。

  · 原布局同时有横向顶栏（项目名 + 页面标题 + 验证状态 + 版本 + 退出）与左侧栏（项目名 + 导航 +
    版本 + 退出），品牌与版本重复出现、页面标题与各页 `PageHeader` 重复，观感杂乱；
  · 移除横向顶栏：侧栏顶部为图标 + 项目名 + 副标题，中部为分组导航，底部为二次验证状态、
    前后端版本（合并一行）与退出登录；页面标题只保留各页自身的 `PageHeader`；
  · 侧栏改为全高（`height: 100vh`、`top: 0` 吸顶），内容区更宽；设置页工具条与右侧目录、
    以及目录滚动定位的吸顶偏移同步去掉顶栏高度；
  · 窄屏（≤960px）隐藏侧栏后新增细窄移动栏（菜单按钮 + 项目名 + 验证状态），抽屉保留完整导航；
  · 后端 236 项测试、前端 type-check/build、Playwright 桌面（无顶栏、侧栏 236×1000、导航/状态/
    退出齐全）与窄屏（侧栏隐藏、移动栏可见、抽屉导航可打开）实测通过。

- **0.48.1**（dev-dev）：**0.48.0 发布验证与卡片压缩/长按实测**。

  · `dev` 0.48.0 已推送（`205cf46`）；GitHub Actions 运行 `51597185029` 成功；GHCR 镜像
    `ghcr.io/zsrs2577/github-release-watch:0.48.0` digest 为
    `sha256:81f08fd34bcbd62c27221f0776ce688eb71ff831945188a832a0a44830adb993`；
  · 测试容器升级 0.48.0：`/healthz` 0.48.0、healthy、日志 0 错误；
  · 线上实测：三个仓库的 `owner/repo` 均单行显示（长名中间省略），「最近版本」为版本号 + 紧凑日期，
    「上次/下次检查」合并为一行两个胶囊，卡片高度统一 183px；
  · 线上长按 ↑ 1.25 秒成功弹出「一次上移多位」面板，提示「将移动到第 1 位（共 3 位，最多可移动 1 位）」，
    页面无 JS 错误；本地已验证位数记忆（3）与短按仍为单步移动；
  · 后端 236 项测试、前端 type-check/build 通过；版本 0.48.1。

- **0.48.0**（dev）：**结束 0.47.x 开发线，合并 dev-dev 并进入 0.48.0**。

  · 仓库卡片文本压缩：长 `owner/repo` 中间省略、最近版本紧凑日期、上次/下次检查合并一行并悬停显示完整时间与相对时间；
  · ↑/↓ 排序支持长按 1 秒打开「一次移动多位」面板，位数记忆在 localStorage；后端 move/free-move 支持 `steps`；
  · 包含 0.47.x 全部改动（仓库页四种视角、全局自由排序等）；
  · 后端 236 项测试、前端 type-check/build、Playwright 实测通过；版本号提升至 0.48.0，uv.lock 同步。

### 0.47.x

- **0.47.2**（dev-dev）：**仓库卡片文本压缩与长按多步排序**。

  · `owner/repo` 过长时中间省略（悬停提示完整地址），不再折行；「最近版本」只显示版本号 +
    紧凑日期（`MM-DD HH:mm`，悬停显示完整时间）；「上次检查」「下次检查」合并为一行两个
    胶囊标签，只显示紧凑日期，悬停提示完整时间与「X 时 X 分 X 秒后」相对时间；
  · 卡片高度从多种规格统一为 183px，不再因长仓库名/长相对时间跳变；
  · ↑/↓ 排序按钮支持长按 1 秒打开「一次移动多位」面板：可输入 1–500 位，越界自动贴边，
    位数记忆在 localStorage（`grw:repo-move-steps`），下次长按自动填入；短按仍为单步；
  · 后端 `POST /api/repos/{id}/move`、`/free-move` 新增 `steps` 参数（1–500），`steps=1` 保持原
    「到边界不移动」语义，多步越界贴边；审计日志记录 `steps`；
  · 新增多步移动集成测试（组内 3 步、5 步越界、单步边界、自由排序跨分组、非法 steps 422）；
  · 后端 236 项测试、前端 type-check/build、Playwright 实测（长按弹窗、记忆、短按单击、悬停提示）通过。

- **0.47.1**（dev-dev）：**0.47.0 发布验证与仓库页视角实测**。

  · `dev` 0.47.0 已推送（`e8a42cd`）；GitHub Actions 运行 `51579559920` 成功；GHCR 镜像
    `ghcr.io/zsrs2577/github-release-watch:0.47.0` digest 为
    `sha256:56459fbc4b2b6eb1df7991245c1ce1320aed8c4260c41edfd211fe025bb9b572`；
  · 测试容器升级 0.47.0：`/healthz` 0.47.0、healthy、日志 0 错误；迁移 0009 已在容器库上执行；
  · 线上实测：视角按钮顺序为「自由排序 / 分组视角 / 最近更新 / 最新添加」，位于「刷新」左侧并与
    右侧按钮一起靠右；默认选中「自由排序」且 URL 不带 `view` 参数（淡蓝高亮）；切换到其余视角
    分别写入 `?view=group/updated/added`，排序结果正确（最近更新/最新添加顺序均与数据一致）；
    页面无 JS 错误；
  · 本地 Playwright：自由排序下 ↑ 可跨分组调整并持久化；刷新后保留视角；直接访问带 `view` 参数
    的链接同步选中；四个视角的卡片与分组标题渲染正常；
  · 后端 235 项测试、前端 type-check/build 通过；版本 0.47.1。

- **0.47.0**（dev）：**结束 0.46.x 开发线，合并 dev-dev 并进入 0.47.0**。

  · 仓库页四种视角：自由排序（默认）/ 分组视角 / 最近更新 / 最新添加，视角写入 URL query 并记忆；
  · 自由排序忽略分组，新增 `repos.free_sort_order` 与 `POST /api/repos/{id}/free-move` 跨分组调序；
  · 包含 0.46.x 全部改动（安装包跨版本聚合、批量空正文优先补旧失败版本、仓库卡片错误折叠等）；
  · 后端 235 项测试、前端 type-check/build、Playwright 实测通过；版本号提升至 0.47.0，uv.lock 同步。

### 0.46.x

- **0.46.2**（dev-dev）：**仓库页四种视角与全局自由排序**。

  · 页头新增视角切换（自由排序 / 分组视角 / 最近更新 / 最新添加），位置在「刷新」左侧、
    与右侧按钮整体靠右对齐，选中项淡蓝高亮；默认「自由排序」；
  · 视角写入 URL query（`view`，默认 free 时省略）并记忆到 localStorage，浏览器前进/后退与
    直接访问带参数链接都会同步；
  · 自由排序忽略分组：新增迁移 `0009_repo_free_sort_order` 与 `repos.free_sort_order`，
    新增 `POST /api/repos/{id}/free-move` 跨分组单步调序，删除仓库后自动压缩序号；
    组内 `sort_order` 与「分组视角」互不影响；
  · 分组视角按组归拢、组内调序；最近更新按最新版本发布时间倒序；最新添加按仓库创建时间倒序；
    扁平视角卡片标注所属分组名；
  · 仓库卡片抽成 `RepoCard.vue` 复用，卡片操作按钮压缩以保持单行；
  · 后端 235 项测试（新增自由排序跨分组用例）、前端 type-check/build、Playwright 四种视角与
    路由参数实测通过。

- **0.46.1**（dev-dev）：**0.46.0 发布验证与安装包跨版本聚合实测**。

  · `dev` 0.46.0 已推送（`d450cd4`）；GitHub Actions 运行 `51564675528` 成功；GHCR 镜像
    `ghcr.io/zsrs2577/github-release-watch:0.46.0` digest 为
    `sha256:457d0533f6052e8a7b4bb1842f06a789d8bb9ec824a601edefdb4e1be87c9ba0`；
  · 测试容器升级 0.46.0：`/healthz` 0.46.0、healthy、日志 0 错误；
  · 线上实测：`hua0512/rust-srec` 的「最新安装包」返回 5 条（Windows EXE/MSI/便携包 +
    Ubuntu/Debian 安装包/AppImage），每条标注来源版本并可跳转，页面无错误；
    `binaricat/Netcatty` 同样按 Windows/Linux 各取最新；无安装包的仓库显示空提示；
  · 跨版本行为由集成测试覆盖（Windows 来自 v1.0.0、Linux 来自 v1.1.0，且不回落旧包）；
  · 后端 234 项测试、前端 type-check/build 通过；版本 0.46.1。

- **0.46.0**（dev）：**结束 0.45.x 开发线，合并 dev-dev 并进入 0.46.0**。

  · 仓库「最新安装包」按平台/架构跨全部已获取版本各取最新一条，不同平台可来自不同版本，
    界面标注来源版本；某个目标没有匹配包时不显示对应链接；
  · 包含 0.45.x 全部改动（批量空正文优先补旧失败版本、仓库卡片错误折叠标注、Tag 无正文兜底等）；
  · 后端 234 项测试、前端 type-check/build、Playwright 实测通过；版本号提升至 0.46.0，uv.lock 同步。

### 0.45.x

- **0.45.2**（dev-dev）：**仓库「最新安装包」按平台/架构跨全部版本取最新**。

  · 原逻辑只取“最新一个带安装包的版本”，若最新版本的 Windows 包已更新、Linux 包仍留在旧版本，
    Linux 链接会缺失或指错；
  · 改为按 `package_targets` 的每个平台 + 架构分别扫描全部已获取版本，各取最新一条安装包；
    不同平台允许来自不同版本，界面在每个包下方标注实际来源版本并可直接跳转；
  · 某个目标在所有记录中都没有匹配包时不显示对应链接；全部目标都没有时显示空提示；
  · 新增跨版本聚合测试（Windows 来自 v1.0.0、Linux 来自 v1.1.0）；后端 234 项测试、
    前端 type-check/build、Playwright 实测通过。

- **0.45.1**（dev-dev）：**0.45.0 发布验证与批量空正文优先级实测**。

  · `dev` 0.45.0 已推送（`981692d`）；GitHub Actions 运行 `51553881602` 成功；GHCR 镜像
    `ghcr.io/zsrs2577/github-release-watch:0.45.0` digest 为
    `sha256:cc048c93162e80be00beb6467ebcb5a335a6fa8f89296afd02aaedf0e77d247e`；
  · 测试容器升级 0.45.0：`/healthz` 0.45.0、healthy、日志 0 错误；
  · 真实仓库复现验证（临时实例 + 真实 OAuth token，预置与线上相同的失败记录）：
    `ungoogled-chromium-windows 153.0.8010.36-1.1` 修复前因 20 个更新空正文版本占满配额而
    永远补不到；修复后一次抓取 270 个版本即补到 `Install Windows SDK 10.0.28000.0 in CI (#635)`，
    `raw_body` 45 字符、`body_source=commit`、`has_body=true`；
  · 后端 233 项测试、前端 type-check/build 通过；版本 0.45.1。

- **0.45.0**（dev）：**结束 0.44.x 开发线，合并 dev-dev 并进入 0.45.0**。

  · 修复批量空正文仓库中旧失败版本长期补不到正文：存量失败版本优先、按上次尝试时间轮转，
    单轮上限提高到 50（匿名 API 8 条），避免持续新增的空正文版本挤占配额；
  · `ungoogled-chromium-windows 153.0.8010.36-1.1` 真实复现验证成功，补到页面上的 commit 说明；
  · 包含 0.44.x 全部改动（仓库卡片错误折叠标注、Tag/空正文 commit 说明兜底等）；
  · 后端 233 项测试、前端 type-check/build 通过；版本号提升至 0.45.0，uv.lock 同步。

### 0.44.x

- **0.44.2**（dev-dev）：**修复批量空正文仓库中旧失败版本长期补不到正文**。

  · 根因：每轮 tag/commit 说明补全上限 20 且新版本优先。`ungoogled-chromium-windows`
    226 个 release 中 225 个正文为空，目标版本前有整整 20 个更新的空正文版本占满配额，
    旧的失败记录永远轮不到；
  · 调整优先级：已因「正文为空」失败的存量版本优先（按上次尝试时间从早到晚轮转），然后
    新发现版本，最后 backfill 空正文版本；单轮上限提高到 50，匿名 API 收紧到 8，兼顾
    批量修复与限流；
  · 真实仓库复现验证：`153.0.8010.36-1.1` 一次抓取后补到 `Install Windows SDK 10.0.28000.0 in CI (#635)`，
    `raw_body` 45 字符、`body_source=commit`、`has_body=true`；
  · 新增「旧失败版本优先于 60 个新空版本」回归测试；后端 233 项测试通过；文档补充优先级与上限说明。

- **0.44.1**（dev-dev）：**0.44.0 发布验证与仓库卡片错误折叠实测**。

  · `dev` 0.44.0 已推送（`2ab2909`）；GitHub Actions 运行 `51540216955` 成功；GHCR 镜像
    `ghcr.io/zsrs2577/github-release-watch:0.44.0` digest 为
    `sha256:70c67f542c30d3fa700bbf524804a1351a8ad58a44a70f4c0f38c9ef7b47d466`；
  · 测试容器升级 0.44.0：`/healthz` 0.44.0、healthy、日志 0 错误；
  · 线上 Playwright 实测：仓库卡片右上角显示「错误 ▾」小标注，默认不渲染整块红色错误提示；
    点击后展开完整「最近错误」详情，与「已启用」「待审」并排展示，页面无错误；
  · 本地 Playwright 实测：再次点击可收起，卡片默认高度不被错误撑高；错误恢复后展开状态自动清除；
  · 后端 232 项测试、前端 type-check/build 通过；版本 0.44.1。

- **0.44.0**（dev）：**结束 0.43.x 开发线，合并 dev-dev 并进入 0.44.0**。

  · 仓库卡片错误提示改为右上角「错误 ▾」折叠标注：默认不摊开整块红色错误提示，点击展开完整错误详情、再次点击收起；错误恢复后自动清除展开状态；
  · 包含 0.43.x 全部改动（Tag/空正文 commit 说明兜底、LLM 禁止审核时段等）；
  · 后端 232 项测试、前端 type-check/build、Playwright 实测通过；版本号提升至 0.44.0，uv.lock 同步。

### 0.43.x

- **0.43.2**（dev-dev）：**仓库卡片错误提示改为右上角折叠标注**。

  · 仓库卡片不再直接摊开整块「最近错误」红色提示，改为右上角「错误 ▾」小标注（与「已启用」「待审」并排），点击展开完整错误详情、再次点击收起；
  · 仓库列表刷新时只保留仍存在错误的展开状态，错误恢复后不会在下次出错时自动展开；
  · 前端 type-check/build、Playwright 实测（默认不展开、点击展开、再次点击收起、无页面错误）通过；后端 232 项测试通过。

- **0.43.1**（dev-dev）：**0.43.0 发布验证与 tag/commit 说明兜底实测**。

  · `dev` 0.43.0 已推送（`29e4ea6`）；GitHub Actions 运行 `51529382512` 成功；GHCR 镜像
    `ghcr.io/zsrs2577/github-release-watch:0.43.0` digest 为
    `sha256:6c3a5c1f721d1707a98b4dcf1430982e29e349fc2dc33e056868c138d5299713`；
  · 测试容器升级 0.43.0：`/healthz` 0.43.0、healthy；
  · 真实 GitHub 端到端验证（临时实例 0.43.0 + 真实 OAuth token）：
    `RoutineMiku/apkstart v0.5.4`（仅 tag 无 release）首次抓取得到 `raw_body` 424 字符、
    `body_source=commit`、`has_body=true`，正文为 `fix(ci): 让缩放换算测试可在无 Electron
    二进制的 CI 环境运行…`；`biliup/biliup v1.1.9`（release body 为空）得到 `raw_body` 392
    字符、`body_source=commit`、`has_body=true`，正文为 `Refactor models and context for
    streamer separation…`，与 GitHub 页面显示一致；
  · 存量「正文为空」失败记录恢复路径由集成测试覆盖；
  · 后端 232 项测试、前端 type-check/build 通过；版本 0.43.1。

- **0.43.0**（dev）：**结束 0.42.x 开发线，合并 dev-dev 并进入 0.43.0**。

  · 修复 Tag-only / 空 Release 正文获取失效：release 正文为空时，从 tag 对应 commit message
    （annotated tag 优先取 tag message）补充正文，标记 `body_source=commit`；
  · 覆盖新版本、backfill 任务与因「正文为空」审核失败（重试耗尽）的存量记录，下一轮定时抓取
    或「重新获取正文」即可自动恢复；每轮最多 20 条；GitHub 侧确无说明时保持为空；
  · 前端正文来源新增「Tag/Commit 说明」；
  · 包含 0.42.x 全部改动（LLM 禁止审核时段、审核失败分类等）；
  · 后端 232 项测试、前端 type-check/build 通过；版本号提升至 0.43.0，uv.lock 同步。

### 0.42.x

- **0.42.2**（dev-dev）：**修复 Tag-only / 空 Release 正文获取失效（GitHub 页面有字但系统取不到）**。

  · 根因：GitHub 在 release 正文为空时（只有 tag 或 release body 为空）页面展示的是该 tag 对应
    的 commit message；此前发现链路只读 release body/atom/CHANGELOG，空正文会反复重取同一结果，
    重试耗尽后转人工失败；
  · `github.fetch_tag_commit_message`：调用 `GET /repos/{owner}/{repo}/commits/{tag}` 取 commit
    message；commit 说明为空或过短时再查 annotated tag 的 `git/ref/tags` + `git/tags`，优先更完整的
    tag message；正文截断到 20,000 字符；
  · `fetcher.resolve_missing_tag_bodies`：在版本发现后、入库前为空正文版本补抓 tag/commit 说明，
    写入 `raw_body` 并标记 `body_source=commit`；每轮最多 20 条，网络请求前释放 SQLite 写事务；
    覆盖新版本、`backfill` 任务以及此前因「正文为空」审核失败（重试耗尽）的版本，存量失败记录
    在下一轮定时抓取或「重新获取正文」后自动恢复并重新入审核；GitHub 侧确实没有任何说明时保持为空；
  · 前端正文来源新增「Tag/Commit 说明」；文档更新 `body_source` 枚举；
  · 新增 10 项测试（unit + integration，覆盖 tag-only、空 body release、annotated tag、失败恢复、
    无说明保持空、截断、特殊 tag 名转义）；真实 GitHub 验证两个反馈链接的正文均可取到；
  · 后端 232 项测试、前端 type-check/build 通过。

- **0.42.1**（dev-dev）：**0.42.0 发布验证与禁止审核时段实测**。

  · `dev` 0.42.0 已推送（`d51b38f`）；GitHub Actions 运行 `51395154541` 成功；GHCR 镜像
    `ghcr.io/zsrs2577/github-release-watch:0.42.0` digest 为
    `sha256:85d7d5e88f172f582c8a819d77c677e3fd00d0880fc1232605b7a03dc56d2e62`；
  · 测试容器已升级 0.42.0：`/healthz` 0.42.0、healthy、日志 0 错误；
  · 线上实测：`/api/settings` 的 `meta.timezone` 返回 Asia/Shanghai、UTC+08:00、
    与容器一致；设置页显示「时区：Asia/Shanghai（UTC+08:00）· 当前 … · 当前允许审核」，
    编辑器 7 天卡片齐全；
  · 线上保存往返：开启开关 + 周一 00:00:00–08:00:00 保存成功，`/api/settings` 回读一致，
    `/api/status` 的 `scheduler.llm_quiet_hours` 同步为 `enabled=true`、`timezone=Asia/Shanghai`；
    随后恢复为关闭并清空时段，回读确认已复原；
  · 后端 222 项测试、前端 type-check/build 通过；版本 0.42.1。

- **0.42.0**（dev）：**结束 0.41.x 开发线，合并 dev-dev 并进入 0.42.0**。

  · LLM 禁止审核时段：按周一至周日分别配置、每天多时段、一键开关、支持同步到其他星期；
  · 语义为「不允许审核」：时段内 LLM 任务保持排队，结束后自动开始，抓取任务不受影响；
  · 时间按站点时区判定（默认与容器一致），只支持 00:00:00–24:00:00，不支持跨天；
  · 设置页明示时区名、UTC 偏移、容器时区与当前是否处于禁止时段；
  · 修复设置页无法保存对象型设置的问题；
  · 包含 0.41.0 审核失败分类与 0.40.x 全部改动；
  · 后端 222 项测试、前端 type-check/build 通过；版本号提升至 0.42.0，uv.lock 同步。

### 0.41.x

- **0.41.2**（dev-dev）：**LLM 禁止审核时段（峰谷错峰）**。

  · 新增设置 `llm_quiet_hours_enabled`（一键开关）与 `llm_quiet_hours`（周一至周日分别配置、
    每天最多 12 个时段）；关闭开关后时段配置完整保留，换模型/改 LLM 配置不影响已保存时段；
  · 语义为「不允许审核」的时段：调度器在 `_claim_jobs` 对 LLM 任务
    （`audit_release`/`release_packages`/`repo_about`/`repo_about_refresh`）跳过领取，任务保持
    `queued`，时段结束后自动开始；抓取类任务不受影响；
  · 时间按站点时区 `timezone`（默认与容器 `TZ`/`APP_TZ` 一致）判定，只支持 00:00:00–24:00:00、
    不支持跨天；开始必须早于结束、时段不得重叠，格式与范围由后端 `quiet_hours.normalize`
    与前端校验双重把关；
  · `/api/settings` 新增 `meta.timezone`（时区名、容器时区、UTC 偏移、是否一致、当前本地时间）
    与 `meta.quiet_hours`；`/api/status` 的 `scheduler.llm_quiet_hours` 返回
    `enabled/blocked/blocked_until/timezone/local_time/weekday`；重新审核接口返回
    `quiet_hours_blocked` 与 `quiet_hours_note`；
  · 前端设置页新增时段编辑器：一键开关、七天独立卡片（启用/多个时段/增删）、时区与 UTC 偏移
    明示、以及「同步到其他星期」面板（来源星期 + 目标星期多选、可同时复制启用状态、
    全选/清空/应用到周一至周五/清空全部时段）；
  · 修复设置页表单只接受原始类型导致对象型设置无法保存的问题；
  · 后端 222 项测试、前端 type-check/build 通过；本地 Playwright 实测编辑器、保存、刷新持久化。

- **0.41.1**（dev-dev）：**0.41.0 发布验证与失败分类实测**。

  · `dev` 0.41.0 已推送（`6a7798c`）；GitHub Actions 运行 `51373012647` 成功；GHCR 镜像
    `ghcr.io/zsrs2577/github-release-watch:0.41.0` digest 为
    `sha256:17ce55578c499261fb956d79933e283aa60f243a250509c5b5498c28617e4982`；
  · 测试容器已升级 0.41.0：`/healthz` 0.41.0、healthy、日志 0 错误；
  · 线上筛选实测：临时写入 3 条失败记录（空正文、LLM 上游 502、人工历史失败），
    `failed`=2（其中上游 502 那条被自动重试机制按设计重新入队转为 draft 并成功），
    `failed_missing_body`=1、`failed_other`=1、`failed_upstream`=0，与预期分类一致；
    卡片标签「审核失败 + 分类标签」、错误行 `[分类]` 前缀均正常，筛选下拉九项齐全，无页面错误；
  · 测试记录已全部清理（版本 123 / 审核 123 与验证前一致）；
  · 当前线上真实数据：approved 122、draft 1、failed 0，故失败分类暂无存量记录；
  · 后端 216 项测试、前端 type-check/build 通过；版本 0.41.1。

- **0.41.0**（dev）：**结束 0.40.x 开发线，合并 dev-dev 并进入 0.41.0**。

  · 审核失败原因分类：正文缺失 / LLM 请求配置异常 / 其他，接口与界面统一分类；
  · `GET /api/reviews` 支持 `failed_missing_body`、`failed_upstream`、`failed_other` 筛选，
    `failed` 仍为三类之和；`review_item` 与版本详情新增 `audit.failure_category`；
  · 待审队列筛选下拉拆分四档，卡片显示分类标签与 `[分类]` 错误前缀；
  · 包含 0.40.0/0.40.1 全部改动（audit_v4 提示词、误判与截断护栏、reaudit-suspicious CLI）；
  · 后端 216 项测试、前端 type-check/build 通过；版本号提升至 0.41.0，uv.lock 同步。

### 0.40.x

- **0.40.2**（dev-dev）：**审核失败原因分类**。

  · 新增 `backend/app/services/audit_failure.py`：把审核失败统一分为 `missing_body`（正文缺失/未获取）、
    `upstream`（LLM 请求、超时、网络、上游、响应异常、输出校验或截断失败、未配置、预算耗尽）、
    `other`（其余）；空正文优先归入正文缺失，即使错误文本是请求失败；
  · `GET /api/reviews` 新增 `status=failed_missing_body|failed_upstream|failed_other` 三种筛选，
    `failed` 仍返回三类之和；SQL 条件与 Python 判定共用同一套前缀常量，避免前后端不一致；
  · `review_item` 与 `audit_detail`（`/api/versions/{id}`）新增 `audit.failure_category` 字段；
  · 前端：待审队列筛选下拉拆成「审核失败（全部）/ 失败 · 正文缺失 / 失败 · LLM 请求/配置异常 /
    失败 · 其他原因」；卡片在「审核失败」标签右侧显示分类标签，错误行加 `[分类]` 前缀；
    版本详情失败告警标题显示分类；
  · 后端 216 项测试、前端 type-check/build 通过；本地 Playwright 实测：6 条失败记录分为
    正文缺失 2 / 上游异常 3 / 其他 1，三类筛选条数与标签一致，无页面错误。

- **0.40.1**（dev-dev）：**0.40.0 发布验证与审核修复实测**。

  · `dev` 0.40.0 已推送（`0a1999b`）；GitHub Actions 运行 `51354782001` 成功；GHCR 镜像
    `ghcr.io/zsrs2577/github-release-watch:0.40.0` digest 为
    `sha256:ad89c6e72a1561adc0cd0fc5ebe17589ff107709c9d10e23e7d1083285ddef23`；
  · 测试容器已升级 0.40.0：`/healthz` 0.40.0、healthy、日志 0 错误；生效提示词为
    `audit_v4` / `audit_schema_v4`，输入上限 80,000 字符；
  · 端到端实测（构造 130 条带 `@用户名` 的长发布说明）：`no_user_visible_changes=false`，
    整理出 10 条中文变更、confidence=high、prompt=audit_v4，不再误判为空；测试数据已清理；
  · 真实运行记录 `v0.4.0-alpha.1`：第 1 次输出 4096 tokens 被截断（finish_reason=length），
    自动精简重试后第 2 次成功产出 12 条变更（prompt=audit_v4、confidence=medium、无 error），
    验证截断重试链路在真实上游生效；
  · 线上既有 123 条审核扫描：疑似误判 0 条（`python -m app.cli reaudit-suspicious` dry-run 同为 0），
    历史数据无需批量重审；
  · 后端 214 项测试、前端 type-check/build 通过；版本 0.40.1。

- **0.40.0**（dev）：**结束 0.39.x 开发线，合并 dev-dev 并进入 0.40.0**。

  · 审核提示词升级 audit_v4：@用户名只删标记保留条目主体；无可见变更判定收紧并加输出自检；输出长度预算防止截断；
  · 服务端护栏：原文含多条变更却判无可见变更时自动纠正重试，仍误判则降置信度并禁止自动通过；截断输出自动精简重试；
  · 输入上限默认 40,000 → 80,000 字符，按行截断并提示模型剩余行数；
  · 新增 `python -m app.cli reaudit-suspicious [--apply]` 修复历史误判数据；
  · 包含 0.38.x/0.39.x 全部改动（分页修复、全部记录页、待审按钮右侧化等）；
  · 后端 214 项测试、前端 type-check/build 通过；版本号提升至 0.40.0，uv.lock 同步。

### 0.39.x

- **0.39.2**（dev-dev）：**修复「无可见变更」误判与长原文输出截断**。

  · 诊断：发布说明每条变更末尾都带 `@贡献者`，旧提示词把「致谢与 @用户名」列为必须剔除项，模型可能把整条变更当致谢丢弃；且 `no_user_visible_changes=true` 允许空 items，服务端没有二次校验；
  · 长原文（42,932 字符）超过默认 40,000 输入上限，且大量条目/evidence 使 4,096 max_tokens 在 JSON 中途截断（`Expecting ',' delimiter`）；
  · 新增 `audit_v4`：@用户名只删除标记、保留条目主体；只有原文确实没有任何功能/修复/性能/安全/兼容性变化时才允许判无可见变更；增加输出自检与长度预算（items ≤ 20、text_zh ≤ 50 字、evidence ≤ 60、notes ≤ 150），长原文截断时明确提示不得据此判空；
  · 服务端确定性护栏：原文含 ≥5 条实质变更但模型仍判无可见变更时，自动追加纠正提示重试；再次误判则降级 `confidence=low`、写入人工复核备注并禁止自动通过；疑似误判结果不写缓存，旧缓存命中也会跳过；
  · 输出截断识别：`finish_reason=length` 或 JSON 括号未闭合时，自动用「精简输出」提示重试一次；仍失败以可重试错误进入失败队列；输入默认上限 40,000 → 80,000 字符，按行截断并告知模型剩余行数；
  · 自动通过保护：原文含多条变更但草稿 items 为空时，即使置信度高也禁止自动通过；
  · 新增 `python -m app.cli reaudit-suspicious [--apply]`：默认 dry-run 列出疑似误判的旧审核，`--apply` 重新入队修复线上历史数据；
  · 前端：无可见变更提示增加「旧版提示词/@用户名/长文本误判，请重新审核」说明；
  · 后端 214 项测试、前端 type-check/build 通过。

- **0.39.1**（dev-dev）：**0.39.0 发布验证与分页/全部记录页实测**。

  · `dev` 0.39.0 已推送（`c01836a`）；GitHub Actions 运行 `51331953784` 成功；GHCR 镜像
    `ghcr.io/zsrs2577/github-release-watch:0.39.0` digest 为
    `sha256:08df6064e8c3fcfe9d83bee586164928718380ec228c06766ef0d80143490cde`；
  · 本地测试容器已升级 0.39.0：`/healthz` 0.39.0、容器 healthy、日志 0 错误；
  · 线上 `/api/runs/summary` 全部任务 435 条（抓取 214、安装包分类 82、审核 133、简介 3+3；
    queued 0 / running 0 / done 416 / failed 19 / 近 24 小时失败 13）；
  · 线上 `/runs` 实测：两条分页条高度 28px，运行 214 条共 11 页、审核任务 133 条共 7 页，点击第 2 页
    正常跳转 `/runs?page=2`；顶部全部任务统计 0/0/416/19 与接口一致，分组链接与「查看全部记录」可见；
  · 线上 `/runs/records` 实测：标签「全部任务 435 / 抓取运行 214 / 审核任务 133」；全部任务 20 条/页
    共 22 页，可翻至第 2 页；筛选 `kind=fetch_repo` 显示抓取仓库并进入 `/runs/jobs/{id}` 查看 payload；
    抓取运行/审核任务标签分页正常；无页面错误与控制台错误；
  · 后端 209 项测试、前端 type-check/build 通过；版本 0.39.1。

- **0.39.0**（dev）：**结束 0.38.x 开发线，合并 dev-dev 并进入 0.39.0**。

  · 修复运行记录/审核任务记录分页条缺失（`NPagination` 导入），可翻页查看全部记录；
  · 新增 `/runs/records` 全部记录页（全部任务/抓取运行/审核任务三标签，筛选/分页/详情），并在 `/runs` 增加「查看全部记录」与统计分组链接；
  · 新增 `GET /api/jobs` 与 `GET /api/jobs/{id}`，`/api/runs/summary` 增加全部任务 `jobs` 统计；`/runs/jobs/:id` 支持任意任务类型详情；
  · 包含 0.37.x/0.38.x 全部改动（运行记录统计、详情路由、待审按钮右侧化等）；
  · 后端 209 项测试、前端 type-check/build 通过；版本号提升至 0.39.0，uv.lock 同步。

### 0.38.x

- **0.38.2**（dev-dev）：**修复运行记录分页条不显示 + 新增「全部记录」路由页**。

  · 修复 `RunsView` 未导入 Naive UI `NPagination` 导致运行记录与审核任务记录分页条为空（高度 0）、只能看到每页前 20 条的问题；分页恢复并支持 10/20/50/100 条每页翻页；
  · 新增 `GET /api/jobs`（全部后台任务列表：任务类型/状态/仓库筛选与分页）与 `GET /api/jobs/{id}`（任意任务详情含 `payload`）；`GET /api/runs/summary` 增加 `jobs` 全部任务统计；
  · `/runs` 顶部「全部任务」统计改用全部后台任务（等待中/运行中/已完成/失败），点击状态进入全部记录页对应筛选；新增「查看全部记录」按钮与「查看完整运行记录」「查看全部任务记录」链接；
  · 新增路由 `/runs/records`「全部记录」页：三个标签「全部任务 / 抓取运行 / 审核任务」；全部任务支持类型/状态/仓库筛选（覆盖抓取、审核、安装包分类、简介翻译/刷新），抓取运行支持状态/触发方式/仓库，审核任务支持状态/仓库；各标签独立分页并同步 URL query；
  · `/runs/jobs/:id` 泛化为任意任务类型详情（使用 `/api/jobs/{id}`），展示任务类型、payload、完整错误/时间/租约及仓库/版本链接；
  · 本地 Playwright 实测：分页条高度 28px 可实际翻页（运行 25 条两页、审核任务 25 条两页、全部记录三标签均可翻页）；筛选安装包分类 1 条并可进入详情、抓取仓库详情正常，无页面错误与控制台错误；
  · 后端 209 项测试、前端 type-check/build 通过；版本 0.38.2。

- **0.38.1**（dev-dev）：**0.38.0 发布验证与待审按钮位置实测**。

  · `dev` 0.38.0 已推送（`23416e0`）；GitHub Actions 运行 `51311832987` 成功；GHCR 镜像
    `ghcr.io/zsrs2577/github-release-watch:0.38.0` digest 为
    `sha256:debb760e578657b187cbe6ee9ded3c1e72b88b63775152d1b12125dbf86e07f5`；
  · 本地测试容器已升级 0.38.0：`/healthz` 0.38.0、容器 healthy、日志 0 错误；
  · 线上 `/review` 实测 4 张待审卡片：标题区仅显示版本/仓库/待审/置信度/风险标签，右侧操作区为
    「快速通过」「审阅」两个按钮（快速通过位于审阅左侧，标题区无快速通过按钮），无页面错误；
  · 本地 Playwright 布局验证一致；后端 208 项测试、前端 type-check/build 通过；版本 0.38.1。

- **0.38.0**（dev）：**结束 0.37.x 开发线，合并 dev-dev 并进入 0.38.0**。

  · 待审队列卡片「快速通过」按钮从左侧状态/置信度/风险标签区移到右侧「审阅」按钮旁，标题区只保留标注信息；
  · 包含 0.37.x 全部改动：运行记录统计概览、完整筛选与分页、独立运行/审核任务详情路由等；
  · 后端 208 项测试、前端 type-check/build 通过；版本号提升至 0.38.0，uv.lock 同步。

### 0.37.x

- **0.37.2**（dev-dev）：**待审卡片「快速通过」移至右侧「审阅」旁**。

  · `ReviewView` 将「快速通过」按钮从标题标记区（审核状态/置信度/风险标签旁）移到右侧操作区，紧邻「审阅」左侧，统一为小尺寸按钮；标题区只保留版本、仓库、审核状态、置信度与风险标签；右侧操作区增加垂直居中；
  · 本地 Playwright 实测：卡片标题区无「快速通过」按钮，右侧按钮顺序为「快速通过」「审阅」，无页面错误；前端 type-check/build 通过。

- **0.37.1**（dev-dev）：**0.37.0 发布验证与运行记录页实测**。

  · `dev` 0.37.0 已推送（`dba2f44`）；GitHub Actions 运行 `51305182890` 成功；GHCR 镜像
    `ghcr.io/zsrs2577/github-release-watch:0.37.0` digest 为
    `sha256:d17f39029b64cf3d6a1882c566f96190e4a2b957b76f810ec181321df34a4323`；
  · 本地测试容器已升级 0.37.0：`/healthz` 0.37.0、容器 healthy、10 分钟日志 0 错误；
  · 线上 `GET /api/runs/summary` 返回 runs total 207 / success 7 / partial 2 / error 2 /
    unchanged 196 / last_24h 67，audit_jobs total 133 / queued 0 / running 0 / done 122 /
    failed 11 / failed_last_24h 7；`/runs` 顶部 8 个统计块与接口一致；
  · 线上实测：运行记录 20 条/页、审核任务 20 条/页（均支持 10/20/50/100 条与分页），
    `job_status=failed` 筛选出 11 条；点击运行「查看」进入 `/runs/708` 展示完整字段与 meta；
  · 本地 Playwright 实测：点击「运行成功」筛选 2 条、点击「等待中任务」筛选 1 条并滚动到审核任务卡片、
    审核任务详情页展示完整错误/payload 与仓库/版本链接，无页面错误；
  · 后端 208 项测试、前端 type-check/build 通过；版本 0.37.1。

- **0.37.0**（dev）：**结束 0.36.x 开发线，合并 dev-dev 并进入 0.37.0**。

  · 运行记录页顶部新增 8 个统计卡片（抓取运行：运行总数/成功/部分成功/失败；审核任务：等待中/运行中/已完成/失败），点击可按状态筛选并高亮；新增 `GET /api/runs/summary`；
  · 运行记录与审核任务记录支持按状态/仓库筛选、独立分页（每页 10/20/50/100 条）与 URL query 状态保持；审核任务记录新增状态筛选；
  · 新增独立详情路由 `/runs/:id` 与 `/runs/jobs/:id`，展示完整字段、完整错误、meta/payload 与仓库/版本链接；新增 `GET /api/audit-jobs/{id}`；列表行提供「查看」入口；
  · 包含 0.36.x 全部改动：待审卡片直接显示审核错误、0.35.x 默认值/限速/任务恢复等；
  · 后端 208 项测试、前端 type-check/build 通过；版本号提升至 0.37.0，uv.lock 同步。

### 0.36.x

- **0.36.2**（dev-dev）：**运行记录页统计概览、完整筛选列表与独立详情路由**。

  · 新增 `GET /api/runs/summary`：返回抓取运行（总数/成功/部分成功/失败/无变化/近 24 小时）与审核任务
    （等待中/运行中/已完成/失败/近 24 小时失败）统计；
  · `/runs` 顶部新增 8 个统计卡片（抓取运行 4 个 + 审核任务 4 个），点击卡片按对应状态筛选并高亮；
    审核任务记录支持状态筛选，两张列表均支持每页 10/20/50/100 条与分页，筛选/分页写入 URL query；
  · 新增独立详情路由 `/runs/:id`（运行完整字段、完整错误、完整 meta）与 `/runs/jobs/:id`
    （审核任务完整状态/尝试次数/时间/租约/最近错误/payload/仓库与版本链接）；新增
    `GET /api/audit-jobs/{id}`；列表行提供「查看」入口，列表不再堆叠完整详情；
  · 本地 Playwright 实测：统计值与接口一致、点击「运行成功」筛选 2 条、「等待中任务」筛选 1 条并
    自动滚动到审核任务卡片、详情页长错误/meta/payload 完整展示、无页面错误；
  · 新增后端统计与详情测试；后端 208 项测试、前端 type-check/build 通过；更新 API/项目文档。

- **0.36.1**（dev-dev）：**0.36.0 发布验证与待审错误展示实测**。

  · `dev` 0.36.0 已推送；GitHub Actions 运行 `51291432364` 成功；GHCR 镜像
    `ghcr.io/zsrs2577/github-release-watch:0.36.0` digest 为
    `sha256:8de2725f4d9081390afb6000ce2cce8170d18891bb8f3c794e0e94cdfcda58a8`；
  · 本地测试容器已升级 0.36.0：`/healthz` 0.36.0、容器 healthy、日志 0 错误；
  · 线上实测 `GET /api/reviews` 返回 total=7，全部待审项均带 `audit_job` 字段；
    `/review` 页面渲染 7 张卡片、无页面错误，失败审核卡片直接显示「审核失败原因」；
  · 本地 Playwright 实测：草稿待审版本关联最新运行中审核任务（#2，attempts=2，
    `last_error=LLM 上游错误 HTTP 502: Bad Gateway`）时，卡片直接显示
    「最近审核任务 #2（运行中，第 2 次尝试）：LLM 上游错误 HTTP 502: Bad Gateway」，
    摘要提示为「（无草稿内容，请查看失败原因）」；同场景通过 API 确认 `audit_job` 字段完整；
  · 后端 207 项测试、前端 type-check/build 通过；版本 0.36.1。

- **0.36.0**（dev）：**结束 0.35.x 开发线，合并 dev-dev 并进入 0.36.0**。

  · 待审队列（draft/failed）卡片直接显示审核错误：`GET /api/reviews` 附带该版本最新审核任务 `audit_job`，卡片展示 `audit.error` 与最新任务 `last_error`（含任务号、状态、尝试次数）；
  · 包含 0.35.x 全部改动：新建仓库跟随设置默认渠道/来源策略、LLM 审核并发默认 3、GitHub 请求最小间隔默认 1 秒、调度器优雅停止回队与启动回收中断任务；
  · 后端 207 项测试、前端 type-check/build 通过；版本号提升至 0.36.0，uv.lock 同步。

### 0.35.x

- **0.35.2**（dev-dev）：**待审队列卡片直接显示审核任务错误**。

  · `GET /api/reviews` 每项新增 `audit_job`（该版本最新一条审核任务的任务号、状态、尝试次数、`last_error`、更新时间、租约时间），当前页按 `audit_release:<release_id>` 一次性查询并取最新任务；
  · 待审卡片（`draft`/`failed`）直接在页面显示错误：`audit.error` 有值时显示「审核失败原因」；最新审核任务 `last_error` 与 `audit.error` 不同或是重试中的最近错误时，显示「最近审核任务 #N（状态，第 K 次尝试）：错误」，无需点进版本详情查看「审核任务记录」；已通过/已驳回卡片不显示历史任务错误；
  · 本地 Playwright 实测：草稿版本 + 运行中审核任务（attempts=2，last_error=`LLM 上游错误 HTTP 502: Bad Gateway`）在 `/review` 卡片直接显示该错误与任务信息，摘要提示变为「（无草稿内容，请查看失败原因）」；
  · 新增后端集成测试覆盖最新任务选择、`audit_job` 字段与无任务场景；后端 207 项测试、前端 type-check/build 通过；同步更新 API 与项目文档。

- **0.35.1**（dev-dev）：**0.35.0 发布验证与默认值/升级恢复实测**。

  · `dev` 0.35.0 已推送；GitHub Actions 运行 `51276468194` 成功；GHCR 镜像
    `ghcr.io/zsrs2577/github-release-watch:0.35.0` digest 为
    `sha256:99271b54b5b31be64fffa9e1e928945796fbdce719233184605453b2e8ccdf6b`；
  · 本地测试容器升级至 0.35.0：升级前写入一条 running 的 fetch_repo 任务（租约 10 分钟），
    旧版停止后新版启动日志出现「服务启动：回收 1 个上次中断的运行中任务」，该任务随后执行完成
    （attempts 2、无错误）；`/healthz` 返回 0.35.0、容器 healthy、15 分钟日志 0 错误；
  · 线上设置页显示新增的「同时审核并发数」（默认 3）与「GitHub 请求最小间隔」（默认 1 秒）；
    线上库原本未保存默认渠道/来源策略（仅存 timezone），实测已写入 any/releases 后新建仓库弹窗
    显示「全部版本（any）」「仅 Releases（releases）」，本地同流程实际创建仓库字段一致；
  · 本地临时进程实测：SIGTERM 停止时 running 任务立即回队为 queued、清除租约、attempts 归零；
    模拟强杀遗留的 running 任务在新进程启动时立即回队并保留 attempts；
  · 后端 206 项测试、前端 type-check/build 通过；版本 0.35.1。

- **0.35.0**（dev）：**结束 0.34.x 开发线，合并 dev-dev 并进入 0.35.0**。

  · 修复新建仓库弹窗未使用设置页默认渠道/来源策略的问题；
  · LLM 审核并发默认值改为 3，并在设置页「LLM 审核」分组可直接设置同时审核并发；
  · 新增 GitHub 请求最小间隔设置（默认 1 秒），抓取/commit 上下文/连通性测试/git ls-remote 全局限速；
  · 调度器优雅停止时运行中任务立即回队且不消耗失败重试次数，启动时立即回收遗留 running 任务；
  · uvicorn 优雅退出超时 10 秒、compose `stop_grace_period: 30s`；
  · 后端 206 项测试、前端 type-check/build 通过；版本号提升至 0.35.0，uv.lock 同步。

### 0.34.x

- **0.34.2**（dev-dev）：**新建仓库默认值修复、LLM 并发默认 3、GitHub 请求间隔与任务中断恢复**。

  · 修复：新建仓库弹窗此前写死 `channel=stable` / `source_strategy=auto` 并在创建请求中总是携带，
    覆盖设置页「新仓库默认渠道/默认来源策略」。现在 `ReposView` 加载 `/api/settings`，
    新建表单按设置值初始化（加载失败回退后端默认）；
  · 新增设置：`llm_concurrency` 默认值改为 3，并把「同时审核并发数」移到设置页「LLM 审核」分组；
    新增 `github_request_interval_seconds`（默认 1 秒，0–10，0 表示不限制），设置页「GitHub OAuth 与网络」
    分组新增「GitHub 请求最小间隔」；抓取/连通性测试/commit 上下文等 GitHub 出站请求在进程内按该间隔
    全局限速（`github.pace_request`），git ls-remote 同样生效，降低触发 GitHub 风控的风险；
  · 任务状态恢复（升级容器场景）：调度器停止时不再只是等待——`Scheduler.stop()` 停止领取新任务、
    短暂等待在途任务，随后把仍处于 `running` 的任务立即回队（清除租约、不计入失败重试次数，
    `last_error` 注明「服务停止」）；应用启动时也立即回收上次进程遗留的 running 任务（不等待 10 分钟
    租约过期），强杀/断电场景由启动回收兜底；
  · 关闭链路：`uvicorn.run` 增加 `timeout_graceful_shutdown=10`；`deploy/docker-compose.yml` 与
    `temp/container-test/docker-compose.yml` 增加 `stop_grace_period: 30s`，保证升级时任务状态正确持久化；
  · 测试：后端新增「启动回收 running 任务」「停止时回队且不消耗重试次数」「GitHub 请求间隔限速」
    用例，设置项测试同步更新（0.34.2：206 项后端测试、前端 type-check/build 通过）。

- **0.34.1**（dev-dev）：**0.34.0 发布验证与批量重新获取正文实测**。

  · `dev` 0.34.0 已推送；GitHub Actions 运行 `51260190270` 成功；GHCR 镜像
    `ghcr.io/zsrs2577/github-release-watch:0.34.0` digest 为
    `sha256:5f1cb755c00143d338a5ed50f31b744f8b5f1224a2cb7b570036d5de24dcf569`；
  · 部署后 `/healthz` 0.34.0，容器 healthy，日志 0 错误；
  · 本地端到端实测：4 条无正文失败审核全选后批量重新获取，提示成功 4 项，
    `refetch_attempts` 全部归零，同仓库只入队一个 `fetch_repo`（`trigger=backfill`、`backfill=true`），
    写 4 条 `version.refetch` 与 1 条 `reviews.bulk` 审计；
  · 线上 0.34.0 实测：批量栏显示「批量重新获取正文」，未选禁用、全选后可用，确认框文案正确（取消不改动数据）；
  · 后端 203 测试、前端 type-check/build 通过；版本 0.34.1。


- **0.34.0**（dev）：**结束 0.33.x 开发线，合并 dev-dev 并进入 0.34.0**。

  · 0.33.2 待审队列批量重新获取正文；
  · 推送 dev 触发 GitHub Actions（后端测试、前端类型检查/构建、GHCR 镜像构建推送、镜像 /healthz 冒烟）；
  · 版本号提升至 0.34.0，uv.lock 同步。

### 0.33.x

- **0.33.2**（dev-dev）：**待审队列批量重新获取正文**。

  · `POST /api/reviews/bulk` 新增 `action=refetch`（elevate）：逐条重置所选版本的自动重试计数并入队所属仓库的回填任务（`fetch_repo`，`trigger=backfill`）；同仓库多个版本复用同一个任务，结果额外返回 `job_id/enqueued/repo_id/reset_attempts`；每条写 `version.refetch` 审计，`reviews.bulk` 审计的 `detail.repos` 记录涉及仓库；
  · 待审队列批量栏新增「批量重新获取正文」按钮（需先选择条目，二次确认后提交，自动走 TOTP 提权）；
  · 新增集成测试 `test_reviews_bulk_refetch_resets_attempts_and_enqueues_backfill`；Playwright 实测 4 条失败审核全选批量重新获取成功、attempts 归零、单回填任务入队；
  · 后端 203 测试、前端 type-check/build 通过；版本 0.33.2。

- **0.33.1**（dev-dev）：**0.33.0 发布验证与待审队列多选实测**。

  · `dev` 0.33.0 已推送；GitHub Actions 运行 `51249970714` 成功；GHCR 镜像
    `ghcr.io/zsrs2577/github-release-watch:0.33.0` digest 为
    `sha256:8aca058c5d4262017994f723817b999b52a024ae800273418160841d2f367833`；
  · 部署后 `/healthz` 0.33.0，容器 healthy，日志 0 错误；
  · 线上待审队列实测 20 张卡片：单击单选、Ctrl 多选、Shift 以最近点击为锚点选区间、
    Ctrl 扩展后 Shift 重锚、唯一选中再点取消，8 步组合全部符合预期；
  · 「待审」标签右侧「快速通过」按钮显示正常（普通条目可用、审核失败条目禁用并提示原因），
    批量栏提示「Ctrl 点击多选 · Shift 点击区间」；
  · 后端 202 测试、前端 type-check/build 通过；版本 0.33.1。


- **0.33.0**（dev）：**结束 0.32.x 开发线，合并 dev-dev 并进入 0.33.0**。

  · 0.32.2 待审队列桌面多选语义与快速通过；
  · 推送 dev 触发 GitHub Actions（后端测试、前端类型检查/构建、GHCR 镜像构建推送、镜像 /healthz 冒烟）；
  · 版本号提升至 0.33.0，uv.lock 同步。

### 0.32.x

- **0.32.2**（dev-dev）：**待审队列多选语义与快速通过**。

  · 待审队列复选框改为桌面多选语义：单击只选当前项（唯一选中项再次点击取消）、Ctrl/Cmd 点击切换多选、Shift 点击以最近一次普通/Ctrl 点击为锚点做区间选择并替换原有选择；Ctrl 多选后 Shift 以最后一个 Ctrl 项为锚点选区，Shift 后 Ctrl 在当前选择上扩展；筛选/翻页/批量完成后重置锚点；
  · 每张待审卡片在「待审」标签右侧新增「快速通过」按钮：单条通过当前草稿/定稿（无需 elevate），审核失败或无草稿时禁用并说明原因，高风险版本需二次确认；通过后自动从队列移除并刷新列表；
  · 批量栏补充「Ctrl 点击多选 · Shift 点击区间」提示；Playwright 实测 7 条目全组合（单选/Ctrl/Shift/Ctrl 扩展/Shift 重锚/取消）通过，760/480 宽度无横向溢出；
  · 后端 202 测试、前端 type-check/build 通过；版本 0.32.2。

- **0.32.1**（dev-dev）：**0.32.0 发布验证与安装包目标布局线上复验**。

  · `dev` 0.32.0 已推送；GitHub Actions 运行 `51139892578` 成功；GHCR 镜像
    `ghcr.io/zsrs2577/github-release-watch:0.32.0` digest 为
    `sha256:7858d6080396ba02b14490b9317223959b0f1fd888a1d2132200268a82334d84`；
  · 部署后 `/healthz` 0.32.0，容器 healthy，日志 0 错误；
  · 线上 Playwright 复验设置页「安装包目标」：1423/1181/1100/961/760/480 六种宽度下
    控件宽度 849→402px、0 个溢出元素、文档宽度等于视口宽度；窄屏自动单列堆叠；
  · 后端 202 测试、前端 type-check/build 通过；版本 0.32.1。


- **0.32.0**（dev）：**结束 0.31.x 开发线，合并 dev-dev 并进入 0.32.0**。

  · 0.31.2 修复设置页安装包目标编辑器错位溢出；
  · 推送 dev 触发 GitHub Actions（后端测试、前端类型检查/构建、GHCR 镜像构建推送、镜像 /healthz 冒烟）；
  · 版本号提升至 0.32.0，uv.lock 同步。

### 0.31.x

- **0.31.2**（dev-dev）：**修复设置页「安装包目标」编辑器错位溢出**。

  · 根因：`targets` 控件仍套用默认两栏设置行（右侧控制列仅 220–360px），而目标行
    最小宽度约 500px，导致四列输入/下拉被挤压并溢出盖住右侧设置导航；
  · 设置行新增宽控件样式：`targets`、`textarea` 改为信息在上、控件整行铺满；
  · 目标编辑器网格改为可收缩列（`minmax(0, …)`），输入与下拉占满列宽；窄屏（≤760px）
    自动单列堆叠，删除按钮左对齐；
  · Playwright 实测 1423/1181/1100/961/760/480 六种宽度：目标控件 869→402px 均无横向溢出，
    文档宽度等于视口宽度；后端 202 测试、前端 type-check/build 通过；版本 0.31.2。

- **0.31.1**（dev-dev）：**0.31.0 发布验证与 About 每日刷新实测**。

  · `dev` 0.31.0 已推送；GitHub Actions 运行 `51126313187` 成功；GHCR 镜像
    `ghcr.io/zsrs2577/github-release-watch:0.31.0` digest 为
    `sha256:49d018aff4573295be330431f846291e8a0a31ab8748ff9da72497372e16e8a5`；
  · 部署后 `/healthz` 0.31.0，容器 healthy，日志 0 错误；favicon.ico（3626 字节，多尺寸）、
    icon-48/256、maskable-512、apple-touch-icon、site.webmanifest、app-icon.svg 均可访问；
  · 实测 About 独立每日刷新：将 13 个仓库的 `about_fetched_at` 拨回 25 小时前并保持
    下次版本抓取在 2 小时后，调度器入队 13 个 `repo_about_refresh` 任务，全部完成并更新
    `about_fetched_at`；未产生版本 run；刷新后 13 个仓库的中文译文与原文哈希均保留；
  · 后端 202 测试、前端 type-check/build 通过；版本 0.31.1。


- **0.31.0**（dev）：**结束 0.30.x 开发线，合并 dev-dev 并进入 0.31.0**。

  · 0.30.2 简介独立每日刷新与图标规格补齐；
  · 推送 dev 触发 GitHub Actions（后端测试、前端类型检查/构建、GHCR 镜像构建推送、镜像 /healthz 冒烟）；
  · 版本号提升至 0.31.0，uv.lock 同步。

### 0.30.x

- **0.30.2**（dev-dev）：**简介独立每日刷新与图标规格补齐**。

  · 新增 `repo_about_refresh` 任务：调度器按 24 小时独立入队刷新 About，不再依赖版本抓取间隔；
    仓库有活动抓取时由抓取任务顺带刷新以避免同仓库重复请求；刷新失败 24 小时内不重复入队，
    不写版本 run、不更新 `about_fetched_at`；
  · 图标规格补齐：新增 48/64/96/128/256/384 PNG，favicon.ico 改为 16/32/48 多尺寸，
    apple-touch-icon 改为满版不透明（iOS 自行裁圆角），新增 maskable-512 写入 manifest；
  · 后端 202 测试、前端 type-check/build 通过；版本 0.30.2。

- **0.30.1**（dev-dev）：**0.30.0 发布验证与简介翻译实测**。

  · `dev` 0.30.0 已推送；GitHub Actions 运行 `51109546286` 成功；GHCR 镜像
    `ghcr.io/zsrs2577/github-release-watch:0.30.0` digest 为
    `sha256:365cd930174b02943af6e68ea26c62f617d86c3f21214754813dc0191a187d7d`；
  · 部署后 `/healthz` 0.30.0，容器 healthy，日志 0 错误；favicon.ico、site.webmanifest、
    icon-192.png 均可访问；
  · GitHub 连通性接口实测：已保存代理下 API/网页/Raw/git 四项全部通过，表单覆盖代理返回脱敏值；
  · 仓库简介翻译实测：Magpie 简介已从英文翻译为中文；随后为全部 13 个仓库补跑/确认翻译（11 个新入队，
    2 个无需翻译），均保存 `description_zh` 与原文哈希，页面展示中文并保留原文；
  · 后端 200 测试、前端 type-check/build 通过；版本 0.30.1。


- **0.30.0**（dev）：**结束 0.29.x 开发线，合并 dev-dev 并进入 0.30.0**。

  · 0.29.2 仓库简介中文翻译、GitHub 连通性测试与品牌图标；
  · 推送 dev 触发 GitHub Actions（后端测试、前端类型检查/构建、GHCR 镜像构建推送、镜像 /healthz 冒烟）；
  · 版本号提升至 0.30.0，uv.lock 同步。

### 0.29.x

- **0.29.2**（dev-dev）：**仓库简介中文翻译、GitHub 连通性测试与应用图标**。

  · 仓库 About 每 24 小时最多刷新一次（手动彻底重新获取除外）；新增 `about_v1` 翻译提示词与
    `repo_about` 任务，把简介翻译/清理为纯简体中文（清除中英重复与英文整句），服务端拦截
    非中文输出；原文变化时旧译文失效，翻译失败按天重试；序列化优先返回译文并保留原文；
  · 仓库页 GitHub 简介显示中文译文、翻译标记与“查看原文”展开；
  · 设置页 GitHub 抓取代理下新增“测试 GitHub 连通性”按钮与向下展开结果区；新增
    `POST /api/settings/github/test`（elevate），使用表单代理/超时测试 API、网页、Raw、git
    并逐项返回状态、HTTP 码、耗时与错误；代理凭据脱敏、不保存表单；
  · 新增贯穿性品牌图标：GitHub 章鱼猫 + 绿色心跳角标；用于顶栏、侧栏、登录页、favicon
    （ico/16/32/apple-touch/192/512/1024）、webmanifest 与 README；
  · 后端 200 测试、前端 type-check/build 通过；版本 0.29.2。

- **0.29.1**（dev-dev）：**0.29.0 发布验证与旧版本标签实测**。

  · `dev` 0.29.0 已推送；GitHub Actions 运行 `51082081881` 成功；GHCR 镜像
    `ghcr.io/zsrs2577/github-release-watch:0.29.0` digest 为
    `sha256:d24dd9cc201335709905f812d4a5b27963f22d91343a60bed863f3d562eb2a4a`；
  · 部署后 `/healthz` 0.29.0，容器 healthy，日志 0 错误；
  · 实测 Biliup 旧版本 v1.3.8：macOS/ARM 包已按当前目标隐藏，旧“Linux x86_64”标签
    自动补全为“Ubuntu/Debian x86_64”；版本页与仓库最新包均返回该结果；
  · 后端 194 测试、前端 type-check/build 通过；版本 0.29.1。

- **0.29.0**（dev）：**结束 0.28.x 开发线，合并 dev-dev 并进入 0.29.0**。

  · 0.28.2 旧安装包按当前目标过滤并补全 Ubuntu/Debian 标签；
  · 推送 dev 触发 GitHub Actions（后端测试、前端类型检查/构建、GHCR 镜像构建推送、镜像 /healthz 冒烟）；
  · 版本号提升至 0.29.0，uv.lock 同步。

### 0.28.x

- **0.28.2**（dev-dev）：**旧安装包按当前目标过滤并补全标签**。

  · 序列化版本/仓库最新安装包时读取 `package_targets`：不再展示目标之外的旧包（如 macOS/ARM），
    并把旧标签中的“Linux x86_64”按目标补全为“Ubuntu/Debian x86_64”；
  · 解决历史版本在修改目标后仍显示旧平台/旧标签的问题，无需全部重新调用 LLM；
  · 后端 194 测试、前端 type-check/build 通过；版本 0.28.2。

- **0.28.1**（dev-dev）：**0.28.0 发布验证与自定义安装包目标实测**。

  · `dev` 0.28.0 已推送；GitHub Actions 运行 `51077844884` 成功；GHCR 镜像
    `ghcr.io/zsrs2577/github-release-watch:0.28.0` digest 为
    `sha256:709469265057db4adb64c55fa7a1b956590fd1ee0c715fe46fb9842baa84ac06`；
  · 部署后 `/healthz` 0.28.0，容器 healthy，日志 0 错误；设置 API 默认目标为
    Windows x64 + Ubuntu/Debian x86_64，临时新增 macOS ARM64 目标保存成功并已恢复；
  · 对最新 3 个版本重新分类验证：Biliup v1.5.1 显示 Windows x64 安装包/便携包与
    Ubuntu/Debian x86_64 便携包，Netcatty 同时显示 Windows 与 Ubuntu/Debian 包；
  · 仓库页两块改为上下全宽布局；后端 194 测试、前端 type-check/build 通过；版本 0.28.1。

- **0.28.0**（dev）：**结束 0.27.x 开发线，合并 dev-dev 并进入 0.28.0**。

  · 0.27.2 可配置安装包目标、完整 Ubuntu/Debian 标签、仓库页上下全宽布局；
  · 推送 dev 触发 GitHub Actions（后端测试、前端类型检查/构建、GHCR 镜像构建推送、镜像 /healthz 冒烟）；
  · 版本号提升至 0.28.0，uv.lock 同步。

### 0.27.x

- **0.27.2**（dev-dev）：**可配置安装包目标与完整 Ubuntu/Debian 标签**。

  · 新增设置 `package_targets`（JSON 列表，默认 Windows x64、Ubuntu/Debian x86_64），每项
    `label/platform/arch`，最多 12 个；设置页新增「安装包目标」编辑器，可增删平台/架构；
  · `packages_v1` 改为读取目标列表，只挑选目标平台+架构的资产；标签完整写出目标名，例如
    “Ubuntu/Debian x86_64 便携包”，不再只写“Linux”；服务端再次校验目标，编造/不匹配目标会被丢弃；
  · 仓库页 GitHub 简介与最新安装包改为上下排列、全宽展示，避免包多时被左右两栏挤压；
  · 后端 194 测试通过，前端 type-check/build 通过。

- **0.27.1**（dev-dev）：**0.27.0 发布验证与安装包页面实测**。

  · `dev` 0.27.0 已推送；GitHub Actions 运行 `51068802657` 成功；GHCR 镜像
    `ghcr.io/zsrs2577/github-release-watch:0.27.0` digest 为
    `sha256:c5f2ea5d6f46d706127fdb51a930dd41bce478e5d5dfccea60fdf5ac8fb3dd7f`；
  · 部署后验证：`/healthz` 0.27.0，容器 healthy，日志 0 错误；Argus 的 About 与 14 个 release
    资产入库，选出 2 个 Windows x64 包；Biliup v1.5.1 选出 Windows x64 EXE/MSI/ZIP 与
    Linux x86_64 glibc/musl 包，链接均为原始 GitHub 下载地址；
  · 历史版本补包限制为每仓库最新 3 个；线上清理 153 个旧的排队选包任务；已对 21 个最新版本
    重新分类，确认 repo 页 `latest_packages` 与版本页 `packages` 返回正确；
  · 版本 0.27.1。

- **0.27.0**（dev）：**结束 0.26.x 开发线，合并 dev-dev 并进入 0.27.0**。

  · 0.26.1 记录 0.26.0 发布与安装包验证；历史版本首次补包限最新 3 个并收紧平台范围；
  · 推送 dev 触发 GitHub Actions（后端测试、前端类型检查/构建、GHCR 镜像构建推送、镜像 /healthz 冒烟）；
  · 版本号提升至 0.27.0，uv.lock 同步。

### 0.26.x

- **0.26.1**（dev-dev）：**0.26.0 发布验证与安装包补全限流**。

  · `dev` 0.26.0 已推送；GitHub Actions 运行 `51061143001` 成功；GHCR 镜像
    `ghcr.io/zsrs2577/github-release-watch:0.26.0` digest 为
    `sha256:cd2d214565cfc1dfe6615e52919c9d0c7465f487452004ff0d057ff68ecb86ac`；
  · 部署后验证：`/healthz` 0.26.0、迁移 8、容器 healthy、日志 0 错误；Argus 抓取后
    About 与 14 个 release 的资产入库，LLM 选出 Windows x64 安装包/便携包并保存原始链接；
    Biliup 选出 Windows/Linux/macOS 包（随后按新提示词收紧为 Windows x64 + Linux x86/x86_64）；
  · 修复历史版本首次补包过多：`PACKAGES_BACKFILL_LIMIT=3`，新版本仍全部处理；已清理线上
    153 个旧的排队选包任务，避免一次性对上百个历史版本调用 LLM；
  · 版本 0.26.1。

- **0.26.0**（dev）：**结束 0.25.x 开发线，合并 dev-dev 并进入 0.26.0**。

  · 0.25.1 记录 0.25.0 发布与 commit 兜底验证；0.25.2 安装包挑选、仓库简介与两个页面展示；
  · 推送 dev 触发 GitHub Actions（后端测试、前端类型检查/构建、GHCR 镜像构建推送、镜像 /healthz 冒烟）；
  · 版本号提升至 0.26.0，uv.lock 同步。

### 0.25.x

- **0.25.2**（dev-dev）：**安装包挑选与仓库简介**。

  · 迁移 0008：`releases.assets_json`/`packages_json`、`repos.about_json`/`about_fetched_at`；
  · GitHub releases API 解析资产（id/name/url/size/content_type/label）；仓库 About 抓取
    description/homepage/topics/language/stars/forks/license/archived；
  · 新增 `release_packages` 后台任务与 `packages_v1` 提示词：LLM 只返回 asset_id、平台/架构/类型/
    中文标签，程序按 asset_id 回填 GitHub 原始下载链接；不下载、不转存；无匹配包保存空数组；
  · 版本详情页版本概要下展示该版本安装包；仓库详情页顶部信息与版本时间线之间展示 GitHub 简介
    和最新一个有安装包的版本（不是简单取最新版本）；
  · 测试：后端 190 测试、前端 type-check/build 通过；版本 0.25.2。

- **0.25.1**（dev-dev）：**0.25.0 发布与 commit 兜底真实审核验证**。

  · `dev` 0.25.0 已推送；GitHub Actions 运行 `51047397321` 成功；GHCR 镜像
    `ghcr.io/zsrs2577/github-release-watch:0.25.0` digest 为
    `sha256:804f3aaa4db127f4aa0099828d3b3317907fd05552118e3a35699a93e782f3a9`；
  · 部署后验证：`/healthz` 返回 0.25.0，容器 healthy，日志 0 错误；对线上
    `RoutineMiku/apkstart v0.1.0`（原文仅 `Full Changelog`，草稿“无明显用户可见变更”、置信度 medium）
    触发重新审核，job `921` 完成后草稿变为 8 条功能/性能条目、置信度 high，并自动通过；
  · 说明 commit 兜底从 GitHub 取到 `42ee604` 的标题与描述，LLM 审核输入已包含 `### 提交记录`；
    版本 0.25.1。

- **0.25.0**（dev）：**结束 0.24.x 开发线，合并 dev-dev 并进入 0.25.0**。

  · 0.24.1 记录 0.24.0 发布与置信度说明；0.24.2 发布说明为空壳时自动从同仓库 commits/compare API
    补充提交描述后交给 LLM 审核，并回退原说明保证不阻断；
  · 推送 dev 触发 GitHub Actions（后端测试、前端类型检查/构建、GHCR 镜像构建推送、镜像 /healthz 冒烟）；
  · 版本号提升至 0.25.0，uv.lock 同步。

### 0.24.x

- **0.24.2**（dev-dev）：**发布说明只有 Full Changelog 时自动补充 commit 描述再审核**。

  · 新增 `is_low_value_release_body`/`extract_commit_source`/`fetch_commit_context`：识别只有
    `Full Changelog`/compare 链接等空壳内容，从同仓库的 commits 或 compare API 拉取提交标题与
    描述（最多 30 条、约 12k 字符），拼入审核输入后交给 LLM 重新整理；
  · 只允许当前仓库的 GitHub URL，避免把外部链接当数据源；commit API 失败、限流或无提交时自动回退
    原发布说明，不阻断审核；审核前释放 SQLite 写事务再发网络请求；
  · 真实仓库验证：`RoutineMiku/apkstart v0.1.0` 原文为
    `**Full Changelog**: https://github.com/RoutineMiku/apkstart/commits/v0.1.0`，成功取到
    commit `42ee604` 的标题与描述；
  · 测试：新增 commit 兜底与 compare/commits URL 解析测试；后端 187 测试通过；版本 0.24.2。

- **0.24.1**（dev-dev）：**0.24.0 发布验证与置信度说明补充**。

  · `dev` 0.24.0 已推送；GitHub Actions 运行 `51028455544` 成功；GHCR 镜像
    `ghcr.io/zsrs2577/github-release-watch:0.24.0` digest 为
    `sha256:c2201fa0a29d9acef54f41ea7c012b486584adeafb45ec5908742fb646dde8a1`；
  · 部署后验证：`/healthz` 返回 0.24.0，容器 healthy，日志 0 错误；容器内实测
    `_auto_approve_eligible(high_risk=True, confidence=high)` 为 True，medium 为 False；
    `PROMPT_VERSION=audit_v3`、`SCHEMA_VERSION=audit_schema_v3`；
  · dev-dev 补充设置页置信度说明与置信度标签 tooltip：confidence 只表示审核结果对原文的忠实度，
    项目风险标记不参与自动通过；版本 0.24.1（本轮未重新部署，线上仍为 0.24.0）。

- **0.24.0**（dev）：**结束 0.23.x 开发线，合并 dev-dev 并进入 0.24.0**。

  · 0.23.1 记录 0.23.0 发布与路由返回验证；0.23.2 自动通过删除高风险保护，只看置信度忠实度；
  · 推送 dev 触发 GitHub Actions（后端测试、前端类型检查/构建、GHCR 镜像构建推送、镜像 /healthz 冒烟）；
  · 版本号提升至 0.24.0，uv.lock 同步。

### 0.23.x

- **0.23.2**（dev-dev）：**自动通过不再受项目风险标记影响，置信度只衡量审核忠实度**。

  · 自动通过条件收敛为：开关开启、草稿状态且无错误、原文与草稿非空、置信度达到门槛、无活动重审任务；
    删除 `review_auto_approve_skip_high_risk` 判断，旧设置键保留兼容但不再生效；
  · 审核提示词升级为 `audit_v3` / `audit_schema_v3`：confidence 明确只表示 summary/items 对原文的
    忠实度（直接支持/少量推断/信息不足），`breaking`/`security`/`major` 只作为项目风险元数据，
    不再影响 confidence 或自动通过；
  · 设置页移除“高风险版本保留人工审核”开关，更新说明；批量人工通过仍保留高风险跳过（需单条确认）；
  · 测试：自动通过与 LLM 审核回归更新；后端 185 测试、前端 type-check/build 通过；版本 0.23.2。

- **0.23.1**（dev-dev）：**0.23.0 发布与路由返回真实浏览器验证**。

  · `dev` 0.23.0 已推送；GitHub Actions 运行 `51021904738` 成功（后端、前端、镜像构建推送、smoke
    四个作业成功，PR-only 镜像作业按预期跳过，0 annotations）；GHCR 镜像
    `ghcr.io/zsrs2577/github-release-watch:0.23.0` digest 为
    `sha256:7ad248521aa537e26875e52edd28cf0c28080f1778ad3214e5e411a78351def0`；
  · 部署后验证：`/healthz` 返回 0.23.0，容器 healthy，日志 0 错误；真实 Firefox 冒烟登录后访问
    `/review?status=approved`，进入版本详情 `/versions/388`，页头返回与浏览器返回均回到
    `/review?status=approved`，筛选状态保持；
  · 版本 0.23.1。

- **0.23.0**（dev）：**结束 0.22.x 开发线，合并 dev-dev 并进入 0.23.0**。

  · 0.22.1 记录 0.22.0 发布与 SVG 图标颜色修复验证；0.22.2 修复详情页返回来源错误：统一站内历史
    判断与原路返回，待审队列/仓库详情版本列表/搜索/运行记录筛选与分页写入 URL，浏览器返回与页内返回
    一致恢复；
  · 推送 dev 触发 GitHub Actions（后端测试、前端类型检查/构建、GHCR 镜像构建推送、镜像 /healthz 冒烟）；
  · 版本号提升至 0.23.0，uv.lock 同步。

### 0.22.x

- **0.22.2**（dev-dev）：**修复详情页返回来源错误并统一路由返回行为**。

  · 现象：从待审队列进入版本详情后，页头返回固定跳到仓库详情而不是待审队列，浏览器返回也丢失队列筛选；
  · 修复：新增统一的站内历史判断 `previousInAppPath`/`goBackOr`，所有详情页页头优先 `router.back()`，
    仅无站内来源时才使用 fallback（登录页/OAuth 回调不计为返回来源）；版本详情 fallback 改为待审队列；
    仓库详情、日报详情、OAuth 配置教程的空态/快捷返回同步改为原路返回；
  · 状态保持：待审队列、仓库详情版本列表、搜索、运行记录的筛选/分页/搜索词写入 URL query，浏览器返回与
    页内返回一致恢复；直接打开详情页仍回退到对应列表；
  · 验证：前端 `vue-tsc` 与 Vite build 通过；版本 0.22.2。

- **0.22.1**（dev-dev）：**0.22.0 发布与 SVG 图标颜色修复验证**。

  · `dev` 0.22.0 已推送；GitHub Actions 运行 `51010960803` 成功（后端、前端、镜像构建推送、smoke
    四个作业成功，PR-only 镜像作业按预期跳过，0 annotations）；GHCR 镜像
    `ghcr.io/zsrs2577/github-release-watch:0.22.0` digest 为
    `sha256:62d32c47766732701be35c2091f6265fce6775acfd86a6947005c66e5592b2b2`；
  · 部署后验证：`/healthz` 返回 0.22.0；重新解析并导入 BililiveRecorder 的 favicon SVG 后，
    `/api/repos/9/icon` 返回 4 个 `fill`（`#f7f8f8` 与 3 个 `#1c9bcd`），不再包含 `<style>`、
    `class` 或 `style`；图标由黑色恢复为原图蓝色电视；日志 0 错误；版本 0.22.1。

- **0.22.0**（dev）：**结束 0.21.x 开发线，合并 dev-dev 并进入 0.22.0**。

  · 0.21.1 记录 0.21.0 发布与仓库卡片图标左移验证；0.21.2 修复 SVG 图标清洗丢失 CSS 颜色导致
    BililiveRecorder 等图标变黑的问题，清洗时保留安全的 fill/stroke 等呈现属性；
  · 推送 dev 触发 GitHub Actions（后端测试、前端类型检查/构建、GHCR 镜像构建推送、镜像 /healthz 冒烟）；
  · 版本号提升至 0.22.0，uv.lock 同步。

### 0.21.x

- **0.21.2**（dev-dev）：**修复 SVG 图标清洗丢失 CSS 颜色导致图标变黑**。

  · 原因：BililiveRecorder 的 favicon SVG 使用 `<style>.st1{fill:#1c9bcd}</style>` + `class="st1"`，
    以及内联 `style="fill:#f7f8f8"`；旧清洗直接删除 `<style>`、`class`、`style`，颜色信息丢失，
    路径退回默认黑色；
  · 修复：清洗前解析安全的 `<style>` 简单类/标签/ID 规则与内联 `style` 声明，将允许的呈现属性
    （fill/stroke/opacity 等）转换为元素属性，再移除样式标签与 class/style；仍拒绝脚本、事件属性、
    非 `#` 的 `url()`、`javascript:`、`expression()` 等危险内容；
  · 测试：新增 SVG CSS 颜色保留与恶意 CSS 过滤回归测试；后端 185 测试通过；版本 0.21.2。

- **0.21.1**（dev-dev）：**0.21.0 发布与仓库卡片图标左移验证**。

  · `dev` 0.21.0 已推送；GitHub Actions 运行 `51006052201` 成功（后端、前端、镜像构建推送、smoke
    四个作业成功，PR-only 镜像作业按预期跳过，0 annotations）；GHCR 镜像
    `ghcr.io/zsrs2577/github-release-watch:0.21.0` digest 为
    `sha256:e5c883ad0bdd0f32bf2e6daa4530b385a5e0e1aa2cbd83c4a92765ab3a450510`；
  · 部署后验证：`/healthz` 返回 0.21.0；仓库列表构建产物包含 `repo-card-head-main`，主样式包含同名规则；
    图标与仓库名/`owner/repo` 位于左侧主区域，启用/待审标签保留右侧；日志 0 错误；版本 0.21.1。

- **0.21.0**（dev）：**结束 0.20.x 开发线，合并 dev-dev 并进入 0.21.0**。

  · 0.20.1 记录 0.20.0 发布与 Bitwarden 自动填充兼容验证；0.20.2 仓库卡片图标从右侧移到仓库名与
    `owner/repo` 左侧，启用/待审标签保留在右侧；
  · 推送 dev 触发 GitHub Actions（后端测试、前端类型检查/构建、GHCR 镜像构建推送、镜像 /healthz 冒烟）；
  · 版本号提升至 0.21.0，uv.lock 同步。

### 0.20.x

- **0.20.2**（dev-dev）：**仓库卡片图标移到仓库名与 `owner/repo` 左侧**。

  · 用户反馈图标显示在卡片右侧、与启用状态标签并排看起来奇怪；调整卡片头部结构，图标与仓库名/
    `owner/repo` 组成左侧主区域，启用/待审标签保留在右侧；
  · 前端 `vue-tsc` 与 Vite build 通过；版本 0.20.2。

- **0.20.1**（dev-dev）：**0.20.0 发布与 Bitwarden 自动填充兼容验证**。

  · `dev` 0.20.0 已推送；GitHub Actions 运行 `50999098110` 成功（后端、前端、镜像构建推送、smoke
    四个作业成功，PR-only 镜像作业按预期跳过，0 annotations）；GHCR 镜像
    `ghcr.io/zsrs2577/github-release-watch:0.20.0` digest 为
    `sha256:5cce0b4e3322e499f11f0e905f9a7b19bf546895d5a117a24c7a97d425932dd8`；
  · 部署后验证：`/healthz` 返回 0.20.0；登录页与全局 TOTP 模态构建产物包含 `login-password`、
    `login-totp`、`elevate-totp`、`one-time-code` 等字段标记；SSR 验证 Naive UI `input-props` 已把
    `id`/`name`/`autocomplete`/`inputmode` 渲染到真实 `<input>`；日志 0 错误；
  · 使用提示：Bitwarden 需启用内嵌自动填充菜单，登录项保存站点 URI 与 TOTP 密钥（集成验证器），
    聚焦密码框或 TOTP 框后选择内嵌菜单中的登录项/TOTP 即可；版本 0.20.1。

- **0.20.0**（dev）：**结束 0.19.x 开发线，合并 dev-dev 并进入 0.20.0**。

  · 0.19.1 记录 0.19.0 发布与版本号规则重置错位修复验证；0.19.2 登录密码与 TOTP 输入框改用
    Naive UI `input-props` 将 `autocomplete`/`name`/`id`/`inputmode` 绑定到真实 `<input>`，支持
    Bitwarden 内嵌自动填充与 TOTP 填充；
  · 推送 dev 触发 GitHub Actions（后端测试、前端类型检查/构建、GHCR 镜像构建推送、镜像 /healthz 冒烟）；
  · 版本号提升至 0.20.0，uv.lock 同步。

### 0.19.x

- **0.19.2**（dev-dev）：**登录密码与 TOTP 输入框兼容 Bitwarden 自动填充**。

  · 资料确认：Bitwarden 浏览器扩展通过内嵌自动填充菜单支持登录凭据与 TOTP（需已启用内嵌菜单、
    登录项保存了站点 URI 与 TOTP 密钥）；TOTP 字段应使用标准 `autocomplete="one-time-code"`，
    登录密码字段使用 `autocomplete="current-password"`；字段识别依赖真实 `<input>` 上的
    `autocomplete`/`name`/`id`/`inputmode` 等属性；
  · 根因：Naive UI 的 `n-input` 不会把 `autocomplete`、`inputmode` 透传到内部 `<input>`，这些属性
    实际落在组件外层 `div`，导致 Bitwarden 无法识别登录页密码框与 TOTP 框；
  · 修复：登录页密码框、登录页 TOTP 框与全局二次验证 TOTP 模态改用 `:input-props` 直接绑定真实
    `<input>`，补齐 `name`、`id`、`autocomplete`、`inputmode`、`pattern`、`aria-label` 等标记；
  · 验证：前端 `vue-tsc` 与 Vite build 通过，构建产物确认字段属性进入真实 input 配置；版本 0.19.2。

- **0.19.1**（dev-dev）：**0.19.0 发布与版本号规则重置错位修复验证**。

  · `dev` 0.19.0 已推送；GitHub Actions 运行 `50988440716` 成功（后端、前端、镜像构建推送、smoke
    四个作业成功，PR-only 镜像作业按预期跳过，0 annotations）；GHCR 镜像
    `ghcr.io/zsrs2577/github-release-watch:0.19.0` digest 为
    `sha256:4c0a349cd68ae42b2053c9c48fbbe4ce5d8952524a7d15aee979256ae49e77ce`；
  · 数据审计：9 个仓库的 release `source_url` 均属于对应仓库，未发生跨仓库串库；仅 Bililive Go
    因历史 `0.22.x`（2018/2019）与当前 `v0.8.x`（2026）版本号规则重置而错位；
  · 部署后验证：Bililive Go 的 `latest_release` 立即从旧逻辑的 `0.22.12` 修正为 `v0.8.4`；
    版本时间线顺序变为 `v0.8.4, v0.8.3, v0.8.2, 0.22.12, …, 0.22.6`（无发布时间旧 tag 置后）；
    触发一次检查（任务 #519）后 `last_version` 由 `0.22.12` 校正为 `v0.8.4`，未新增旧版本；
    全部 9 个仓库的 `last_version` 与 `latest_release` 一致；日志 0 ERROR/Traceback/写锁错误；
  · 说明：`0.22.x` 是 Bililive Go 仓库自身真实存在的历史 tag，未删除历史数据，仅修正最近版本判断与
    时间线排序；版本 0.19.1。

- **0.19.0**（dev）：**结束 0.18.x 开发线，合并 dev-dev 并进入 0.19.0**。

  · 0.18.1 记录 0.18.0 发布与箭头排序/固定发布工作流验证；0.18.2 修复版本号规则重置错位：baseline
    与最近版本按发布时间优先，增量发现支持发布时间更新的低语义版本，无发布时间旧 tag 不再置顶或
    压过带时间版本；`last_version`/`latest_release`/版本时间线同步修正；
  · 推送 dev 触发 GitHub Actions（后端测试、前端类型检查/构建、GHCR 镜像构建推送、镜像 /healthz 冒烟）；
  · 版本号提升至 0.19.0，uv.lock 同步。

### 0.18.x

- **0.18.2**（dev-dev）：**修复版本号规则重置导致的最近版本/时间线错位**。

  · 现象与定位：Bililive Go 历史 tag 为 `0.22.x`（2018/2019），当前版本号为 `v0.8.x`（2026）；
    旧逻辑按语义版本最大判断最近版本，导致 `last_version=0.22.12`、baseline 选中旧 tag、
    无发布时间的旧 tag 因 `COALESCE(published_at, fetched_at)` 排在时间线最前；数据本身未跨仓库串库
    （所有 release 的 `source_url` 均属于对应仓库）；
  · 修复：baseline 优先选最近发布时间的版本（带时间优先，不足时再补无时间 tag）；增量发现以发布时间
    为主，发布时间更新的低语义版本仍入库，无发布时间旧 tag 不参与已有带时间版本的增量发现；
    `last_version`、`latest_release` 与版本时间线均按发布时间优先、无发布时间条目置后；仍保留
    同发布时间下的语义版本比较与版本回归保护；
  · 测试：新增版本号规则重置回归测试（baseline、last_version、latest_release、时间线排序、后续
    低语义新版本发现）；后端 184 测试通过；版本 0.18.2。

- **0.18.1**（dev-dev）：**0.18.0 发布与箭头排序/固定发布工作流验证**。

  · `dev` 0.18.0 已推送；GitHub Actions 运行 `50968292705` 成功（后端、前端、镜像构建推送、smoke
    四个作业成功，PR-only 镜像作业按预期跳过，0 annotations）；GHCR 镜像
    `ghcr.io/zsrs2577/github-release-watch:0.18.0` digest 为
    `sha256:2b09e43cd5c9e331804cfe352d6eb551cd70922796b4bc772bb6501c3b9ab934`；
  · 迁移验证：schema 6 → 7；`repos.sort_order` 按分组内原顺序初始化（AI Agent 0/1/2、
    录播软件 0/1/2/3、未分组 0/1），9 个仓库与分组均保留；
  · 本地测试容器已替换为 CI 镜像并运行在 `127.0.0.1:34423`，`/healthz` 返回 0.18.0；构建资源包含
    上移/下移分组与仓库箭头相关代码；部署后日志 0 ERROR/Traceback/写锁错误；
  · 在线验证：未分组中 Airhand 上移一位后与 Arke 交换、下移一位后恢复原顺序；顶部仓库上移返回
    `moved:false`；接口返回码与审计正常；验证后仓库顺序已还原；
  · 固定发布工作流已写入 `AGENTS.md`、`docs/DEVELOPMENT.md` 8.3、`README.md`、`docs/PROJECT_INIT.md`
    与 `VERSION.md`，后续推送与 CI/CD 发布不再逐次询问确认；版本 0.18.1。

- **0.18.0**（dev）：**结束 0.17.x 开发线，合并 dev-dev 并进入 0.18.0**。

  · 0.17.1 记录 0.17.0 发布与分组排序/图标来源/官网验证；0.17.2 分组标题行右侧改为 ↑/↓ 箭头，仓库
    卡片底部新增 ↑/↓ 单步排序（迁移 v7 `repos.sort_order`、`POST /api/repos/{id}/move`，创建/换组/删组
    均维护顺序），并新增 `AGENTS.md` 与发布工作流文档，固定授权推送 GitHub/CI/CD 无需逐次确认；
  · 推送 dev 触发 GitHub Actions（后端测试、前端类型检查/构建、GHCR 镜像构建推送、镜像 /healthz 冒烟）；
  · 版本号提升至 0.18.0，uv.lock 同步。

### 0.17.x

- **0.17.2**（dev-dev）：**分组/仓库上下箭头排序与固定发布工作流文档**。

  · 分组标题行右侧的上移/下移改为 ↑/↓ 箭头（一次移动一位，边界置灰，含未分组）；
  · 仓库排序：数据库迁移 v7 为 `repos` 增加 `sort_order`，按分组内现有顺序初始化；新增
    `POST /api/repos/{id}/move`（`{"direction":"up|down"}`）同组内单步换位并写 `repo.move` 审计；
    列表按 `sort_order, id` 返回；新建仓库追加到组末、编辑换组追加到目标组末、删除分组按原顺序追加到
    未分组末尾；仓库卡片底部新增 ↑/↓ 箭头按钮（边界置灰，一次移动一位）；
  · 固定发布工作流：新增 `AGENTS.md`，更新 `docs/DEVELOPMENT.md` 第 8.3 节、`README.md`、
    `docs/PROJECT_INIT.md` 与 `VERSION.md` 的推送规则，明确推送 GitHub、触发/等待 CI/CD、拉取镜像
    替换本地容器为长期授权流程，不再逐次询问确认；
  · 后端 183 测试通过，前端 type-check/build 通过；版本 0.17.2。

- **0.17.1**（dev-dev）：**0.17.0 发布与分组排序/图标多来源/官网功能验证**。

  · `dev` 0.17.0 已推送；GitHub Actions 运行 `50964797970` 成功（后端、前端、镜像构建推送、smoke
    四个作业成功，PR-only 镜像作业按预期跳过，0 annotations）；GHCR 镜像
    `ghcr.io/zsrs2577/github-release-watch:0.17.0` digest 为
    `sha256:e65b3e3517f6985a1573b0db9016ae74754afb8953702ed9e0eff2cd0efc9c72`；
  · 本地测试容器已用该 CI 镜像替换并运行在 `127.0.0.1:34423`，`/healthz` 返回 0.17.0；
  · 迁移验证：schema 5 → 6；现有分组保留为 `AI Agent`、`录播软件`，新建系统分组「未分组」
    （`is_system=1`、最后一位）；9 个仓库全部保留，原 3 个 `group_id=NULL` 仓库迁入未分组；
  · 在线只读验证：原顺序重排接口 200；图标库搜索返回 `mdi:github` 等并有服务端 SVG 预览；官网
    `https://github.com` 自动捕获 favicon 并标准化为 PNG；图片链接下载 Iconify SVG 成功；
    前端构建产物包含设置项目图标/官网获取/图标库/上移/下移/打开官网等文案；
  · 部署后日志 0 ERROR/Traceback/写锁错误；版本 0.17.1。

- **0.17.0**（dev）：**结束 0.16.x 开发线，合并 dev-dev 并进入 0.17.0**。

  · 0.16.1 记录 0.16.0 发布与版本时间线概要展示验证；0.16.2 完成分组上移/下移排序（迁移 v6 将未分组
    改为系统分组并支持合并排序）、官网字段与卡片跳转图标、四种项目图标来源（官网 favicon 自动抓取、
    图片链接下载缓存、本地上传、Iconify 图标库搜索）与 Pillow 标准化/SVG 清洗、图标来源元数据回显；
  · 推送 dev 触发 GitHub Actions（后端测试、前端类型检查/构建、GHCR 镜像构建推送、镜像 /healthz 冒烟）；
  · 版本号提升至 0.17.0，uv.lock 同步（新增 pillow 依赖）。

### 0.16.x

- **0.16.2**（dev-dev）：**分组排序、多种项目图标来源与仓库官网地址**。

  · 分组排序：数据库迁移 v6 将「未分组」改为不可删除的系统分组（`repo_groups.is_system`），
    新增 `sort_order` 与 `PUT /api/repo-groups/order`；系统分组可通过排序接口与其他分组合并排序，
    删除返回 409 `GROUP_PROTECTED`；分组标题行右侧新增上移/下移按钮；新增分组默认插入在未分组前；
    现有分组与仓库保留，历史 `group_id=NULL` 仓库迁移至未分组；
  · 项目图标四种设置方式：官网地址自动抓取 favicon、图片链接下载缓存（之后可改链接重导）、
    本地上传、Iconify 图标库搜索；新增 `POST /api/icons/resolve`、`GET /api/icons/search`、
    `GET /api/icons/library-preview`；服务端用 Pillow 将栅格图标标准化为 128×128 PNG，SVG 清洗脚本/
    事件/外部引用后保留；图标来源元数据 `icon_source_type/icon_source_url` 入库，便于回显与改链接；
    拉取公网地址并做 SSRF 校验，配置 `github_proxy` 时先走代理失败后回退直连；
  · 官网地址：`repos.homepage_url`，创建/修改接口与编辑弹窗支持；卡片仓库名 `owner/repo` 旁显示
    官网跳转小图标（仅设置后显示）；
  · 测试覆盖分组排序/系统分组保护、官网字段、四种图标来源与 SSRF 拦截；后端测试与前端
    type-check/build 通过；版本 0.16.2。

- **0.16.1**（dev-dev）：**0.16.0 发布与版本时间线概要展示验证**。

  · `dev` 0.16.0 已推送；GitHub Actions 运行 `50827552577` 成功（后端、前端、镜像构建推送、smoke
    四个作业成功，PR-only 镜像作业按预期跳过，0 annotations）；GHCR 镜像
    `ghcr.io/zsrs2577/github-release-watch:0.16.0` digest 为
    `sha256:84a8e0d6812cbf73418d9970f544fd8611f682a1d776399dd8dae85a3fe440b3`；
  · 本地测试容器已用该 CI 镜像替换并运行在 `127.0.0.1:34423`，`/healthz` 返回 0.16.0；构建产物
    `RepoDetailView-MLPre47C.js` 等包含 `version-item-summary` 样式类；
  · 当前 43 条审核全部有版本概要；无活动任务；部署后日志 0 ERROR/Traceback/写锁错误；
  · 版本 0.16.1。

- **0.16.0**（dev）：**结束 0.15.x 开发线，合并 dev-dev 并进入 0.16.0**。

  · 0.15.1 记录 0.15.0 发布与仓库分组/图标迁移验证；0.15.2 版本列表条目新增 `summary`，仓库详情页
    版本时间线每条内嵌 12px 小字号「版本概要」，便于快速判断是否需要进入详情；
  · 推送 dev 触发 GitHub Actions（后端测试、前端类型检查/构建、GHCR 镜像构建推送、镜像 /healthz 冒烟）；
  · 版本号提升至 0.16.0，uv.lock 同步。

### 0.15.x

- **0.15.2**（dev-dev）：**版本时间线条目内嵌小字号版本概要**。

  · 版本列表接口 `GET /api/repos/{id}/versions` 每个条目新增 `summary` 字段（取自审核
    `draft_json.summary`，无概要时为 `null`）；
  · 仓库详情页「版本时间线」每条在版本号/标签与元信息下方展示「版本概要」，使用 12px 小字号、低对比
    段落和左侧细线，便于快速浏览并判断是否需要进入详情；没有概要不显示，右侧「查看详情 →」保留；
  · 版本列表测试断言 `summary`；后端测试与前端 type-check/build 通过；版本 0.15.2。

- **0.15.1**（dev-dev）：**0.15.0 发布与仓库分组/图标迁移验证**。

  · `dev` 0.15.0 已推送；GitHub Actions 运行 `50808527792` 成功（后端、前端、镜像构建推送、smoke
    四个作业成功，PR-only 镜像作业按预期跳过，0 annotations）；GHCR 镜像
    `ghcr.io/zsrs2577/github-release-watch:0.15.0` digest 为
    `sha256:91ea8d301df5c8d2cfaf027d4c98ed88d7a72af6159ab80c54496b5dd18c159c`；
  · 本地测试容器已用该 CI 镜像替换并运行在 `127.0.0.1:34423`，`/healthz` 返回 0.15.0；
  · 迁移验证：schema 4 → 5，`repo_groups` 表与 `repos.group_id/icon_mime/icon_data` 列已创建；
    现有 4 个仓库全部保留且 `group_id=NULL`（归入「未分组」），已有 0 个分组；
  · 前端构建产物包含「新增分组」「默认分组，不可删除」「项目图标」「导入图标」；`/api/repo-groups`
    未登录返回 401；部署后日志 0 ERROR/Traceback/写锁错误；
  · 版本 0.15.1。

- **0.15.0**（dev）：**结束 0.14.x 开发线，合并 dev-dev 并进入 0.15.0**。

  · 0.14.1 记录 0.14.0 发布与仓库卡片外链验证；0.14.2 完成仓库卡片精简（移除配置标签行、缩窄网格）、
    仓库分组折叠/新增/删除（删除后仓库归入不可删除的未分组、新增/编辑仓库可选分组）与项目图标
    （数据库迁移 v5：repo_groups 表、repos.group_id/icon_mime/icon_data；PNG/JPEG/WebP/GIF/ICO ≤512 KB，
    卡片右侧展示，不导入不显示）；新增 `/api/repo-groups*` 与 `/api/repos/{id}/icon`；
  · 推送 dev 触发 GitHub Actions（后端测试、前端类型检查/构建、GHCR 镜像构建推送、镜像 /healthz 冒烟）；
  · 版本号提升至 0.15.0，uv.lock 同步。

### 0.14.x

- **0.14.2**（dev-dev）：**仓库卡片精简、分组折叠与项目图标**。

  · 卡片精简/缩窄：移除卡片中的渠道/来源/间隔/基线/代理标签行（编辑弹窗已包含全部字段）；网格改为
    `repeat(auto-fit, minmax(360px, 1fr))`，卡片间距与内边距收紧；
  · 仓库分组：数据库迁移 v5 新增 `repo_groups` 表与 `repos.group_id`（NULL 即不可删除的隐式「未分组」）；
    新增 `GET/POST /api/repo-groups`、`DELETE /api/repo-groups/{id}`（删除分组把组内仓库置为未分组，
    保留名/重名校验）；仓库创建支持 `group_id`，修改支持 `group_id`（`null` 移入未分组）；
    页面按分组展示，标题行左侧折叠按钮（折叠状态写入 localStorage）、右侧删除分组按钮，右上角新增分组，
    新增/编辑仓库可选择分组，未选择默认归入未分组；
  · 项目图标：数据库迁移 v5 新增 `repos.icon_mime`、`repos.icon_data`；创建/修改仓库支持
    `icon_data`（PNG/JPEG/WebP/GIF/ICO base64 data URL，原始 ≤512 KB 并校验文件头）与
    `clear_icon`；`GET /api/repos/{id}/icon` 返回图标（URL 带内容哈希便于缓存）；卡片在项目名称/仓库名
    右侧显示图标，未导入不显示；新增/编辑弹窗可导入、更换、移除图标；
  · 测试新增分组 CRUD/删除归入未分组/仓库分组设置与图标上传、读取、清除用例；后端 180 测试、
    前端 type-check/build 通过；版本 0.14.2。

- **0.14.1**（dev-dev）：**0.14.0 发布与仓库卡片外链验证**。

  · `dev` 0.14.0 已推送；GitHub Actions 运行 `50765755536` 成功（后端、前端、镜像构建推送、smoke
    四个作业成功，PR-only 镜像作业按预期跳过，0 annotations）；GHCR 镜像
    `ghcr.io/zsrs2577/github-release-watch:0.14.0` digest 为
    `sha256:4e2178fdfbfdb37d609634ccb52f56ce09016e117bb100ef67013edbcbd30f9d`；
  · 本地测试容器已用该 CI 镜像替换并运行在 `127.0.0.1:34423`，`/healthz` 返回 0.14.0；构建产物
    `ReposView-C7TJ2IB6.js` 包含「在 GitHub 打开」提示，仓库卡片 `owner/repo` 外链已生效；
  · 部署后日志 0 ERROR/Traceback/写锁错误；版本 0.14.1。

- **0.14.0**（dev）：**结束 0.13.x 开发线，合并 dev-dev 并进入 0.14.0**。

  · 0.13.1 记录 0.13.0 发布、版本概要生成与 42 条历史审核概要补全验证；0.13.2 仓库卡片标题下方
    `owner/repo` 改为外部链接，点击在新标签页打开对应 GitHub 仓库；无后端改动；
  · 推送 dev 触发 GitHub Actions（后端测试、前端类型检查/构建、GHCR 镜像构建推送、镜像 /healthz 冒烟）；
  · 版本号提升至 0.14.0，uv.lock 同步。

### 0.13.x

- **0.13.2**（dev-dev）：**仓库卡片 owner/repo 可直接跳转 GitHub 仓库**。

  · 仓库列表卡片的标题仍进入仓库详情；标题下方的 `owner/repo` 改为外链，在新标签页打开对应
    GitHub 仓库（`target="_blank"` + `rel="noopener noreferrer"`，并带跳转提示 title）；
  · 无后端改动；前端 type-check / build 通过；版本 0.13.2。

- **0.13.1**（dev-dev）：**0.13.0 发布与版本概要生成/补全验证**。

  · `dev` 0.13.0 已推送；GitHub Actions 运行 `50759935720` 成功（后端、前端、镜像构建推送、smoke
    四个作业成功，PR-only 镜像作业按预期跳过，0 annotations）；GHCR 镜像
    `ghcr.io/zsrs2577/github-release-watch:0.13.0` digest 为
    `sha256:aaabd7649d92765d1273110b478fa90dcab053c455c7365ac9922e81d4354094`；
  · 本地测试容器已用该 CI 镜像替换并运行在 `127.0.0.1:34423`，`/healthz` 返回 0.13.0；
  · 版本详情页已在「结构化审核结果」上方展示「版本概要」卡片（构建产物包含「版本概要」「AI 总结」
    等文案）；审核输出升级为 `audit_v2` / `audit_schema_v2`，自动生成 `summary`；
  · 历史审核概要补全：在容器内执行 `python -m app.cli summarize-audits`，42 条审核全部补生成版本概要，
    失败 0，跳过 0；审核状态保持 42 条 approved，已有通过结果、草稿/定稿和审核时间未改动（如
    `v0.14.1` 审核时间仍为 2026-12-20 16:06:35，概要为 207 字）；
  · 前一轮 0.12.0 的 `v0.13.0` / `v0.14.0` 重新审核已由自动重试完成，当前 audits 全部 approved；
    部署后日志 0 ERROR/Traceback/写锁错误，无活动任务；版本 0.13.1。

- **0.13.0**（dev）：**结束 0.12.x 开发线，合并 dev-dev 并进入 0.13.0**。

  · 0.12.1 记录 0.12.0 发布与原文更新失效审核修复验证；0.12.2 审核提示词升级为 audit_v2，审核时
    自动生成 2～4 句版本概要 summary 写入 draft_json；版本详情在结构化审核结果上方展示「版本概要」；
    新增 `python -m app.cli summarize-audits [--force]` 为历史审核补生成概要且不改变审核状态；
  · 推送 dev 触发 GitHub Actions（后端测试、前端类型检查/构建、GHCR 镜像构建推送、镜像 /healthz 冒烟）；
  · 版本号提升至 0.13.0，uv.lock 同步。

### 0.12.x

- **0.12.2**（dev-dev）：**审核时自动生成版本概要并在结构化审核结果上方展示**。

  · 审核提示词升级为 `audit_v2` / `audit_schema_v2`：模型输出新增必填 `summary` 字段，要求用 2～4 句
    中文概括版本主题与最重要的 2～3 个功能/修复/性能/风险点，突出 breaking/security/major 风险，无用户
    可见变化时说明原因；`summary` 随草稿写入 `draft_json`，缓存 key 因提示词/ schema 版本升级自动失效；
  · 版本详情页在「结构化审核结果」上方新增「版本概要」卡片，展示 `draft_json.summary`；历史审核无概要
    时显示待生成提示；
  · 新增 `python -m app.cli summarize-audits [--force]`：用 `summary_v1` 轻量提示词基于已有结构化条目
    为旧审核补生成 `draft_json.summary`，只更新概要，不改变审核状态、草稿/定稿与审核时间；
  · 测试更新审核 schema/提示词断言，新增概要解析、旧审核概要补全（保持审核状态与调用记录）测试；
    后端 178 测试、前端 type-check/build 通过；版本 0.12.2。

- **0.12.1**（dev-dev）：**0.12.0 发布与原文更新失效审核修复验证**。

  · `dev` 0.12.0 已推送；GitHub Actions 运行 `50650935682` 成功（后端、前端、镜像构建推送、smoke
    四个作业成功，PR-only 镜像作业按预期跳过，0 annotations）；GHCR 镜像
    `ghcr.io/zsrs2577/github-release-watch:0.12.0` digest 为
    `sha256:a3c35ccced784345c07ce2472abf680f7c64cd5340e21297a16b25567f089bcf`；
  · 本地测试容器已用该 CI 镜像替换并运行在 `127.0.0.1:34423`，`/healthz` 返回 0.12.0；
  · 根因验证：`v0.14.1` 初次抓取（run 171）为 Atom/短正文，审核任务 #202 仅用 692 prompt tokens
    生成“无明显用户可见变更”并自动通过；15:01 回填（run 187）更新为 14,011 字符完整 API 原文，但
    已通过审核未失效，旧结论一直保留；00:05 手动重审任务 #235 已生成完整逐条结果；
  · 修复验证：正文变化即作废旧审核并重新入队（`body_changed_versions`、`invalidated_audits`、清空
    草稿/定稿/置信度/风险标记并写入作废备注）；新增测试覆盖有/无 LLM 两种情况，后端 177 测试通过；
  · 历史陈旧审核修复：00:38 通过应用接口重新审核 `v0.13.0`、`v0.13.1`、`v0.13.2`、`v0.14.0`
    （任务 #239～#242）；`v0.13.1`（#240）、`v0.13.2`（#241）已重新审核并自动通过；`v0.13.0`
    （#239，LLM 502）与 `v0.14.0`（#242，LLM JSON 校验失败）3 次尝试失败后已分别由自动重试任务 #243、
    #244 接手，截至记录时仍在运行/排队，审核保持 draft（不会沿用旧通过结果），可在审核任务记录中查看；
  · 部署后日志 0 ERROR/Traceback/写锁错误；版本 0.12.1。

- **0.12.0**（dev）：**结束 0.11.x 开发线，合并 dev-dev 并进入 0.12.0**。

  · 0.11.1 记录 0.11.0 布局发布验证；0.11.2 修复原文更新后旧审核不失效：抓取/回填检测已有版本正文
    变化时，记录 `body_changed_versions`，清空并重置旧审核为待审（备注“原文已更新，旧审核已失效，待
    重新审核”），再自动重新入队审核；无 LLM 时保留待审；`invalidated_audits` 记录失效版本；补测试与文档；
  · 推送 dev 触发 GitHub Actions（后端测试、前端类型检查/构建、GHCR 镜像构建推送、镜像 /healthz 冒烟）；
  · 版本号提升至 0.12.0，uv.lock 同步。

### 0.11.x

- **0.11.2**（dev-dev）：**原文更新后自动作废旧审核并重新审核**。

  · 根因定位：`v0.14.1` 最初在 GitHub API 限流时经 Atom 抓到短正文并完成审核/自动通过（“无明显用户
    可见变更”）；之后 OAuth 恢复，回填把正文更新为 14,011 字符的完整 API 原文，但旧的已通过审核未
    失效，页面出现“明明有原文，审核却没变化”；20 日 00:05 手动重新审核（任务 #235）已生成完整逐条结果；
  · 抓取处理器修复：已有版本正文变化时记录 `body_changed_versions`；旧审核若为 `approved`/`rejected`
    或带内容的 `draft`，立即重置为 `draft` 并清空草稿/定稿/置信度/高风险标记，写入
    「原文已更新，旧审核已失效，待重新审核」，再按抓取/回填路径重新入队审核；无 LLM 时保留待审，
    不再保留旧通过结果；`run.meta` 记录 `invalidated_audits`；
  · 测试新增/更新：正文变化触发审核失效与重新审核、无 LLM 时作废原通过审核；后端 177 测试通过；
  · 历史陈旧审核排查：`v0.13.0`、`v0.13.1`、`v0.13.2`、`v0.14.0` 的审核早于 20 日 15:01 的回填正文
    更新，将在部署后重新审核；版本 0.11.2。

- **0.11.1**（dev-dev）：**0.11.0 发布与仓库详情布局调整验证**。

  · `dev` 0.11.0 已推送；GitHub Actions 运行 `50648424541` 成功（后端、前端、镜像构建推送、smoke
    四个作业成功，PR-only 镜像作业按预期跳过，0 annotations）；GHCR 镜像
    `ghcr.io/zsrs2577/github-release-watch:0.11.0` digest 为
    `sha256:d8ce9739577a17438169dcf67b1f08e867cd9799093f117a2a65e87aa91b6465`；
  · 本地测试容器已用该 CI 镜像替换并运行在 `127.0.0.1:34423`，`/healthz` 返回 0.11.0；
  · 仓库详情页“最近运行”已移到版本时间线（含基线版本）下方，顺序为：配置摘要/运行状态与统计 →
    版本时间线 → 最近运行；构建产物 `RepoDetailView-Do1WvLYo.js` 中“版本时间线”先于“最近运行”；
    页头与时间线的「彻底重新获取」入口保留；
  · 部署后日志 0 ERROR/Traceback/写锁错误；版本 0.11.1。

- **0.11.0**（dev）：**结束 0.10.x 开发线，合并 dev-dev 并进入 0.11.0**。

  · 0.10.1 记录 0.10.0 发布与审核任务记录可见性验证；0.10.2 调整仓库详情页布局：配置摘要/运行状态与统计
    → 版本时间线（含基线版本）→ 最近运行；无后端改动；
  · 推送 dev 触发 GitHub Actions（后端测试、前端类型检查/构建、GHCR 镜像构建推送、镜像 /healthz 冒烟）；
  · 版本号提升至 0.11.0，uv.lock 同步。

### 0.10.x

- **0.10.2**（dev-dev）：**仓库详情布局调整——最近运行移到基线/版本时间线下面**。

  · 仓库详情页区块顺序调整为：配置摘要/运行状态与统计 → 版本时间线（含基线版本） → 最近运行；
    「彻底重新获取」入口保留在页头与版本时间线右上角；无后端改动；
  · 前端 `vue-tsc` / Vite build 通过；版本 0.10.2。

- **0.10.1**（dev-dev）：**0.10.0 发布与审核任务记录可见性验证**。

  · `dev` 0.10.0 已推送；GitHub Actions 运行 `50646584427` 成功（后端、前端、镜像构建推送、smoke
    四个作业成功，PR-only 镜像作业按预期跳过，0 annotations）；GHCR 镜像
    `ghcr.io/zsrs2577/github-release-watch:0.10.0` digest 为
    `sha256:868c62ba89142d501f450adfd02a6f08d6e774b1603a283f8a2641a777981044`；
  · 本地测试容器已用该 CI 镜像替换并运行在 `127.0.0.1:34423`，`/healthz` 返回 0.10.0；`/api/audit-jobs`
    已注册（未登录返回 401），前端构建产物包含「审核任务记录」「失败自动重试」「仅随仓库筛选变化」等文案；
  · 任务 #229 定位与结果：它是 `v0.12.0` 的 `audit_release` 任务，3 次尝试后于 23:25 失败（LLM 上游
    502/输出校验失败）；之后自动重试产生 #231、#233，均在 3 次尝试后失败；#234 于 23:58 完成，
    「v0.12.0」审核随后自动通过；当前 audits 为 approved 32，无 queued/running 活动任务；
  · 这些审核任务现在可在版本详情「审核任务记录」卡片和 `/runs` 的「审核任务记录」列表查看（含任务 ID、
    关联版本、状态、尝试次数、最近错误、租约/时间）；版本详情会对 queued/running 任务给出提示；
  · 部署后日志 0 ERROR/Traceback/写锁错误；版本 0.10.1。

- **0.10.0**（dev）：**结束 0.9.x 开发线，合并 dev-dev 并进入 0.10.0**。

  · 0.9.1 记录 0.9.0 发布与正文缺失自动重取/人工兜底验证；0.9.2 新增审核任务记录可见性：
    `GET /api/audit-jobs`（支持 release/repo/status 筛选与分页）返回任务 ID、关联版本、触发、状态、
    尝试次数与最近错误；版本详情新增「审核任务记录」卡片与进行中任务提示；`/runs` 新增全局审核任务
    记录；解决任务 #229 只存在于 jobs 表、界面无可见入口的问题；
  · 推送 dev 触发 GitHub Actions（后端测试、前端类型检查/构建、GHCR 镜像构建推送、镜像 /healthz 冒烟）；
  · 版本号提升至 0.10.0，uv.lock 同步。

### 0.9.x

- **0.9.2**（dev-dev）：**审核任务记录可见性**。

  · 新增 `GET /api/audit-jobs?release_id=&repo_id=&status=&page=&page_size=`，按 `updated_at`
    倒序返回审核任务 `id`、关联版本/仓库、触发来源、状态、尝试次数、最近错误、可用/租约时间与创建/更新时间；
  · 版本详情新增「审核任务记录」卡片（最近 10 条）与进行中任务提示（任务 ID、状态、尝试次数、最近错误）；
    点击重新审核遇到已有任务时提示查看该卡片；运行记录页新增全局审核任务记录与分页，仅随仓库筛选变化；
  · 原因定位：任务 #229 是 `v0.12.0` 的 `auto_retry` 审核任务，核查时状态 running、已尝试 3 次，最近错误为
    LLM 输出校验失败（JSON 解析失败）或上游 502；此前 `runs` 只记录抓取运行，审核任务仅在 jobs 表，
    页面没有可见入口；现在版本详情与运行记录页均可查看；
  · 新增 `AuditJobTable` 组件、类型、端点与状态/触发标签；更新 API/PROJECT_INIT/README；
    后端 176 测试、前端 type-check/build 通过；版本 0.9.2。

- **0.9.1**（dev-dev）：**0.9.0 发布与正文缺失自动重取/人工兜底验证**。

  · `dev` 0.9.0 已推送；GitHub Actions 运行 `50600167571` 成功（后端、前端、镜像构建推送、smoke
    四个作业成功，PR-only 镜像作业按预期跳过，0 annotations）；GHCR 镜像
    `ghcr.io/zsrs2577/github-release-watch:0.9.0` digest 为
    `sha256:5312d08b011d774c59bd73d6046cda20a7ec14465b00bcdc3138e5d8c55653d2`；
  · 本地测试容器已用该 CI 镜像替换并运行在 `127.0.0.1:34423`，`/healthz` 返回 0.9.0；迁移 v4
    （`releases.refetch_attempts`/`refetch_attempted_at`）启动时应用；数据、审核与设置保留；
  · 实时验证正文缺失自动重取与人工兜底：启动后自动发现仓库 `Koimsurai/Arke` 的 6 个无正文版本，
    16:16:09 自动入队第 1 轮 backfill（任务 #190），16:17:09 入队第 2 轮（任务 #191，上限 2）；
    两轮均走 `atom+git` 仍无正文，16:17:19 这 6 个版本自动转为 `failed` 审核，错误为
    「正文为空：自动重新获取 2 次后仍无正文，请人工处理」，重试计数均为 2，无活动任务；
  · 当前审核统计 approved 25 / failed 6，失败待审队列可见；自动通过未被触发（空白正文守卫生效）；
    前端构建产物包含「无正文」「重新获取正文」「彻底重新获取」「正文缺失自动重试次数」；
    部署后日志 0 ERROR/Traceback/写锁错误；
  · 当前 GitHub OAuth 仍未连接，旧版本正文无法走认证 API；重新连接 OAuth 后，在版本详情点击
    「重新获取正文」或仓库点击「彻底重新获取」会重置重试计数并补全正文，随后自动补审；版本 0.9.1。

- **0.9.0**（dev）：**结束 0.8.x 开发线，合并 dev-dev 并进入 0.9.0**。

  · 0.8.1 记录 0.8.0 发布与 OAuth 续期/401 回退验证；0.8.2 新增正文缺失有上限自动重取、人工兜底与
    空白禁止自动通过：`version_refetch_max_attempts`（默认 2，0 关闭）、`releases.refetch_attempts`/
    `refetch_attempted_at` 与迁移 v4；调度器自动入队回填，次数耗尽转失败待审队列，人工可彻底重新获取；
    自动通过新增空白正文守卫；版本详情新增重新获取正文入口；
  · 推送 dev 触发 GitHub Actions（后端测试、前端类型检查/构建、GHCR 镜像构建推送、镜像 /healthz 冒烟）；
  · 版本号提升至 0.9.0，uv.lock 同步。

### 0.8.x

- **0.8.2**（dev-dev）：**正文缺失有上限自动重取、人工兜底与空白禁止自动通过**。

  · 新增 `version_refetch_max_attempts`（默认 2，范围 0–10；0 关闭自动重取）；新增
    `releases.refetch_attempts`、`refetch_attempted_at` 字段与迁移 v4；
  · 调度器每轮扫描启用仓库中正文缺失（`raw_body` 为空/空白）的版本：未达次数上限时自动入队
    `backfill` 重新获取，入队间隔 60s 起指数退避；正文补全后计数清零；
  · 自动重新获取次数耗尽仍为空时，创建/更新 `audits.status=failed`（错误以「正文为空：」开头）
    进入失败待审队列交人工处理，不再自动循环；人工「彻底重新获取」会重置计数并立即入队；
  · 自动通过新增空白正文守卫：`raw_body` 为空的版本一律不自动通过，即使存在历史残留的高置信度草稿
    或批量应用自动通过设置也一样；失败待审记录不会被自动通过；
  · 人工入口：仓库操作与时间线新增「彻底重新获取」（原 backfill，重置计数并补正文/补审）；版本详情新增
    「重新获取正文」（`POST /api/versions/{id}/refetch`，重置该版本计数并入队仓库回填，需 elevate）；
    版本列表/详情返回 `has_body`、`refetch_attempts`、`refetch_attempted_at`，时间线展示「无正文」标签；
  · 测试：新增正文字段/迁移/设置、自动重取成功与耗尽转失败待审、人工重取重置、空白禁止自动通过；
    后端 175 测试通过，前端 `vue-tsc`/Vite build 通过；
  · 版本 0.8.2。

- **0.8.1**（dev-dev）：**0.8.0 发布与 OAuth 续期/401 回退验证**。

  · `dev` 0.8.0 已推送；GitHub Actions 运行 `50497586639` 成功（后端、前端、镜像构建推送、smoke
    四个作业成功，PR-only 镜像作业按预期跳过，0 annotations）；GHCR 镜像
    `ghcr.io/zsrs2577/github-release-watch:0.8.0` digest 为
    `sha256:03ab23e07aef5a68c2ff9f6039c0bce3d7e023132f06ce95c18c2283456a729d`；
  · 本地测试容器已用该 CI 镜像替换并运行在 `127.0.0.1:34423`，`/healthz` 返回 0.8.0；数据、审核、
    OAuth 授权与既有设置保留，无新增数据库迁移；
  · 验证旧版无 refresh token 的过期授权：0.8.0 启动后触发仓库 1、2 抓取，均先用旧 token 调 API 得到
    HTTP 401，随后当次自动改走匿名 API；仓库 2 走 `api` 成功，仓库 1 因匿名 API 当时触发 403 限流，
    自动继续回退 `atom+git` 成功；失效的 `github_oauth_token` 自动清除，日志记录
    “GitHub OAuth 授权已失效，已清除本地 token”；当前 fetch 任务 done 104 / failed 4（均为历史失败），
    无活动任务；audits 仍 approved 25；部署后日志 0 ERROR/Traceback/写锁错误；
  · 当前 GitHub OAuth 已断开，需要在设置页重新连接一次以获取 refresh token；之后 token 到期前 5 分钟
    自动续期并轮换 refresh token；
  · 前端构建产物包含 OAuth 到期时间/自动续期与更新后的教程；版本 0.8.1。

- **0.8.0**（dev）：**结束 0.7.x 开发线，合并 dev-dev 并进入 0.8.0**。

  · 0.7.1 记录 0.7.0 发布、CI 镜像替换与失败审核自动重试验证；0.7.2 修复 12-19 17:27/18:32 抓取失败：
    OAuth 授权约 8 小时后 API 全部 401，旧版本未保存 refresh token；现回调保存 refresh token 与过期时间，
    抓取前自动续期并轮换 refresh token；Releases/Tags API 401 时当次回退匿名 API 并清理失效 token；
    全来源失败错误包含具体来源原因；OAuth 面板显示到期时间/自动续期；教程与文档同步；
  · 推送 dev 触发 GitHub Actions（后端测试、前端类型检查/构建、GHCR 镜像构建推送、镜像 /healthz 冒烟）；
  · 版本号提升至 0.8.0，uv.lock 同步。

### 0.7.x

- **0.7.2**（dev-dev）：**GitHub OAuth refresh token 自动续期与 401 回退（抓取失败修复）**。

  · 定位 12-19 17:27/18:32 抓取失败：OAuth 授权在连接约 8 小时后 GitHub API 全部返回
    `401 Bad credentials`，旧版本仅保存 access token、没有 refresh token，无法续期；同时段抓取出网又遇到
    TLS 中断，导致 Releases API、Atom 与 git 三类回退全部失败；
  · 回调新增保存 refresh token（独立加密 secret `github_oauth_refresh_token`）与
    `expires_at`/`refresh_token_expires_at`；抓取前在 access token 到期前 5 分钟使用 refresh token 自动续期，
    轮换 refresh token；续期被明确拒绝时清除本地授权，临时网络错误保留凭据；
  · Releases/Tags API 带 token 返回 401 时当次自动以匿名 API 重试并清理失效 token；全来源失败时错误
    信息包含各来源具体原因（例如 `releases_api: HTTP 401 ...；atom: 网络错误 ...`）；
  · 设置页 OAuth 面板显示 token 到期时间与“自动续期：已启用/未启用”；教程更新为可保持
    Expire user access tokens 默认勾选；旧连接需重新授权一次以启用续期；
  · 测试：新增 OAuth 回调 refresh token/过期时间、自动续期轮换、refresh 被拒清理、API 401 匿名回退与
    失效 token 清理用例；后端 169 测试通过，前端 `vue-tsc`/Vite build 通过；
  · 版本 0.7.2。

- **0.7.1**（dev-dev）：**0.7.0 发布与失败审核自动重试验证**。

  · `dev` 0.7.0 已推送；GitHub Actions 运行 `50488398050` 成功（后端、前端、镜像构建推送、smoke
    四个作业成功，PR-only 镜像作业按预期跳过，0 annotations）；GHCR 镜像
    `ghcr.io/zsrs2577/github-release-watch:0.7.0` digest 为
    `sha256:9949b3cfc63db7d57cc4f2ef64b8238615f981a9a46a3a26d3bff42c18afe895`；
  · 本地测试容器已用该 CI 镜像替换并运行在 `127.0.0.1:34423`，`/healthz` 返回 0.7.0；迁移 v3
    （`audits.auto_retry_round`）启动时自动应用；数据、管理员凭据、TOTP 与既有设置保留；
  · 启动后 2 条历史失败审核（`v0.3.0-rc.1`、`v0.13.2`）在无人工操作的情况下自动重新入队并运行：
    `v0.3.0-rc.1` 首次自动重试即成功；`v0.13.2` 首次自动重试仍校验失败，随后按任务级规则自动重试，
    在第 3 次尝试成功；两条均自动通过（`review_auto_retry_round` 成功后清零）；当前实例审核统计为
    approved 25、failed 0、draft 0，无活动任务，日志无 ERROR/Traceback/写锁错误；
  · 验证设置页构建产物包含「失败审核自动重试」「自动重试轮次上限」；`/settings` 与设置接口正常；
  · 版本 0.7.1。

- **0.7.0**（dev）：**结束 0.6.x 开发线，合并 dev-dev 并进入 0.7.0**。

  · 0.6.1 记录 0.6.0 发布、CI 镜像替换、自动通过与设置页目录验证；0.6.2 新增失败审核自动重试：
    LLM 输出校验失败改为任务级可重试；任务重试耗尽后，调度器将 LLM 输出校验、上游请求失败/超时/
    网络错误等已知可重试的 failed 审核自动重新入队（`review_auto_retry_enabled` 默认 true，
    `review_auto_retry_max_rounds` 默认 0 表示持续重试，可设置上限或关闭），成功后与手动重审重置轮次；
    迁移 v3 增加 `audits.auto_retry_round`；
  · 待审与自动通过设置组新增「失败审核自动重试」与「自动重试轮次上限」；
  · 推送 dev 触发 GitHub Actions（后端测试、前端类型检查/构建、GHCR 镜像构建推送、镜像 /healthz 冒烟）；
  · 版本号提升至 0.7.0，uv.lock 同步。

### 0.6.x

- **0.6.2**（dev-dev）：**失败审核自动重试**。

  · 将 `AuditValidationError` 从永久失败改为任务级可重试；LLM 输出校验失败按 `job_max_attempts`
    自动退避重试；
  · 新增失败审核自动重试：调度器识别 LLM 输出校验失败、上游请求失败/超时/网络错误等已知可重试错误，
    在任务重试耗尽后将 failed 审核自动重新入队；新增 `review_auto_retry_enabled`（默认 true）与
    `review_auto_retry_max_rounds`（默认 0，表示持续重试）；自动重试超过轮次上限后保持 failed；
    成功后自动重试轮次清零，手动重审也清零；
  · 新增 `audits.auto_retry_round` 字段与迁移 v3；
  · 测试：更新校验失败为任务级重试用例；新增自动重新入队、轮次上限、关闭开关、错误分类、成功后清零
    用例；后端 165 测试通过，前端 `vue-tsc`/Vite build 通过；
  · 设置页待审组增加自动重试开关与轮次上限；版本 0.6.2。

- **0.6.1**（dev-dev）：**0.6.0 发布、CI 镜像替换与自动通过/设置目录验证**。

  · `dev` 0.6.0 已推送；GitHub Actions 运行 `50064172080` 成功（后端、前端、镜像构建推送、smoke
    四个作业成功，PR-only 镜像作业按预期跳过，0 annotations）；GHCR 镜像
    `ghcr.io/zsrs2577/github-release-watch:0.6.0` digest 为
    `sha256:e4a78bdb844ea2466c628d901760c170665017cc93026196757343489abdfbc9`；
  · 本地测试容器已用该 CI 镜像替换并运行在 `127.0.0.1:34423`，`/healthz` 返回 0.6.0；数据、管理员凭据、
    TOTP 与 GitHub OAuth 连接保留；
  · 实例已启用自动通过（最低 high、高风险保护开启）：现有待审队列中 13 条高置信度且无高风险标记的
    审核立即自动通过，6 条带高风险标记的保留人工；历史 1 条失败审核保留；既有 1 条人工通过的高风险
    审核未被改写；自动通过的 `review_note` 为「系统自动通过：置信度 high，无高风险标记」；
  · 前端验证：`vue-tsc` 与 Vite build 通过；无头 Firefox 验证设置页右侧目录渲染 6 个分组、45 个字段
    锚点，字段/分组点击跳转与滚动高亮正确；SPA `/settings` 路由返回 200；
  · 版本 0.6.1。

- **0.6.0**（dev）：**结束 0.5.x 开发线，合并 dev-dev 并进入 0.6.0**。

  · 0.5.1 记录 0.5.0 发布、CI 镜像替换容器与写锁修复验证；0.5.2 新增待审队列自动通过与设置页右侧
    悬浮树形二级目录；
  · 自动通过：`review_auto_approve_enabled` / `review_auto_approve_min_confidence` /
    `review_auto_approve_skip_high_risk` 三项设置；新审核完成时按规则判断，保存规则时应用到现有
    `draft` 队列；活动重审任务中的草稿跳过；`review_note` 标记「系统自动通过」；
  · 设置页新增「待审与自动通过」分组，右侧目录按分组/字段锚点跳转并随滚动高亮；
  · 推送 dev 触发 GitHub Actions（后端测试、前端类型检查/构建、GHCR 镜像构建推送、镜像 /healthz 冒烟）；
  · 版本号提升至 0.6.0，uv.lock 同步。

### 0.5.x

- **0.5.2**（dev-dev）：**待审队列自动通过与设置页右侧悬浮目录**。

  · 自动通过：新增 `review_auto_approve_enabled`（默认 false）、`review_auto_approve_min_confidence`
    （默认 high）与 `review_auto_approve_skip_high_risk`（默认 true）；审核任务成功回写草稿后按规则判断，
    满足条件直接 `approved` 并写 `review_note`；保存三项自动通过设置时对现有 `draft` 队列立即应用一次，
    活动审核任务中的草稿跳过；批量人工通过仍禁止高风险；
  · 设置页：新增「待审与自动通过」分组；右侧新增悬浮树形目录（分组 + 字段二级锚点、滚动高亮、
    点击平滑跳转），窄屏自动隐藏；保存自动通过规则后提示已处理现有队列；
  · 测试：后端新增自动通过策略/活动任务保护/LLM 审核自动通过/设置列表用例；前端 `vue-tsc` 与 Vite build；
  · 本地提交，默认关闭；当前实例发布后启用；版本 0.5.2。

- **0.5.1**（dev-dev）：**0.5.0 发布、CI 镜像替换容器与写锁修复验证**。

  · `dev` 0.5.0 已推送；GitHub Actions 运行 `50049420654` 成功（5 个作业中 4 个成功，
    PR-only 的 image 作业按预期跳过，0 annotations）；`ghcr.io/zsrs2577/github-release-watch:0.5.0`
    可匿名拉取，digest 为 `sha256:5c2fe1e55eb6999245785325f8eae3ecf7c9a509dde1a3cab4ab21ffc9141700`；
  · 本地测试容器已用该 CI 镜像替换运行在 `127.0.0.1:34423`（对外监听 `0.0.0.0:34423`），
    `/healthz` 返回 `{"status":"ok","version":"0.5.0"}`；数据目录保留，管理员凭据、TOTP 与
    GitHub OAuth 连接不变；
  · 验证：TOTP 登录与 `/api/repos` 成功；教程子路由 `/settings/github-oauth-guide` 返回 HTTP 200，
    镜像内 `GitHubOAuthGuideView-*.js` 与设置页 `SettingsView-*.js` 均包含教程页与「配置教程」入口；
  · 升级后 20:21、20:24 两次自动抓取均完成；当前 24 个任务成功、1 个历史失败，20 个审核 draft、
    1 个历史 failed；升级后日志无 `database is locked` 或异常；
  · 版本 0.5.1。

- **0.5.0**（dev）：**结束 0.4.x 开发线，合并 dev-dev 并进入 0.5.0**。

  · 合并 0.4.x 收尾：0.4.1 记录 0.4.0 发布与本地实例验证；0.4.2 新增 GitHub OAuth 配置教程
    子路由 `/settings/github-oauth-guide` 与设置页入口；0.4.3 修复加仓库后 LLM / GitHub 抓取
    网络请求期间占用 SQLite 写锁、导致会话更新和调度器写入超时而页面卡死的问题，并新增回归测试；
  · 推送 dev 触发 GitHub Actions（后端测试、前端类型检查/构建、GHCR 镜像构建推送、镜像 /healthz 冒烟）；
  · 版本号提升至 0.5.0，uv.lock 同步。

### 0.4.x

- **0.4.3**（dev-dev）：**修复 SQLite 写锁导致加仓库后页面“死机”**。

  · 现象：加入 ~2 个仓库后生成 20 个自动审核任务；19:22–19:26 LLM 单次调用 25–60 秒，
    期间会话更新（每次请求写 last_seen_at）、调度器 tick 和其他任务大量报 `database is locked`，
    30 秒 busy timeout 到期后接口失败，页面表现为卡死；容器与宿主机资源正常，无 OOM；
  · 根因：审核任务在调用 LLM 前用同一 session flush 新建 audit 行，写事务跨越整个 LLM 网络请求；
    抓取任务在 `github_oauth_token` touch 后也在 GitHub 网络发现期间持有写事务；
  · 修复：`chat_completion` 发起 HTTP 前提交事务；`execute_fetch_job` 在 GitHub 发现前提交事务；
    新增 LLM 与抓取两条回归测试（网络请求期间另一条 SQLite 连接可写入），并确认旧代码会失败；
  · 本地验证：后端 155 个测试通过；故障队列已消化，恢复后 19 个 draft 审核、1 个因 LLM HTTP 504 /
    输出 JSON 校验失败标记 failed；当前运行容器仍为 0.4.0，本地修复版本 0.4.3 尚未推送；
  · 版本 0.4.3。


- **0.4.2**（dev-dev）：**新增 GitHub OAuth 配置教程子路由与设置页入口**。

  · 新增 `/settings/github-oauth-guide` 教程子路由：说明 OAuth App 与 GitHub App 的区别及正确入口，
    涵盖创建表单字段、回调地址、Client ID/Secret、取消过期 token、scope（`read:user` / `repo`）、
    `public_base_url`、代理与连接步骤、常见错误排错及官方文档来源；
  · 教程页面读取当前设置，实时展示当前回调地址与 OAuth 配置状态；
  · 设置页 GitHub OAuth 面板顶部新增「配置教程」按钮，可直接跳转教程；
  · 明确提示当前版本未实现 refresh token：当前创建页仍可取消 `Expire user access tokens`，
    但 GitHub 官方文档说明自 2027-01-05 起新注册的 OAuth App 仅支持 8 小时过期的用户访问令牌；
  · 仅本地 dev-dev 开发，本轮不推送远端，也不更新运行中的 0.4.0 容器；前端类型检查与构建通过；
  · 版本 0.4.2。

- **0.4.1**（dev-dev）：**本地测试实例启动与 0.4.0 发布验证**。

  · `dev` 0.4.0 已推送；GitHub Actions 运行 `49997285436` 全部成功（5 个作业，0 annotations），
    `ghcr.io/zsrs2577/github-release-watch:0.4.0` 可匿名拉取；
  · 本地测试实例（`temp/container-test`，不进版本库）已从 0.3.0 升级到 0.4.0 并运行在
    `127.0.0.1:34423`，`/healthz` 返回 `{"status":"ok","version":"0.4.0"}`；数据目录保留，
    管理员密码与 TOTP 密钥跨版本保持不变；
  · 已实际验证管理员密码 + TOTP 登录（HTTP 200，authenticated=true）；测试产生的会话已清理；
    自动生成的管理员密码、TOTP 密钥/URI 与 master.key 保存在测试目录 `data/` 与
    `CREDENTIALS.txt`（权限 600，不入库）；
  · 对外端口 34423 已统一（生产 Compose 默认、CI smoke、测试目录和部署文档）；容器内仍监听
    8000，本地开发默认仍为 8000；
  · 版本 0.4.1。

- **0.4.0**（dev）：**结束 0.3.x 开发线，合并 dev-dev 并进入 0.4.0**。

  · 合并 0.3.x 收尾：0.3.1 记录 0.3.0 发布、CI 与徽标验证；0.3.2 将**对外端口统一为 34423**
    （生产 Compose 默认宿主端口、CI 镜像冒烟端口、本地测试目录与部署文档同步；容器内仍监听 8000）；
  · 应用功能与 0.3.0 相同，仅端口默认值、文档、CI 配置与版本号调整；
  · 推送 dev 触发 GitHub Actions（后端/前端测试、GHCR 镜像构建推送、镜像 /healthz 冒烟）；
  · 版本号提升至 0.4.0，uv.lock 同步。

### 0.3.x

- **0.3.2**（dev-dev）：**对外端口统一为 34423**。

  · 生产 Compose 默认宿主机端口改为 `${APP_PORT:-34423}`，容器内仍监听 8000；部署文档、
    env 示例、README、设计文档与故障排查同步；
  · CI 镜像冒烟 job 的宿主机端口由 18000 统一为 34423；
  · 本地测试目录 `temp/container-test`（不进版本库）的 `HOST_PORT` 与文档统一为 34423；
  · 应用自身默认监听端口与本地开发端口保持 8000；版本 0.3.2。

- **0.3.1**（dev-dev）：**同步 0.3.0 发布并记录 CI 与徽标验证**。

  · `dev` 0.3.0 已推送；GitHub Actions 运行 `49991812266` 全部成功（5 个作业，0 annotations），
    升级后的 Actions 不再出现 Node 20 弃用提示，GHCR 自动公开步骤已移除；
  · `ghcr.io/zsrs2577/github-release-watch:0.3.0` 可匿名访问并已在本机拉取；README 的
    powered by dsh 徽标已随 `dev` 分支发布；
  · 本地测试目录 `temp/container-test`（不进版本库）镜像标签同步为 0.3.0；
  · 版本 0.3.1。

- **0.3.0**（dev）：**结束 0.2.x 开发线，合并 dev-dev 并进入 0.3.0**。

  · 合并 0.2.x 收尾：0.2.1 记录远端 CI 与 GHCR 镜像验证；0.2.2 清理 GHCR 自动公开步骤、
    将 GitHub Actions 升级到 Node 24 版本、在 README 末尾添加 powered by dsh 徽标；
  · 仓库与 GHCR 镜像均为 public，可直接匿名拉取；
  · 推送 dev 触发 GitHub Actions（后端/前端测试、GHCR 镜像构建推送、镜像 /healthz 冒烟）；
  · 版本号提升至 0.3.0，uv.lock 同步。

### 0.2.x

- **0.2.2**（dev-dev）：**公开化整理：添加 powered by dsh 徽标、清理 CI 与文档**。

  · README 末尾新增官方 powered by dsh 徽标（Shields.io 图片，链接 deepseek-harness 项目）；
  · 移除工作流中已无必要的“尝试将 GHCR 包设为 public”步骤，消除截图中的该条 warning；
    GitHub Actions 升级到 Node 24 运行时版本：checkout / setup-python / setup-node 升至 v7，
    docker/setup-buildx-action v4、docker/login-action v4、docker/metadata-action v6、
    docker/build-push-action v7；
  · 清理 README 与部署文档中关于自动设为 public 的说明；仓库已恢复 public，GHCR 镜像可匿名拉取；
  · 版本 0.2.2。

- **0.2.1**（dev-dev）：**记录远端 CI/CD 与 GHCR 镜像验证，收尾部署文档**。

  · GitHub Actions 运行 `49886249827`（dev `0.2.0`）与 `49973134041`（tag `v0.2.0`）均成功：后端 pytest、
    前端 type-check/build、镜像构建推送、拉取镜像做 /healthz 冒烟全部通过；
  · 本机匿名 `docker pull` `ghcr.io/zsrs2577/github-release-watch:0.2.0` 与 `:v0.2.0` 成功；以远端镜像
    按只读根文件系统、UID 10001 启动容器，/healthz 返回 0.2.0，管理员密码/TOTP登录、TOTP、
    设置默认检查 60 分钟、SPA 静态托管、真实 GitHub API+git 抓取（baseline 2、route=api+git、success）
    通过，容器日志未出现管理员密码或 TOTP 密钥；
  · GitHub 直连推送/API 失败时改用代理 `http://192.168.4.5:7897` 成功；GHCR 直连拉取成功，代理方式仍保留给
    受限网络；deploy 文档补充 GHCR 包可见性的自动设置说明；
  · 版本 0.2.1。

- **0.2.0**（dev）：**结束 0.1.x 开发线，合并 dev-dev 并进入 0.2.0**。

  · 合并 dev-dev 的 0.1.1（设计/API 与 Python 3.14 基线）、0.1.2（完整后端/前端/OAuth/设置页/CI/CD）与
    0.1.3（部署与 API 示例版本标签）；
  · 后端 pytest 153 passed；前端 type-check 与 build 通过；真实 HTTP 登录/静态托管、真实 GitHub API+git
    抓取、浏览器 E2E 冒烟通过；
  · 推送 dev 触发 GitHub Actions：后端/前端测试、GHCR 镜像构建推送、拉取镜像做 /healthz 冒烟；
  · 版本号提升至 0.2.0，uv.lock 同步。

### 0.1.x

- **0.1.3**（dev-dev）：**同步部署/API 文档中的版本示例为 0.2.0**。

  · 更新 deploy/README.md、deploy/env.example、deploy/docker-compose.yml 与 docs/API.md 的示例标签/版本号，
    与即将合并的 0.2.0 开发线保持一致；
  · 版本 0.1.3。

- **0.1.2**（dev-dev）：**完整实现服务：后端 API、抓取调度、LLM 审核、Naive UI 前端与 GitHub CI/CD**。

  · 后端：Python 3.14 + FastAPI + SQLAlchemy 2 + SQLite WAL/FTS5；管理员密码自动生成/环境变量覆盖
    + TOTP；会话 Cookie、CSRF、elevate、登录限速；AES-GCM 密钥库；设置表与全部运行参数
    （仓库默认检查 60 分钟，逐仓库覆盖、抖动、并发、租约、重试）；GitHub OAuth 弹窗授权
    （HMAC state 绑会话、token 加密存储、scope 可配）；GitHub REST releases/tags +
    Atom / git ls-remote / CHANGELOG 回退；DB jobs 调度器；OpenAI 兼容 chat completions 审核
    （提示词版本、JSON 校验重试、缓存、token 预算/费用、高风险标记）；复核与批量操作；
    changelog / 日报；FTS5 搜索；旧数据 import-legacy 与 export；完整 REST API、SPA 静态托管、
    /healthz 与运维 CLI；
  · 前端：Vue 3 + Naive UI 完整应用（登录、总览、仓库、版本原文/草稿/定稿对照审核、待审队列、
    日报、搜索、运行记录、设置页、审计日志、GitHub OAuth 弹窗与回跳）；CSRF/401/elevate 自动重试；
    Markdown 消毒并禁用远程图片；
  · 部署/CI：删除 OpenResty、证书与旧 app.Dockerfile；根多阶段 Dockerfile（Node 24 + Python 3.14）；
    Compose 仅拉取 GHCR 镜像；GitHub Actions 测试、构建推送 GHCR、推送后拉取镜像做 /healthz 冒烟；
    受限网络拉取代理 `http://192.168.4.5:7897` 的部署说明；env.example 更新；
  · 测试：后端 pytest 153 passed（认证/设置/OAuth/抓取/调度/LLM/复核/报告/搜索/静态/CLI/旧数据导入等）；
    前端 type-check 与 build 通过；真实 HTTP 登录/静态托管、真实 GitHub API+git 抓取与浏览器 E2E 冒烟通过；
  · 版本 0.1.2。

- **0.1.1**（dev-dev）：**按用户 8 项修订更新设计文档、API 契约与 Python 3.14 基线**。

  · 设计文档升级为 v0.2：Python 3.14、移除 OpenResty/HTTPS 职责、Naive UI、完整设置页、
    仓库默认检查 60 分钟、LLM 仅支持 chat completions、GitHub OAuth 弹窗授权与服务端加密凭据；
  · 新增 `docs/API.md`，作为认证、设置、GitHub OAuth、仓库、版本、复核、报告、搜索、运行记录、
    状态与审计日志的前后端实现契约；
  · 部署与 CI/CD 策略改为 GitHub Actions 构建并推送 GHCR，本地/服务器拉取远端镜像；
    受限网络拉取使用代理 `http://192.168.4.5:7897`；
  · 后端工程切换到 Python 3.14（`pyproject.toml` / `.python-version` / `uv.lock` 同步），
    移除未使用的异步数据库测试依赖；
  · 版本 0.1.1。

- **0.1.0**（dev-dev）：**项目初始化——版本管理对齐、工具链环境与目录骨架**。

  · 建立本文件，继承三位版本号 / 开发线 / `main`-`dev`-`dev-dev` 规则并按本仓库路径适配；
  · 本地创建 `dev` / `dev-dev` 分支，`dev-dev` 为唯一活跃开发分支（未推送远端）；
  · 新建 `backend/`：Python 3.12.16 + uv + FastAPI，按 `app/{api,core,db,services,schemas,prompts}` 分层，
    提供最小 `/healthz` 应用骨架与回归测试，`uv.lock` 锁定依赖；
  · 新建 `frontend/`：Vue 3.5 + Vite 8.4 + TypeScript 6.0（因 vue-tsc 兼容固定 `~6.0.3`）+
    Vue Router + Pinia 骨架，开发代理指向后端 8000，`npm run type-check` 与 `npm run build` 通过；
  · 新建 `deploy/`：Docker Compose（app + OpenResty）、`app.Dockerfile`、OpenResty 站点配置与 `env.example`；
  · 新增 `docs/DEVELOPMENT.md`，更新 `README.md`、`.gitignore`、`.editorconfig`；
  · 新增 `backend/tests/regression/test_version_sync.py`，守护四处版本一致与变更记录结构；
  · 本版本仅完成初始化与环境配置，不包含任何业务功能；
  · 版本 0.1.0。

### 项目起源

- **初始脚手架**（2026-12-16，`ecf7f1c` "Initial commit"）：仓库初始化，仅含 `README.md` 与 `LICENSE`；
  `docs/PROJECT_INIT.md`（设计定稿）在 `0.1.0` 初始化提交中首次纳入版本库。
