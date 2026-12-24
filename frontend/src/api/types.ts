// 与 docs/API.md 对齐的接口 DTO 类型（请求/响应字段统一使用 snake_case）。

export type PasswordSource = 'env_plain' | 'env_hash' | 'stored'
export type Confidence = 'high' | 'medium' | 'low'
export type AuditStatus = 'draft' | 'approved' | 'rejected' | 'failed'
export type VersionFilterStatus = 'all' | 'no_audit' | 'draft' | 'approved' | 'rejected' | 'failed'
export type AuditFailureCategory = 'missing_body' | 'upstream' | 'other'
export type ReviewFilterStatus =
  | 'pending'
  | 'draft'
  | 'failed'
  | 'failed_missing_body'
  | 'failed_upstream'
  | 'failed_other'
  | 'approved'
  | 'rejected'
  | 'all'
export type RunStatus = 'success' | 'partial' | 'error' | 'unchanged'
export type RunTrigger = 'schedule' | 'manual' | 'backfill'

export type AuditJobStatus = 'queued' | 'running' | 'done' | 'failed'

export interface AuditJob {
  id: number
  release_id: number | null
  version: string | null
  repo_id: number | null
  repo_name: string | null
  trigger: string | null
  status: AuditJobStatus
  attempts: number
  last_error: string | null
  available_at: string | null
  leased_until: string | null
  created_at: string
  updated_at: string
}

export interface AuditJobDetail extends AuditJob {
  kind: string
  priority: number
  payload: Record<string, unknown>
}

export type JobKind =
  | 'fetch_repo'
  | 'audit_release'
  | 'release_packages'
  | 'repo_about'
  | 'repo_about_refresh'

export interface JobItem {
  id: number
  kind: JobKind | string
  repo_id: number | null
  repo_name: string | null
  release_id: number | null
  version: string | null
  trigger: string | null
  status: AuditJobStatus
  attempts: number
  priority: number
  last_error: string | null
  available_at: string | null
  leased_until: string | null
  created_at: string
  updated_at: string
}

export interface JobDetail extends JobItem {
  payload: Record<string, unknown>
}
export type RepoChannel = 'stable' | 'any'
export type SourceStrategy = 'auto' | 'releases' | 'tags' | 'changelog'
export type ProxyMode = 'inherit' | 'proxy' | 'direct'
export type BulkAction = 'approve' | 'reject' | 'reaudit' | 'refetch'
export type CookieSecure = 'auto' | 'always' | 'never'
export type AuditLogResult = 'success' | 'failure'

export interface RiskFlags {
  breaking: boolean
  security: boolean
  major: boolean
}

export interface Paginated<T> {
  items: T[]
  total: number
  page: number
  page_size: number
}

export type PageQuery = {
  page?: number
  page_size?: number
}

// ---------------------------------------------------------------------------
// 认证与管理员密码
// ---------------------------------------------------------------------------

export interface SessionInfo {
  authenticated: true
  csrf_token: string
  elevated_until: string | null
  totp_configured: boolean
  password_source: PasswordSource
}

export interface UnauthenticatedSession {
  authenticated: false
}

export type SessionResponse = SessionInfo | UnauthenticatedSession

export interface LoginPayload {
  password: string
  totp: string
}

export interface ElevateResponse {
  elevated_until: string
}

export interface RotatePasswordResponse {
  password: string
}

// ---------------------------------------------------------------------------
// 设置
// ---------------------------------------------------------------------------

export interface SettingsValues {
  repo_check_interval_minutes: number
  /** 仓库页 ↑/↓ 排序按钮的长按阈值（毫秒）。 */
  repo_move_long_press_ms: number
  repo_check_jitter_percent: number
  baseline_entries: number
  max_new_versions_per_run: number
  default_channel: RepoChannel
  default_source_strategy: SourceStrategy
  scheduler_enabled: boolean
  scheduler_poll_seconds: number
  fetch_concurrency: number
  llm_concurrency: number
  job_lease_seconds: number
  job_max_attempts: number
  github_oauth_client_id: string
  github_oauth_scopes: string
  github_request_timeout_seconds: number
  github_request_retries: number
  github_proxy: string
  llm_base_url: string
  llm_model: string
  llm_temperature: number
  llm_timeout_seconds: number
  llm_max_output_tokens: number
  llm_max_input_chars: number
  llm_retries: number
  llm_auto_audit: boolean
  llm_daily_token_budget: number
  llm_price_input_per_million: number
  llm_price_output_per_million: number
  llm_proxy: string
  package_targets: PackageTarget[]
  session_days: number
  session_max_days: number
  elevate_minutes: number
  login_max_attempts: number
  login_window_seconds: number
  public_base_url: string
  trust_proxy_headers: boolean
  cookie_secure: CookieSecure
  timezone: string
  llm_quiet_hours_enabled: boolean
  llm_quiet_hours: QuietHoursValue
}

