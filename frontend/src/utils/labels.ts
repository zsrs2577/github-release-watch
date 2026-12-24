import type {
  AuditFailureCategory,
  AuditJobStatus,
  AuditLogResult,
  AuditStatus,
  Confidence,
  PasswordSource,
  ProxyMode,
  RepoChannel,
  ReviewFilterStatus,
  RunStatus,
  RunTrigger,
  SourceStrategy,
  VersionFilterStatus,
} from '../api/types'

export type TagType = 'default' | 'primary' | 'info' | 'success' | 'warning' | 'error'

export const auditStatusLabels: Record<AuditStatus, string> = {
  draft: '待审',
  approved: '已通过',
  rejected: '已驳回',
  failed: '审核失败',
}

export const auditStatusTagTypes: Record<AuditStatus, TagType> = {
  draft: 'info',
  approved: 'success',
  rejected: 'warning',
  failed: 'error',
}

export function auditStatusLabel(status: AuditStatus | null | undefined): string {
  return status ? (auditStatusLabels[status] ?? status) : '未审核'
}

export function auditStatusTagType(status: AuditStatus | null | undefined): TagType {
  return status ? (auditStatusTagTypes[status] ?? 'default') : 'default'
}

export const confidenceLabels: Record<Confidence, string> = {
  high: '高置信度',
  medium: '中置信度',
  low: '低置信度',
}

export const confidenceTagTypes: Record<Confidence, TagType> = {
  high: 'success',
  medium: 'warning',
  low: 'error',
}

export const runStatusLabels: Record<RunStatus, string> = {
  success: '成功',
  partial: '部分成功',
  error: '失败',
  unchanged: '无变化',
}

export const runStatusTagTypes: Record<RunStatus, TagType> = {
  success: 'success',
  partial: 'warning',
  error: 'error',
  unchanged: 'default',
}

export const triggerLabels: Record<RunTrigger, string> = {
  schedule: '定时',
  manual: '手动',
  backfill: '回填',
}

export const auditJobStatusLabels: Record<AuditJobStatus, string> = {
  queued: '排队中',
  running: '运行中',
  done: '已完成',
  failed: '失败',
}

export const auditJobStatusTagTypes: Record<AuditJobStatus, TagType> = {
  queued: 'default',
  running: 'info',
  done: 'success',
  failed: 'error',
}

export const auditTriggerLabels: Record<string, string> = {
  auto: '自动审核',
  backfill: '回填补审',
  reaudit: '手动重审',
  auto_retry: '失败自动重试',
}

export const jobKindLabels: Record<string, string> = {
  fetch_repo: '抓取仓库',
  audit_release: '审核版本',
  release_packages: '安装包分类',
  repo_about: '简介翻译',
  repo_about_refresh: '简介刷新',
}

export const jobKindOptions = [
  { label: '全部任务类型', value: '' },
  { label: '抓取仓库（fetch_repo）', value: 'fetch_repo' },
  { label: '审核版本（audit_release）', value: 'audit_release' },
  { label: '安装包分类（release_packages）', value: 'release_packages' },
  { label: '简介翻译（repo_about）', value: 'repo_about' },
  { label: '简介刷新（repo_about_refresh）', value: 'repo_about_refresh' },
]

export function jobKindLabel(kind: string | null | undefined): string {
  if (!kind) return '—'
  return jobKindLabels[kind] ?? kind
}

export function jobTriggerLabel(kind: string | null | undefined, trigger: string | null): string {
  if (!trigger) return '—'
  if (kind === 'audit_release' || kind === 'release_packages') {
    return auditTriggerLabels[trigger] ?? triggerLabels[trigger as RunTrigger] ?? trigger
  }
  return auditTriggerLabels[trigger] ?? triggerLabels[trigger as RunTrigger] ?? trigger
}

export const channelOptions: { label: string; value: RepoChannel }[] = [
  { label: '仅稳定版（stable）', value: 'stable' },
  { label: '全部版本（any）', value: 'any' },
]

export const sourceStrategyOptions: { label: string; value: SourceStrategy }[] = [
  { label: '自动（auto）', value: 'auto' },
  { label: '仅 Releases（releases）', value: 'releases' },
  { label: '仅 Tags（tags）', value: 'tags' },
  { label: 'CHANGELOG（changelog）', value: 'changelog' },
]

