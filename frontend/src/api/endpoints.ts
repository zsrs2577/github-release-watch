import { apiRequest, downloadFile, fetchHealthz } from './client'
import type {
  ApprovePayload,
  AuditJob,
  AuditJobDetail,
  AuditJobListQuery,
  AuditLogItem,
  AuditLogQuery,
  BulkRequest,
  BulkResponse,
  ElevateResponse,
  EnqueueResponse,
  GitHubOAuthStartResponse,
  GitHubOAuthStatus,
  GithubTestRequest,
  GithubTestResult,
  HealthResponse,
  IconLibraryItem,
  IconResolvePayload,
  IconResolveResponse,
  JobDetail,
  JobItem,
  JobListQuery,
  LlmTestRequest,
  LlmTestResponse,
  Paginated,
  ReauditResponse,
  RefetchResponse,
  ReleaseDetail,
  RepoCreatePayload,
  RepoDetail,
  RepoGroup,
  RepoSummary,
  RepoUpdatePayload,
  ReportDetail,
  ReportListItem,
  ReviewItem,
  ReviewListQuery,
  RotatePasswordResponse,
  Run,
  RunListQuery,
  RunsSummary,
  SearchItem,
  SearchQuery,
  SessionInfo,
  SessionResponse,
  SettingsResponse,
  SettingsUpdatePayload,
  StatusResponse,
  VersionListItem,
  VersionListQuery,
  VersionPatchPayload,
  RejectPayload,
} from './types'

export const authApi = {
  me: () =>
    apiRequest<SessionResponse>('/api/auth/me', { skipAuthRedirect: true, skipElevate: true }),

  login: (password: string, totp: string) =>
    apiRequest<SessionInfo>('/api/auth/login', {
      method: 'POST',
      body: { password: password, totp },
      csrf: false,
      skipAuthRedirect: true,
      skipElevate: true,
    }),

  logout: () => apiRequest<void>('/api/auth/logout', { method: 'POST' }),

  logoutAll: () => apiRequest<void>('/api/auth/logout-all', { method: 'POST' }),

  elevate: (totp: string) =>
    apiRequest<ElevateResponse>('/api/auth/elevate', {
      method: 'POST',
      body: { totp },
      skipElevate: true,
      skipAuthRedirect: true,
    }),

  rotatePassword: () =>
    apiRequest<RotatePasswordResponse>('/api/auth/password/rotate', { method: 'POST' }),
}

export const settingsApi = {
  get: () => apiRequest<SettingsResponse>('/api/settings'),

  update: (payload: SettingsUpdatePayload) =>
    apiRequest<SettingsResponse>('/api/settings', { method: 'PUT', body: payload }),

  testLlm: (payload: LlmTestRequest) =>
    apiRequest<LlmTestResponse>('/api/settings/llm/test', { method: 'POST', body: payload }),

  testGithub: (payload: GithubTestRequest) =>
    apiRequest<GithubTestResult>('/api/settings/github/test', { method: 'POST', body: payload }),
}

export const githubOAuthApi = {
  status: () => apiRequest<GitHubOAuthStatus>('/api/github/oauth/status'),

  start: () =>
    apiRequest<GitHubOAuthStartResponse>('/api/github/oauth/start', { method: 'POST' }),

  disconnect: () => apiRequest<void>('/api/github/oauth/disconnect', { method: 'POST' }),
}

export const reposApi = {
  list: () => apiRequest<{ items: RepoSummary[] }>('/api/repos'),

  get: (id: number) => apiRequest<RepoDetail>(`/api/repos/${id}`),

  create: (payload: RepoCreatePayload) =>
    apiRequest<RepoSummary>('/api/repos', { method: 'POST', body: payload }),

  update: (id: number, payload: RepoUpdatePayload) =>
    apiRequest<RepoSummary>(`/api/repos/${id}`, { method: 'PATCH', body: payload }),

  remove: (id: number) => apiRequest<void>(`/api/repos/${id}`, { method: 'DELETE' }),

  check: (id: number) =>
    apiRequest<EnqueueResponse>(`/api/repos/${id}/check`, { method: 'POST' }),

  move: (id: number, direction: 'up' | 'down', steps = 1) =>
    apiRequest<{ moved: boolean; repo_id: number; position: number }>(`/api/repos/${id}/move`, {
      method: 'POST',
      body: { direction, steps },
    }),

  freeMove: (id: number, direction: 'up' | 'down', steps = 1) =>
    apiRequest<{ moved: boolean; repo_id: number; position: number }>(
      `/api/repos/${id}/free-move`,
      { method: 'POST', body: { direction, steps } },
    ),

  backfill: (id: number) =>
    apiRequest<EnqueueResponse>(`/api/repos/${id}/backfill`, { method: 'POST' }),

  versions: (id: number, query: VersionListQuery) =>
    apiRequest<Paginated<VersionListItem>>(`/api/repos/${id}/versions`, {
      query: { ...query },
    }),

  downloadChangelog: (id: number, fallbackFilename: string) =>
    downloadFile(`/api/repos/${id}/changelog`, fallbackFilename),
}