export interface PackageTarget {
  label: string
  platform: PackagePlatform
  arch: PackageArch
}

export type SettingKey = keyof SettingsValues
export type SettingValue = string | number | boolean

export interface GitHubOAuthStatus {
  configured: boolean
  connected: boolean
  login: string | null
  avatar_url: string | null
  scopes: string | null
  connected_at: string | null
  expires_at: string | null
  refresh_supported: boolean
  callback_url: string
}

export interface SettingsMeta {
  version: string
  password_source: PasswordSource
  password_env_override: boolean
  password_rotate_allowed: boolean
  password_file_exists: boolean
  totp_configured: boolean
  llm_configured: boolean
  github_oauth: GitHubOAuthStatus
  data_dir: string
  listening: { host: string; port: number }
  timezone: TimezoneMeta
  quiet_hours: QuietHoursStatus
}

export interface QuietHoursWindow {
  start: string
  end: string
}

export interface QuietHoursDay {
  enabled: boolean
  windows: QuietHoursWindow[]
}

export interface QuietHoursValue {
  days: Record<string, QuietHoursDay>
}

export interface QuietHoursStatus {
  enabled: boolean
  blocked: boolean
  blocked_until: string | null
  timezone: string
  local_time: string
  weekday: string
}

export interface TimezoneMeta {
  name: string
  container: string
  same_as_container: boolean
  utc_offset: string
  local_time: string | null
}

export interface SettingsResponse {
  values: SettingsValues
  /** 密钥键 -> 是否已配置（密钥值永不返回）。 */
  secrets: Record<string, boolean>
  defaults: Partial<SettingsValues>
  sensitive_keys: string[]
  meta: SettingsMeta
}

/** PUT /api/settings 请求体：任意子集；密钥键用 null 表示清除。 */
export type SettingsUpdatePayload = Record<
  string,
  string | number | boolean | PackageTarget[] | QuietHoursValue | null
>

export interface LlmTestRequest {
  base_url?: string
  api_key?: string
  model?: string
  temperature?: number
  timeout_seconds?: number
  max_output_tokens?: number
  proxy?: string
}

export interface LlmTestUsage {
  prompt_tokens?: number
  completion_tokens?: number
  total_tokens?: number
}

export interface LlmTestResponse {
  ok: boolean
  model?: string
  latency_ms?: number
  reply?: string
  usage?: LlmTestUsage | null
}

// ---------------------------------------------------------------------------
// GitHub OAuth
// ---------------------------------------------------------------------------

export interface GitHubOAuthStartResponse {
  authorize_url: string
  state_expires_at: string
}

// ---------------------------------------------------------------------------
// 仓库与版本
// ---------------------------------------------------------------------------

export interface LatestRelease {
  version: string
  published_at: string | null
  is_prerelease: boolean
  source_url: string | null
}

export interface RepoSummary {
  id: number
  group_id: number | null
  sort_order: number
  free_sort_order: number
  name: string
  url: string
  owner: string
  repo: string
  channel: RepoChannel
  source_strategy: SourceStrategy
  interval_minutes: number | null
  effective_interval_minutes: number
  baseline_entries: number | null
  effective_baseline_entries: number
  proxy_mode: ProxyMode
  enabled: boolean
  icon_url: string | null
  icon_source_type: IconSourceType | null
  icon_source_url: string | null
  homepage_url: string | null
  last_version: string | null
  last_checked_at: string | null
  last_success_at: string | null
  next_check_at: string | null
  last_error: string | null
  latest_release: LatestRelease | null
  pending_reviews: number
  created_at: string
  updated_at: string
}

export interface RepoStats {
  releases: number
  approved: number
  draft: number
  rejected: number
  failed: number
  no_audit: number
}

export interface RepoDetail extends RepoSummary {
  about: RepoAbout | null
  latest_packages: LatestPackages | null
  stats: RepoStats
  recent_runs: Run[]
}

export interface RepoAbout {
  description: string
  description_original: string
  translated: boolean
  translated_at: string | null
  model: string | null
  homepage: string
  topics: string[]
  language: string
  stars: number
  forks: number
  license: string
  archived: boolean
  default_branch: string
  pushed_at: string
}

export interface GithubCheckItem {
  key: string
  label: string
  url: string
  ok: boolean
  status_code: number | null
  latency_ms: number
  error: string | null
  detail?: string | null
}

export interface GithubTestResult {
  ok: boolean
  proxy: string | null
  proxy_from_form: boolean
  timeout_seconds: number
  checked_at: string | null
  checks: GithubCheckItem[]
}