export const proxyModeOptions: { label: string; value: ProxyMode }[] = [
  { label: '跟随全局（inherit）', value: 'inherit' },
  { label: '使用代理（proxy）', value: 'proxy' },
  { label: '直连（direct）', value: 'direct' },
]

export const channelLabels: Record<RepoChannel, string> = {
  stable: '仅稳定版',
  any: '全部版本',
}

export const sourceStrategyLabels: Record<SourceStrategy, string> = {
  auto: '自动',
  releases: 'Releases',
  tags: 'Tags',
  changelog: 'CHANGELOG',
}

export const proxyModeLabels: Record<ProxyMode, string> = {
  inherit: '跟随全局',
  proxy: '使用代理',
  direct: '直连',
}

export const bodySourceLabels: Record<string, string> = {
  api: 'GitHub API',
  atom: 'Atom 回退',
  changelog: 'CHANGELOG',
  tags: 'Tags（无正文）',
  commit: 'Tag/Commit 说明',
  none: '无正文',
}

export function bodySourceLabel(source: string | null | undefined): string {
  if (!source) return '—'
  return bodySourceLabels[source] ?? source
}

export const passwordSourceLabels: Record<PasswordSource, string> = {
  env_plain: '环境变量（明文）',
  env_hash: '环境变量（哈希）',
  stored: '数据库存储（自动生成或重置）',
}

export const versionFilterOptions: { label: string; value: VersionFilterStatus }[] = [
  { label: '全部版本', value: 'all' },
  { label: '未审核', value: 'no_audit' },
  { label: '待审', value: 'draft' },
  { label: '已通过', value: 'approved' },
  { label: '已驳回', value: 'rejected' },
  { label: '审核失败', value: 'failed' },
]

export const reviewFilterOptions: { label: string; value: ReviewFilterStatus }[] = [
  { label: '待审（草稿 + 失败）', value: 'pending' },
  { label: '草稿待审', value: 'draft' },
  { label: '审核失败（全部）', value: 'failed' },
  { label: '失败 · 正文缺失', value: 'failed_missing_body' },
  { label: '失败 · LLM 请求/配置异常', value: 'failed_upstream' },
  { label: '失败 · 其他原因', value: 'failed_other' },
  { label: '已通过', value: 'approved' },
  { label: '已驳回', value: 'rejected' },
  { label: '全部', value: 'all' },
]

export const auditFailureCategoryLabels: Record<AuditFailureCategory, string> = {
  missing_body: '正文缺失',
  upstream: 'LLM 请求/配置异常',
  other: '其他审核失败',
}

export const auditFailureCategoryTagTypes: Record<AuditFailureCategory, TagType> = {
  missing_body: 'warning',
  upstream: 'error',
  other: 'default',
}

export function auditFailureCategoryLabel(
  category: AuditFailureCategory | null | undefined,
): string {
  return category ? (auditFailureCategoryLabels[category] ?? category) : ''
}

export function auditFailureCategoryTagType(
  category: AuditFailureCategory | null | undefined,
): TagType {
  return category ? (auditFailureCategoryTagTypes[category] ?? 'default') : 'default'
}

export const auditLogResultLabels: Record<AuditLogResult, string> = {
  success: '成功',
  failure: '失败',
}

export const bulkErrorLabels: Record<string, string> = {
  HIGH_RISK_MANUAL: '高风险条目，必须单条人工通过',
  NOT_FOUND: '版本不存在',
  AUDIT_NOT_FOUND: '该版本没有审核记录',
  NO_RELEASE_BODY: '该版本没有原文正文，无法审核',
  LLM_NOT_CONFIGURED: 'LLM 尚未配置',
  LLM_BUDGET_EXHAUSTED: '最近 24 小时 LLM 预算已耗尽',
  ELEVATE_REQUIRED: '需要二次验证',
  VALIDATION_ERROR: '参数校验失败',
  FORBIDDEN: '没有权限',
  INTERNAL_ERROR: '服务内部错误',
}

export function bulkErrorLabel(code: string | null | undefined): string {
  if (!code) return '未知错误'
  return bulkErrorLabels[code] ?? code
}
