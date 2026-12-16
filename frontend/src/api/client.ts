// 统一 API 客户端：/api 前缀、同源 Cookie、CSRF、统一错误解析、401 处理、elevate 自动重试与文件下载。
// 说明：CSRF token 始终由会话 store 提供（configureApiClient 注入），不写入 localStorage。

export interface ApiErrorPayload {
  code: string
  message: string
  details?: unknown
}

export class ApiError extends Error {
  readonly status: number
  readonly code: string
  readonly details?: unknown
  /** 仅 429 时可能存在：服务端建议的重试等待秒数。 */
  readonly retryAfter?: number

  constructor(
    status: number,
    code: string,
    message: string,
    options: { details?: unknown; retryAfter?: number } = {},
  ) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
    this.details = options.details
    this.retryAfter = options.retryAfter
  }
}

export function isApiError(error: unknown): error is ApiError {
  return error instanceof ApiError
}

/** 用户取消了二次验证（不是需要展示为错误的失败）。 */
export function isElevateCancelled(error: unknown): boolean {
  return error instanceof ApiError && error.code === 'ELEVATE_CANCELLED'
}

export type QueryValue = string | number | boolean | null | undefined
export type QueryParams = Record<string, QueryValue>

export interface RequestOptions {
  method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE'
  body?: unknown
  query?: QueryParams
  signal?: AbortSignal
  /** 默认：非 GET 请求附带 X-CSRF-Token。 */
  csrf?: boolean
  /** 跳过 401 的全局会话清理与跳转（登录、elevate 等由调用方自行处理）。 */
  skipAuthRedirect?: boolean
  /** 跳过 ELEVATE_REQUIRED 自动弹出 TOTP 模态。 */
  skipElevate?: boolean
  headers?: Record<string, string>
}

export interface ApiHooks {
  /** 从会话 store 读取当前 CSRF token（不持久化）。 */
  getCsrfToken: () => string | null
  /** 重新拉取 /api/auth/me 以刷新 CSRF token。 */
  refreshSession: () => Promise<void>
  /** 会话失效（401）时清理会话并跳转登录页。 */
  onUnauthorized: () => void
  /** 弹出全局唯一的 TOTP 模态；用户完成验证返回 true，取消返回 false。 */
  onElevateRequired: () => Promise<boolean>
}

let hooks: ApiHooks = {
  getCsrfToken: () => null,
  refreshSession: async () => undefined,
  onUnauthorized: () => undefined,
  onElevateRequired: async () => false,
}

export function configureApiClient(next: ApiHooks): void {
  hooks = next
}

function buildUrl(path: string, query?: QueryParams): string {
  const url = path.startsWith('/') ? path : `/${path}`
  if (!query) return url
  const search = new URLSearchParams()
  for (const [key, value] of Object.entries(query)) {
    if (value === undefined || value === null || value === '') continue
    search.append(key, String(value))
  }
  const qs = search.toString()
  return qs ? `${url}?${qs}` : url
}

function fallbackCode(status: number): string {
  if (status === 400) return 'BAD_REQUEST'
  if (status === 401) return 'UNAUTHENTICATED'
  if (status === 403) return 'FORBIDDEN'
  if (status === 404) return 'NOT_FOUND'
  if (status === 409) return 'CONFLICT'
  if (status === 422) return 'VALIDATION_ERROR'
  if (status === 429) return 'RATE_LIMITED'
  if (status >= 500) return 'INTERNAL_ERROR'
  return 'HTTP_ERROR'
}

function fallbackMessage(status: number): string {
  if (status === 400) return '请求参数有误'
  if (status === 401) return '未登录或会话已失效，请重新登录'
  if (status === 403) return '没有权限执行该操作'
  if (status === 404) return '请求的资源不存在'
  if (status === 409) return '操作冲突，请刷新后重试'
  if (status === 422) return '提交的数据未通过校验'
  if (status === 429) return '请求过于频繁，请稍后重试'
  if (status >= 500) return '服务暂时不可用，请稍后重试'
  return `请求失败（HTTP ${status}）`
}

function parseRetryAfter(raw: string | null): number | undefined {
  if (!raw) return undefined
  const trimmed = raw.trim()
  if (/^\d+$/.test(trimmed)) return Number(trimmed)
  const date = Date.parse(trimmed)
  if (!Number.isNaN(date)) {
    const seconds = Math.ceil((date - Date.now()) / 1000)
    return seconds > 0 ? seconds : 0
  }
  return undefined
}

async function parseApiError(response: Response): Promise<ApiError> {
  let payload: unknown = null
  try {
    const text = await response.text()
    if (text) {
      try {
        payload = JSON.parse(text)
      } catch {
        payload = { error: { code: fallbackCode(response.status), message: text.slice(0, 300) } }
      }
    }
  } catch {
    // 忽略读取响应体失败，使用状态码兜底。
  }
  const errorObject =
    payload && typeof payload === 'object' && 'error' in payload
      ? (payload as { error?: unknown }).error
      : null
  const record =
    errorObject && typeof errorObject === 'object' ? (errorObject as Record<string, unknown>) : null
  const code =
    record && typeof record.code === 'string' && record.code ? record.code : fallbackCode(response.status)
  const message =
    record && typeof record.message === 'string' && record.message
      ? record.message
      : fallbackMessage(response.status)
  const details = record ? record.details : undefined
  return new ApiError(response.status, code, message, {
    details,
    retryAfter: parseRetryAfter(response.headers.get('retry-after')),
  })
}