export interface GithubTestRequest {
  proxy?: string | null
  timeout_seconds?: number | null
}

export type PackagePlatform = 'windows' | 'linux' | 'macos' | 'other'
export type PackageArch = 'x64' | 'x86' | 'arm64' | 'universal' | 'unknown'
export type PackageKind = 'installer' | 'portable' | 'archive' | 'package' | 'other'

export interface ReleasePackage {
  asset_id: number
  name: string
  url: string
  size: number
  label: string
  platform: PackagePlatform
  arch: PackageArch
  kind: PackageKind
  /** 仓库级「最新安装包」聚合时，该安装包实际来自的版本。 */
  release_id?: number
  version?: string
  published_at?: string | null
}

export interface LatestPackages {
  release_id: number
  version: string
  published_at: string | null
  source_url: string | null
  packages: ReleasePackage[]
}

export interface RepoCreatePayload {
  url: string
  name?: string
  channel?: RepoChannel
  source_strategy?: SourceStrategy
  interval_minutes?: number | null
  baseline_entries?: number | null
  proxy_mode?: ProxyMode
  enabled?: boolean
  group_id?: number | null
  icon_data?: string | null
  icon_source_type?: IconSourceType | null
  icon_source_url?: string | null
  homepage_url?: string | null
}

export type RepoUpdatePayload = Omit<RepoCreatePayload, 'url'> & { clear_icon?: boolean }

export interface RepoGroup {
  id: number
  name: string
  sort_order: number
  is_system: boolean
  repo_count: number
  created_at: string | null
  updated_at: string | null
}

export type IconSourceType = 'upload' | 'url' | 'website' | 'library'

export interface IconResolvePayload {
  method: 'url' | 'website' | 'library'
  url: string
}

export interface IconResolveResponse {
  icon_data: string
  mime: string
  width: number
  height: number
  source_type: IconSourceType
  source_url: string
}

export interface IconLibraryItem {
  id: string
  prefix: string
  name: string
  preview_url: string
  source_url: string
}

export interface EnqueueResponse {
  job_id: number
  enqueued: boolean
  status?: string
}

export interface AuditSummary {
  id: number
  status: AuditStatus
  confidence: Confidence | null
  high_risk: boolean
  risk_flags: RiskFlags | null
  reviewed_at?: string | null
  model: string | null
  updated_at?: string | null
}

export interface VersionListItem {
  id: number
  version: string
  published_at: string | null
  is_prerelease: boolean
  is_baseline: boolean
  body_source: string
  has_body: boolean
  refetch_attempts: number
  source_url: string | null
  fetched_at: string
  summary: string | null
  audit: AuditSummary | null
}

export interface AuditDraftItem {
  category?: string
  text_zh?: string
  evidence?: string
}

export interface AuditDraftJson {
  summary?: string
  no_user_visible_changes?: boolean
  confidence?: Confidence
  risk?: Partial<RiskFlags>
  items?: AuditDraftItem[]
  notes?: string
}

export interface AuditDetail {
  id: number
  status: AuditStatus
  prompt_version: string | null
  model: string | null
  draft_json: AuditDraftJson | null
  draft_md: string | null
  final_md: string | null
  confidence: Confidence | null
  high_risk: boolean
  risk_flags: RiskFlags | null
  tokens_in: number | null
  tokens_out: number | null
  cost_usd: number | null
  error: string | null
  failure_category?: AuditFailureCategory | null
  review_note: string | null
  reviewed_at: string | null
  created_at: string | null
  updated_at: string | null
}

export interface ReleaseRepoRef {
  id: number
  name: string
  owner: string
  repo: string
  url: string
}

export interface ReleaseDetail {
  id: number
  repo: ReleaseRepoRef
  version: string
  published_at: string | null
  is_prerelease: boolean
  is_baseline: boolean
  source_url: string | null
  raw_body: string | null
  body_source: string
  has_body: boolean
  refetch_attempts: number
  refetch_attempted_at: string | null
  raw_hash: string | null
  fetched_at: string
  packages: ReleasePackage[]
  audit: AuditDetail | null
}

export interface VersionPatchPayload {
  final_md?: string
  draft_md?: string
}

export interface ApprovePayload {
  final_md?: string
}

export interface RejectPayload {
  note?: string
}

export interface ReauditResponse {
  job_id: number
  enqueued: boolean
}

export interface RefetchResponse {
  job_id: number
  enqueued: boolean
  status?: string
  repo_id?: number
  release_id?: number
}

export type VersionListQuery = PageQuery & {
  status?: VersionFilterStatus
  q?: string
}

// ---------------------------------------------------------------------------
// 复核队列
// ---------------------------------------------------------------------------

