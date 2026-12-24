import type { PackageTarget, QuietHoursValue } from '../api/types'

export type FieldControl =
  | 'number'
  | 'switch'
  | 'select'
  | 'text'
  | 'textarea'
  | 'targets'
  | 'quiet_hours'
export type SettingsFormValue =
  | string
  | number
  | boolean
  | PackageTarget[]
  | QuietHoursValue
  | null

export interface SettingFieldDef {
  key: string
  label: string
  description?: string
  control: FieldControl
  /** 密钥字段：只写输入，不返回明文，支持清除（null 语义）。 */
  secret?: boolean
  min?: number
  max?: number
  step?: number
  /** 数字字段是否允许小数（默认仅允许整数）。 */
  decimal?: boolean
  unit?: string
  placeholder?: string
  required?: boolean
  options?: { label: string; value: string }[]
}

export interface SettingGroupDef {
  key: 'repo' | 'github' | 'llm' | 'packages' | 'review' | 'auth' | 'misc'
  title: string
  description: string
  fields: SettingFieldDef[]
}

export const settingGroups: SettingGroupDef[] = [
  {
    key: 'repo',
    title: '仓库与调度',
    description: '控制调度循环、抓取并发与默认检查策略；仓库可在仓库页单独覆盖检查间隔与基线条目数。',
    fields: [
      {
        key: 'repo_check_interval_minutes',
        label: '默认检查间隔',
        control: 'number',
        min: 5,
        max: 10080,
        unit: '分钟',
        description: '全局默认检查间隔，默认 60 分钟；仓库可单独覆盖（空值跟随全局）。',
      },
      {
        key: 'repo_move_long_press_ms',
        label: '排序按钮长按时长',
        control: 'number',
        min: 100,
        max: 2000,
        step: 50,
        unit: '毫秒',
        description:
          '仓库页 ↑ / ↓ 排序按钮按住多久弹出「一次移动多位」面板，默认 300 毫秒；调大更不易误触，调小更快弹出。',
      },
      {
        key: 'repo_check_jitter_percent',
        label: '检查抖动比例',
        control: 'number',
        min: 0,
        max: 30,
        unit: '%',
        description: '每次调度在检查间隔上叠加 ± 抖动，避免同一时刻集中请求。',
      },
      {
        key: 'baseline_entries',
        label: '首次抓取基线条目数',
        control: 'number',
        min: 0,
        max: 100,
        description: '新仓库首次抓取保留的最近版本数量；仓库可单独覆盖。',
      },
      {
        key: 'max_new_versions_per_run',
        label: '单轮最多新增版本',
        control: 'number',
        min: 1,
        max: 1000,
        description: '单轮最多新入库版本数，超出部分记为 deferred，下次抓取继续处理。',
      },
      {
        key: 'default_channel',
        label: '新仓库默认渠道',
        control: 'select',
        options: [
          { label: '仅稳定版（stable）', value: 'stable' },
          { label: '全部版本（any）', value: 'any' },
        ],
        description: 'stable 过滤预发布版本；any 保留全部版本。',
      },
      {
        key: 'default_source_strategy',
        label: '新仓库默认来源策略',
        control: 'select',
        options: [
          { label: '自动（auto）', value: 'auto' },
          { label: '仅 Releases（releases）', value: 'releases' },
          { label: '仅 Tags（tags）', value: 'tags' },
          { label: 'CHANGELOG（changelog）', value: 'changelog' },
        ],
        description: 'auto 综合 Releases / Tags / CHANGELOG；其余策略只取对应来源。',
      },
      {
        key: 'scheduler_enabled',
        label: '启用调度器',
        control: 'switch',
        description: '关闭后不再主动调度，手动检查仍可使用。',
      },
      {
        key: 'scheduler_poll_seconds',
        label: '调度轮询间隔',
        control: 'number',
        min: 2,
        max: 60,
        unit: '秒',
        description: '调度循环的轮询周期。',
      },
      {
        key: 'fetch_concurrency',
        label: '抓取并发数',
        control: 'number',
        min: 1,
        max: 8,
        description: '全局同时执行的抓取任务上限。',
      },
      {
        key: 'job_lease_seconds',
        label: '任务租约时长',
        control: 'number',
        min: 60,
        max: 3600,
        unit: '秒',
        description: '任务租约过期后，running 任务会在重启/回收时重试。',
      },
      {
        key: 'job_max_attempts',
        label: '任务最大尝试次数',
        control: 'number',
        min: 1,
        max: 10,
        description: '失败任务的最大重试次数。',
      },
      {
        key: 'version_refetch_max_attempts',
        label: '正文缺失自动重试次数',
        control: 'number',
        min: 0,
        max: 10,
        unit: '次',
        description: '抓取或回填后正文仍为空的版本，自动重新获取的最大轮数；耗尽后转入失败待审队列交由人工处理；设为 0 表示不自动重试。',
      },
    ],
  },
  {
    key: 'github',
    title: 'GitHub OAuth 与网络',
    description:
      'GitHub OAuth App 仅用于 GitHub API 授权，不是本站登录方式；Client Secret 加密保存且只写。敏感字段保存时需要 TOTP 二次验证。',
    fields: [
      {
        key: 'github_oauth_client_id',
        label: 'OAuth Client ID',
        control: 'text',
        placeholder: '在 GitHub OAuth App 中创建后填写',
        description: 'GitHub OAuth App 的 Client ID。',
      },
      {
        key: 'github_oauth_client_secret',
        label: 'OAuth Client Secret',
        control: 'text',
        secret: true,
        placeholder: '只写，不返回已保存值',
        description: 'GitHub OAuth App 的 Client Secret；加密保存，接口不返回明文。',
      },
      {
        key: 'github_oauth_scopes',
        label: '授权范围（scopes）',
        control: 'text',
        placeholder: 'read:user',
        description: '默认 read:user；需要读取私有仓库时改为 read:user repo（或等价最小权限）并重新连接。',
      },
      {
        key: 'github_request_timeout_seconds',
        label: 'GitHub 请求超时',
        control: 'number',
        min: 5,
        max: 120,
        unit: '秒',
        description: '单次 GitHub / Atom 等外部请求的超时时间。',
      },
      {
        key: 'github_request_retries',
        label: 'GitHub 请求重试次数',
        control: 'number',
        min: 0,
        max: 5,
        description: '网络/5xx 重试次数；429 遵循 Retry-After，不无限重试。',
      },
      {
        key: 'github_request_interval_seconds',
        label: 'GitHub 请求最小间隔',
        control: 'number',
        min: 0,
        max: 10,
        step: 0.1,
        decimal: true,
        unit: '秒',
        description: '两次 GitHub 出站请求之间的最小间隔，默认 1 秒；0 表示不限制。用于避免连续快速请求触发 GitHub 风控。',
      },
      {
        key: 'github_proxy',
        label: 'GitHub 抓取代理',
        control: 'text',
        placeholder: 'http://192.168.4.5:7897',
        description: 'GitHub / Atom / git 抓取使用的代理；留空表示不使用代理。',
      },
      {
        key: 'public_base_url',
        label: '对外访问地址',
        control: 'text',
        placeholder: 'https://monitor.example.com',
        description: '用于 OAuth 回调地址与 Secure Cookie 判断；留空时按当前请求推导。',
      },
      {
        key: 'trust_proxy_headers',
        label: '信任反向代理请求头',
        control: 'switch',
        description: '部署在反向代理之后时开启，用于读取 X-Forwarded-For / X-Forwarded-Proto。',
      },
    ],
  },
  {
    key: 'llm',
    title: 'LLM 审核（仅 chat completions）',
    description:
      '只支持 OpenAI 兼容的 POST {base_url}/chat/completions 协议；LLM API Key 加密保存且只写。LLM 相关敏感字段保存时需要 TOTP 二次验证。',
    fields: [
      {
        key: 'llm_base_url',
        label: 'LLM Base URL',
        control: 'text',
        placeholder: 'https://api.openai.com/v1',
        description: 'OpenAI 兼容接口地址，例如 https://api.openai.com/v1。',
      },
      {
        key: 'llm_api_key',
        label: 'LLM API Key',
        control: 'text',
        secret: true,
        placeholder: '只写，不返回已保存值',
        description: 'LLM API Key；加密保存，接口不返回明文。',
      },
      {
        key: 'llm_model',
        label: '模型名称',
        control: 'text',
        placeholder: 'deepseek-chat',
        description: '用于审核的模型名；与 Base URL、API Key 均非空时视为 LLM 已配置。',
      },
      {
        key: 'llm_temperature',
        label: 'Temperature',
        control: 'number',
        min: 0,
        max: 2,
        step: 0.1,
        decimal: true,
        description: '采样温度，范围 0–2。',
      },
      {
        key: 'llm_timeout_seconds',
        label: 'LLM 请求超时',
        control: 'number',
        min: 10,
        max: 600,
        unit: '秒',
        description: '单次 chat completions 请求超时时间。',
      },
      {
        key: 'llm_max_output_tokens',
        label: '最大输出 tokens',
        control: 'number',
        min: 256,
        max: 32768,
        description: '传给模型的最大输出 token 数。',
      },
      {
        key: 'llm_max_input_chars',
        label: '原文最大输入字符数',
        control: 'number',
        min: 1000,
        max: 200000,
        description: '原文超出该长度会被截断，并附带截断标记。',
      },
      {
        key: 'llm_retries',
        label: '调用失败重试次数',
        control: 'number',
        min: 0,
        max: 10,
        description: 'LLM 调用失败后的重试次数。',
      },
      {
        key: 'llm_concurrency',
        label: '同时审核并发数',
        control: 'number',
        min: 1,
        max: 8,
        description: '全局同时执行的自动审核任务上限，默认 3。',
      },
      {
        key: 'llm_auto_audit',
        label: '新版本自动审核',
        control: 'switch',
        description: '新版本入库后自动入队审核；LLM 未配置时跳过并在运行记录 meta 中注明。',
      },
      {
        key: 'llm_daily_token_budget',
        label: '每日 token 预算',
        control: 'number',
        min: 0,
        description: '最近 24 小时 token 总量上限；0 表示不限制。',
      },
      {
        key: 'llm_price_input_per_million',
        label: '输入 token 单价（美元/百万）',
        control: 'number',
        min: 0,
        step: 0.01,
        decimal: true,
        description: '可选，仅用于估算成本；0 表示不估算。',
      },
      {
        key: 'llm_price_output_per_million',
        label: '输出 token 单价（美元/百万）',
        control: 'number',
        min: 0,
        step: 0.01,
        decimal: true,
        description: '可选，仅用于估算成本；0 表示不估算。',
      },
      {
        key: 'llm_proxy',
        label: 'LLM 请求代理',
        control: 'text',
        placeholder: 'http://192.168.4.5:7897',
        description: 'LLM 请求使用的代理；留空表示不使用代理。',
      },
      {
        key: 'llm_quiet_hours_enabled',
        label: '启用禁止审核时段',
        control: 'switch',
        description:
          '一键开关。关闭后下列时间段仍会完整保留，换模型或重新配置 LLM 都不会影响已保存的时间段。',
      },
      {
        key: 'llm_quiet_hours',
        label: '禁止审核时段（按星期）',
        control: 'quiet_hours',
        description:
          '这是不允许审核的时间段，不是允许审核的时段；支持一周七天分别配置多个时段，不支持跨天，最晚到 24:00:00。',
      },
    ],
  },
  {
    key: 'packages',
    title: '安装包目标',
    description:
      '配置从 GitHub Release 资产里挑选哪些平台/架构的安装包。默认是 Windows x64 与 Ubuntu/Debian x86_64；可以继续添加其他目标，LLM 会在标签中完整写出目标名称。',
    fields: [
      {
        key: 'package_targets',
        label: '目标平台与架构',
        control: 'targets',
        description:
          '只挑选与目标 platform + arch 完全匹配的安装包/便携包；忽略源码、校验和、SBOM、调试符号等。修改后对新抓取的 release 生效；需要重新分类已有版本时，可重置其 packages。',
      },
    ],
  },
  {
    key: 'review',
    title: '待审与自动通过',
    description:
      '定义待审队列的自动通过门槛与失败审核自动重试策略；新审核完成时自动判断，保存本组规则时会对现有待审队列应用一次。',
    fields: [
      {
        key: 'review_auto_approve_enabled',
        label: '启用自动通过',
        control: 'switch',
        description: '关闭时所有版本都需要人工通过；开启后仅满足下方条件的版本自动通过。',
      },
      {
        key: 'review_auto_approve_min_confidence',
        label: '最低自动通过置信度',
        control: 'select',
        options: [
          { label: '仅高置信度（high）', value: 'high' },
          { label: '高与中置信度（high + medium）', value: 'medium' },
          { label: '全部置信度（low + medium + high）', value: 'low' },
        ],
        description: '审核结果对原文的忠实度达到该门槛才自动通过；项目风险标记不参与判断，低于门槛的版本保留在待审队列。',
      },
      {
        key: 'review_auto_retry_enabled',
        label: '失败审核自动重试',
        control: 'switch',
        description: '审核因 LLM 输出校验或上游网络错误最终失败后，自动重新入队，无需手动点击重新审核。',
      },
      {
        key: 'review_auto_retry_max_rounds',
        label: '自动重试轮次上限',
        control: 'number',
        min: 0,
        max: 100,
        unit: '轮',
        description: '失败审核自动重新入队的次数；0 表示持续自动重试，直到成功或遇到未配置、预算耗尽等需要人工处理的问题。',
      },
    ],
  },
  {
    key: 'auth',
    title: '认证与会话',
    description: '会话有效期、二次验证窗口与登录限速；cookie_secure 为敏感字段，保存时需要 TOTP 二次验证。',
    fields: [
      {
        key: 'session_days',
        label: '会话滑动有效期',
        control: 'number',
        min: 1,
        max: 3650,
        unit: '天',
        description: '活跃会话会续期至该时长。',
      },
      {
        key: 'session_max_days',
        label: '会话绝对有效期上限',
        control: 'number',
        min: 1,
        max: 3650,
        unit: '天',
        description: '超过该上限后必须重新登录。',
      },
      {
        key: 'elevate_minutes',
        label: '二次验证窗口',
        control: 'number',
        min: 1,
        max: 120,
        unit: '分钟',
        description: '通过 TOTP 提升后，敏感操作免重复验证的时长。',
      },
      {
        key: 'login_max_attempts',
        label: '登录失败上限',
        control: 'number',
        min: 1,
        max: 100,
        description: '窗口内允许的登录失败次数，超出后返回 429。',
      },
      {
        key: 'login_window_seconds',
        label: '登录限速窗口',
        control: 'number',
        min: 30,
        max: 3600,
        unit: '秒',
        description: '登录失败计数窗口；内存限速，重启清零。',
      },
      {
        key: 'cookie_secure',
        label: 'Session Cookie Secure 策略',
        control: 'select',
        options: [
          { label: '自动（auto，按协议/对外地址判断）', value: 'auto' },
          { label: '始终 Secure（always）', value: 'always' },
          { label: '从不 Secure（never，仅本地调试）', value: 'never' },
        ],
        description: 'auto 按对外地址/请求协议；always 始终带 Secure；never 仅用于本地调试。',
      },
    ],
  },
  {
    key: 'misc',
    title: '其他',
    description: '站点时区与系统只读信息。',
    fields: [
      {
        key: 'timezone',
        label: '站点时区',
        control: 'text',
        placeholder: 'Asia/Shanghai',
        required: true,
        description: 'IANA 时区名，例如 Asia/Shanghai；用于日报日期归组与时间展示。',
      },
    ],
  },
]