async function parseSuccess<T>(response: Response): Promise<T> {
  const text = await response.text()
  if (!text) return undefined as T
  try {
    return JSON.parse(text) as T
  } catch {
    const contentType = response.headers.get('content-type') ?? ''
    if (contentType.includes('json')) {
      throw new ApiError(response.status, 'INVALID_RESPONSE', '服务返回了无法解析的数据')
    }
    return text as unknown as T
  }
}

async function rawFetch(url: string, init: RequestInit): Promise<Response> {
  try {
    return await fetch(url, init)
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') throw error
    throw new ApiError(0, 'NETWORK_ERROR', '网络请求失败，请检查网络连接或服务状态后重试')
  }
}

/**
 * 发起 API 请求：
 * - 自动附带 X-CSRF-Token（写请求）；
 * - 统一解析 `{error:{code,message,details}}`；
 * - 403 CSRF_INVALID 时刷新会话并重试一次；
 * - 403 ELEVATE_REQUIRED 时弹出 TOTP 模态，成功后重试一次；
 * - 401 时清理会话并跳转登录页。
 */
export async function apiRequest<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const method = options.method ?? 'GET'
  const isMutation = method !== 'GET'
  const useCsrf = options.csrf ?? isMutation
  const url = buildUrl(path, options.query)
  const serializedBody = options.body === undefined ? undefined : JSON.stringify(options.body)
  const baseHeaders: Record<string, string> = { Accept: 'application/json', ...(options.headers ?? {}) }
  if (serializedBody !== undefined) baseHeaders['Content-Type'] = 'application/json'

  let csrfRetried = false
  let elevateRetried = false

  for (;;) {
    const headers: Record<string, string> = { ...baseHeaders }
    if (useCsrf) {
      const token = hooks.getCsrfToken()
      if (token) headers['X-CSRF-Token'] = token
    }

    const response = await rawFetch(url, {
      method,
      credentials: 'same-origin',
      headers,
      body: serializedBody,
      signal: options.signal,
    })

    if (response.ok) {
      if (response.status === 204) return undefined as T
      return parseSuccess<T>(response)
    }

    const apiError = await parseApiError(response)

    if (apiError.code === 'CSRF_INVALID' && useCsrf && !csrfRetried) {
      csrfRetried = true
      try {
        await hooks.refreshSession()
      } catch {
        // 刷新失败时仍用现有 token 重试一次，由服务端再次判定。
      }
      continue
    }

    if (apiError.code === 'ELEVATE_REQUIRED' && !options.skipElevate && !elevateRetried) {
      elevateRetried = true
      const elevated = await hooks.onElevateRequired()
      if (!elevated) throw new ApiError(403, 'ELEVATE_CANCELLED', '已取消二次验证')
      continue
    }

    if (response.status === 401 && !options.skipAuthRedirect) {
      hooks.onUnauthorized()
    }
    throw apiError
  }
}

// ---------------------------------------------------------------------------
// 公开接口（/healthz）与文件下载
// ---------------------------------------------------------------------------

export async function fetchHealthz(signal?: AbortSignal): Promise<{ status: string; version: string }> {
  const response = await rawFetch('/healthz', {
    method: 'GET',
    credentials: 'same-origin',
    headers: { Accept: 'application/json' },
    signal,
  })
  if (!response.ok) throw await parseApiError(response)
  return parseSuccess<{ status: string; version: string }>(response)
}

function parseContentDisposition(header: string | null): string | null {
  if (!header) return null
  const utf8Match = /filename\*\s*=\s*(?:UTF-8|utf-8)''([^;]+)/i.exec(header)
  if (utf8Match?.[1]) {
    try {
      return decodeURIComponent(utf8Match[1].trim().replace(/^"|"$/g, ''))
    } catch {
      return utf8Match[1].trim().replace(/^"|"$/g, '')
    }
  }
  const plainMatch = /filename\s*=\s*("([^"]+)"|[^;]+)/i.exec(header)
  const raw = plainMatch?.[2] ?? plainMatch?.[1]
  if (!raw) return null
  return raw.trim().replace(/^"|"$/g, '')
}

function triggerBlobDownload(blob: Blob, filename: string): void {
  const objectUrl = URL.createObjectURL(blob)
  const anchor = document.createElement('a')
  anchor.href = objectUrl
  anchor.download = filename
  anchor.rel = 'noopener'
  anchor.style.display = 'none'
  document.body.appendChild(anchor)
  anchor.click()
  anchor.remove()
  window.setTimeout(() => URL.revokeObjectURL(objectUrl), 2000)
}

/**
 * 带 Cookie 的受保护文件下载（changelog / 日报）。
 * 通过 fetch + Blob 下载，以便正确处理 401/404 等 JSON 错误并自动刷新 CSRF。
 */
export async function downloadFile(path: string, fallbackFilename: string): Promise<string> {
  const response = await rawFetch(buildUrl(path), {
    method: 'GET',
    credentials: 'same-origin',
    headers: { Accept: 'text/markdown, application/json' },
  })
  if (!response.ok) {
    const apiError = await parseApiError(response)
    if (response.status === 401) hooks.onUnauthorized()
    throw apiError
  }
  const blob = await response.blob()
  const filename = parseContentDisposition(response.headers.get('content-disposition')) ?? fallbackFilename
  triggerBlobDownload(blob, filename)
  return filename
}