export const repoGroupsApi = {
  list: () => apiRequest<{ items: RepoGroup[] }>('/api/repo-groups'),

  create: (payload: { name: string }) =>
    apiRequest<RepoGroup>('/api/repo-groups', { method: 'POST', body: payload }),

  remove: (id: number) => apiRequest<void>(`/api/repo-groups/${id}`, { method: 'DELETE' }),

  reorder: (groupIds: number[]) =>
    apiRequest<{ items: RepoGroup[] }>('/api/repo-groups/order', {
      method: 'PUT',
      body: { group_ids: groupIds },
    }),
}

export const iconsApi = {
  resolve: (payload: IconResolvePayload) =>
    apiRequest<IconResolveResponse>('/api/icons/resolve', { method: 'POST', body: payload }),

  search: (query: string, limit = 24) =>
    apiRequest<{ items: IconLibraryItem[]; total: number }>('/api/icons/search', {
      query: { q: query, limit },
    }),
}

export const versionsApi = {
  get: (id: number) => apiRequest<ReleaseDetail>(`/api/versions/${id}`),

  patch: (id: number, payload: VersionPatchPayload) =>
    apiRequest<ReleaseDetail>(`/api/versions/${id}`, { method: 'PATCH', body: payload }),

  approve: (id: number, payload: ApprovePayload = {}) =>
    apiRequest<ReleaseDetail>(`/api/versions/${id}/approve`, { method: 'POST', body: payload }),

  reject: (id: number, payload: RejectPayload = {}) =>
    apiRequest<ReleaseDetail>(`/api/versions/${id}/reject`, { method: 'POST', body: payload }),

  reaudit: (id: number) =>
    apiRequest<ReauditResponse>(`/api/versions/${id}/reaudit`, { method: 'POST' }),

  refetch: (id: number) =>
    apiRequest<RefetchResponse>(`/api/versions/${id}/refetch`, { method: 'POST' }),

  remove: (id: number) => apiRequest<void>(`/api/versions/${id}`, { method: 'DELETE' }),
}

export const reviewsApi = {
  list: (query: ReviewListQuery) =>
    apiRequest<Paginated<ReviewItem>>('/api/reviews', { query: { ...query } }),

  bulk: (payload: BulkRequest) =>
    apiRequest<BulkResponse>('/api/reviews/bulk', { method: 'POST', body: payload }),
}

export const reportsApi = {
  list: () => apiRequest<{ items: ReportListItem[] }>('/api/reports'),

  get: (date: string) => apiRequest<ReportDetail>(`/api/reports/${encodeURIComponent(date)}`),

  download: (date: string, fallbackFilename: string) =>
    downloadFile(`/api/reports/${encodeURIComponent(date)}/download`, fallbackFilename),
}

export const searchApi = {
  search: (query: SearchQuery) =>
    apiRequest<Paginated<SearchItem>>('/api/search', { query: { ...query } }),
}

export const runsApi = {
  list: (query: RunListQuery) =>
    apiRequest<Paginated<Run>>('/api/runs', { query: { ...query } }),

  summary: () => apiRequest<RunsSummary>('/api/runs/summary'),

  get: (id: number) => apiRequest<Run>(`/api/runs/${id}`),
}

export const auditJobsApi = {
  list: (query: AuditJobListQuery) =>
    apiRequest<Paginated<AuditJob>>('/api/audit-jobs', { query: { ...query } }),

  get: (id: number) => apiRequest<AuditJobDetail>(`/api/audit-jobs/${id}`),
}

export const jobsApi = {
  list: (query: JobListQuery) =>
    apiRequest<Paginated<JobItem>>('/api/jobs', { query: { ...query } }),

  get: (id: number) => apiRequest<JobDetail>(`/api/jobs/${id}`),
}

export const statusApi = {
  get: () => apiRequest<StatusResponse>('/api/status'),

  healthz: () => fetchHealthz() as Promise<HealthResponse>,
}

export const auditLogApi = {
  list: (query: AuditLogQuery) =>
    apiRequest<Paginated<AuditLogItem>>('/api/audit-log', { query: { ...query } }),
}