export const knownFieldKeys: Set<string> = new Set(
  settingGroups.flatMap((group) => group.fields.map((field) => field.key)),
)

const knownSecretKeys: Set<string> = new Set(
  settingGroups.flatMap((group) => group.fields.filter((field) => field.secret).map((field) => field.key)),
)

/** 按字段定义校验单个表单值；通过返回 null，否则返回错误提示。 */
export function validateFieldValue(def: SettingFieldDef, value: SettingsFormValue): string | null {
  if (def.control === 'switch') {
    if (typeof value !== 'boolean') return `「${def.label}」必须是开关值`
    return null
  }
  if (def.control === 'number') {
    if (value === null || value === undefined || value === '') return `请填写「${def.label}」`
    if (typeof value !== 'number' || Number.isNaN(value)) return `「${def.label}」必须是数字`
    if (!def.decimal && !Number.isInteger(value)) return `「${def.label}」必须是整数`
    if (def.min !== undefined && value < def.min) return `「${def.label}」不能小于 ${def.min}`
    if (def.max !== undefined && value > def.max) return `「${def.label}」不能大于 ${def.max}`
    return null
  }
  if (def.control === 'select') {
    if (typeof value !== 'string' || !value) return `请选择「${def.label}」`
    if (def.options && !def.options.some((option) => option.value === value)) {
      return `「${def.label}」取值无效`
    }
    return null
  }
  if (def.control === 'quiet_hours') {
    if (!value || typeof value !== 'object' || Array.isArray(value) || !('days' in value)) {
      return `「${def.label}」必须是按星期配置的对象`
    }
    const dayKeys = ['0', '1', '2', '3', '4', '5', '6']
    const toSeconds = (text: unknown): number | null => {
      const match = /^(\d{1,2}):(\d{2})(?::(\d{2}))?$/.exec(String(text ?? '').trim())
      if (!match) return null
      const hour = Number(match[1])
      const minute = Number(match[2])
      const second = Number(match[3] ?? 0)
      if (hour === 24 && minute === 0 && second === 0) return 24 * 3600
      if (hour > 23 || minute > 59 || second > 59) return null
      return hour * 3600 + minute * 60 + second
    }
    const labels = ['周一', '周二', '周三', '周四', '周五', '周六', '周日']
    for (const [index, key] of dayKeys.entries()) {
      const day = (value as QuietHoursValue).days?.[key]
      if (!day) return `「${def.label}」缺少${labels[index]}配置`
      if (!Array.isArray(day.windows)) return `${labels[index]}的时段必须是列表`
      if (day.windows.length > 12) return `${labels[index]}最多配置 12 个时段`
      const spans: { start: number; end: number }[] = []
      for (const [windowIndex, window] of day.windows.entries()) {
        const start = toSeconds(window?.start)
        const end = toSeconds(window?.end)
        if (start === null) return `${labels[index]}第 ${windowIndex + 1} 个时段开始时间格式无效`
        if (end === null) return `${labels[index]}第 ${windowIndex + 1} 个时段结束时间格式无效`
        if (start >= end) {
          return `${labels[index]}第 ${windowIndex + 1} 个时段必须开始早于结束（不支持跨天）`
        }
        spans.push({ start, end })
      }
      spans.sort((left, right) => left.start - right.start)
      for (let i = 1; i < spans.length; i += 1) {
        if (spans[i - 1].end > spans[i].start) return `${labels[index]}的时段存在重叠`
      }
    }
    return null
  }
  if (def.control === 'targets') {
    if (!Array.isArray(value)) return `「${def.label}」必须是目标列表`
    if (value.length === 0) return `「${def.label}」至少需要配置一个目标`
    if (value.length > 12) return `「${def.label}」最多配置 12 个目标`
    const platforms = new Set(['windows', 'linux', 'macos', 'other'])
    const arches = new Set(['x64', 'x86', 'arm64', 'universal', 'unknown'])
    for (const [index, target] of value.entries()) {
      if (!target.label?.trim()) return `第 ${index + 1} 个目标缺少显示名`
      if (target.label.trim().length > 80) return `第 ${index + 1} 个目标显示名过长`
      if (!platforms.has(target.platform)) return `第 ${index + 1} 个目标平台无效`
      if (!arches.has(target.arch)) return `第 ${index + 1} 个目标架构无效`
    }
    return null
  }
  // text / textarea
  if (typeof value !== 'string') return `「${def.label}」必须是文本`
  if (def.required && value.trim() === '') return `请填写「${def.label}」`
  return null
}

/** 为后端新增的未知 values / secrets 字段生成兜底表单项（保证页面展示全部字段）。 */
export function buildExtraFields(
  values: Record<string, unknown>,
  secrets: Record<string, unknown>,
): { valueFields: SettingFieldDef[]; secretFields: SettingFieldDef[] } {
  const valueFields: SettingFieldDef[] = []
  const secretFields: SettingFieldDef[] = []
  for (const key of Object.keys(values)) {
    if (knownFieldKeys.has(key)) continue
    const raw = values[key]
    const control: FieldControl =
      typeof raw === 'boolean' ? 'switch' : typeof raw === 'number' ? 'number' : 'text'
    valueFields.push({
      key,
      label: `${key}（扩展设置）`,
      control,
      description: '后端返回的扩展设置项，前端未内置说明；请按服务端校验规则填写。',
    })
  }
  for (const key of Object.keys(secrets)) {
    if (knownSecretKeys.has(key)) continue
    secretFields.push({
      key,
      label: `${key}（扩展密钥）`,
      control: 'text',
      secret: true,
      description: '后端返回的扩展密钥项（只写）。',
    })
  }
  return { valueFields, secretFields }
}