export interface ReviewAudit {
  id: number
  status: AuditStatus
  confidence: Confidence | null
  high_risk: boolean
  risk_flags: RiskFlags | null
  model: string | null
  updated_at: string | null
  failure_category?: AuditFailureCategory | null
}

export interface ReviewAuditJob {
  id: number
  status: AuditJobStatus
  attempts: number
  last_error: string | null
  updated_at: string | null
  leased_until: string | null
}

export interface ReviewItem {
  release_id: number
  version: string
  repo_id: number
  repo_name: string
  published_at: string | null
  source_url: string | null
  audit: ReviewAudit | null
  draft_md: string | null
  final_md: string | null
  review_note: string | null
  error: string | null
  audit_job: ReviewAuditJob | null
}

export type ReviewListQuery = PageQuery & {
  status?: ReviewFilterStatus
  repo_id?: number
  q?: string
}

export interface BulkRequest {
  version_ids: number[]
  action: BulkAction
  note?: string
}

export interface BulkResultItem {
  version_id: number
  ok: boolean
  status: string | null
  error: string | null
  job_id?: number
  enqueued?: boolean
  repo_id?: number
  reset_attempts?: number
}

export interface BulkResponse {
  results: BulkResultItem[]
}

// ---------------------------------------------------------------------------
// 报告与 changelog
// ---------------------------------------------------------------------------

export interface ReportListItem {
  date: string
  count: number
  repo_count: number
}

export interface ReportEntry {
  version_id: number
  repo_id: number
  repo_name: string
  version: string
  published_at: string | null
  final_md: string | null
  source_url: string | null
}

export interface ReportDetail {
  date: string
  markdown: string
  entries: ReportEntry[]
}

// ---------------------------------------------------------------------------
// 搜索
// ---------------------------------------------------------------------------

export type SearchQuery = PageQuery & {
  q: string
  repo_id?: number
  date_from?: string
  date_to?: string
}

export interface SearchItem {
  release_id: number
  version: string
  repo_id: number
  repo_name: string
  published_at: string | null
  audit_status: AuditStatus | null
  snippet: string
  source_url: string | null
}

// ---------------------------------------------------------------------------
// 运行记录
// ---------------------------------------------------------------------------

export interface Run {
  id: number
  repo_id: number
  repo_name: string
  trigger: RunTrigger
  status: RunStatus
  started_at: string
  finished_at: string | null
  route: string | null
  fetched_count: number
  new_count: number
  deferred_count: number
  error: string | null
  meta: Record<string, unknown> | null
}

export type RunListQuery = PageQuery & {
  repo_id?: number
  status?: RunStatus
  trigger?: RunTrigger
}

export interface RunSummary {
  total: number
  success: number
  partial: number
  error: number
  unchanged: number
  last_24h: number
}

export interface AuditJobSummary {
  total: number
  queued: number
  running: number
  done: number
  failed: number
  failed_last_24h: number
}

export interface JobsSummary extends AuditJobSummary {
  by_kind: Record<string, number>
}

export interface RunsSummary {
  runs: RunSummary
  audit_jobs: AuditJobSummary
  jobs: JobsSummary
}

export type AuditJobListQuery = PageQuery & {
  release_id?: number
  repo_id?: number
  status?: AuditJobStatus
}

export type JobListQuery = PageQuery & {
  kind?: string
  repo_id?: number
  status?: AuditJobStatus
}

// ---------------------------------------------------------------------------
// 全局状态
// ---------------------------------------------------------------------------

export interface SchedulerQueue {
  queued: number
  running: number
  queued_fetch: number
  queued_llm: number
  failed_last_24h: number
}

export interface SchedulerStatus {
  enabled: boolean
  running: boolean
  last_tick_at: string | null
  poll_seconds: number
  active_fetch: number
  active_llm: number
  queue: SchedulerQueue
  last_error: string | null
}

export interface StatusCounts {
  repos: number
  enabled_repos: number
  releases: number
  pending_reviews: number
  draft_audits: number
  failed_audits: number
  approved: number
  next_check_at: string | null
}

export interface StatusResponse {
  version: string
  server_time: string
  scheduler: SchedulerStatus
  counts: StatusCounts
  github: { configured: boolean; connected: boolean; login: string | null }
  llm: { configured: boolean; model: string | null }
  recent_runs: Run[]
}

// ---------------------------------------------------------------------------
// 审计日志与健康检查
// ---------------------------------------------------------------------------

export interface AuditLogItem {
  id: number
  ts: string
  session_id: string | null
  ip: string | null
  action: string
  target: string | null
  detail: unknown
  result: AuditLogResult
}

export type AuditLogQuery = PageQuery & {
  action?: string
  result?: AuditLogResult
}

export interface HealthResponse {
  status: string
  version: string
}
