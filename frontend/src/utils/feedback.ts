import type { DialogApi, MessageApi } from 'naive-ui'
import { ApiError, isApiError, isElevateCancelled } from '../api/client'

// 全局反馈入口：由 AppContent 在 Naive UI Provider 内部注册，视图与 API 层共享。
let messageApi: MessageApi | null = null
let dialogApi: DialogApi | null = null

export function registerFeedback(message: MessageApi, dialog: DialogApi): void {
  messageApi = message
  dialogApi = dialog
}

export function resetFeedback(): void {
  messageApi = null
  dialogApi = null
}

export function errorText(error: unknown): string {
  if (isApiError(error)) {
    if (error.code === 'VALIDATION_ERROR') {
      const detailText = extractValidationDetails(error.details)
      if (detailText) return `${error.message}：${detailText}`
    }
    if (error.code === 'RATE_LIMITED' && error.retryAfter !== undefined) {
      return `${error.message}（请在 ${error.retryAfter} 秒后重试）`
    }
    return error.message || '操作失败'
  }
  if (error instanceof Error && error.message) return error.message
  return '操作失败，请稍后重试'
}

function extractValidationDetails(details: unknown): string {
  if (!Array.isArray(details)) return ''
  const parts: string[] = []
  for (const item of details) {
    if (!item || typeof item !== 'object') continue
    const record = item as Record<string, unknown>
    const location = Array.isArray(record.loc) ? record.loc.map(String).join('.') : ''
    const message = typeof record.msg === 'string' ? record.msg : ''
    if (message) parts.push(location ? `${location}: ${message}` : message)
    if (parts.length >= 3) break
  }
  return parts.join('；')
}

export function notifySuccess(content: string): void {
  messageApi?.success(content)
}

export function notifyInfo(content: string): void {
  messageApi?.info(content)
}

export function notifyWarning(content: string): void {
  messageApi?.warning(content)
}

/** 展示错误消息；用户主动取消二次验证时不提示。 */
export function notifyError(error: unknown): void {
  if (isElevateCancelled(error)) return
  if (error instanceof ApiError && error.code === 'ELEVATE_CANCELLED') return
  messageApi?.error(errorText(error))
}

export interface ConfirmOptions {
  title: string
  content: string
  positiveText?: string
  negativeText?: string
  type?: 'info' | 'warning' | 'error' | 'success'
}

/** 基于 Naive UI Dialog 的 Promise 化确认框。 */
export function confirmAction(options: ConfirmOptions): Promise<boolean> {
  const api = dialogApi
  if (!api) {
    return Promise.resolve(window.confirm(`${options.title}\n\n${options.content}`))
  }
  return new Promise<boolean>((resolve) => {
    let settled = false
    const finish = (value: boolean): void => {
      if (settled) return
      settled = true
      resolve(value)
    }
    const common = {
      title: options.title,
      content: options.content,
      positiveText: options.positiveText ?? '确定',
      negativeText: options.negativeText ?? '取消',
      maskClosable: false,
      closeOnEsc: true,
      onPositiveClick: () => finish(true),
      onNegativeClick: () => finish(false),
      onClose: () => finish(false),
      onAfterLeave: () => finish(false),
    }
    const type = options.type ?? 'warning'
    api[type](common)
  })
}

/** 将错误信息写入剪贴板（带降级方案）。 */
export async function copyText(text: string): Promise<boolean> {
  try {
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(text)
      return true
    }
  } catch {
    // 继续尝试降级方案。
  }
  try {
    const textarea = document.createElement('textarea')
    textarea.value = text
    textarea.setAttribute('readonly', 'true')
    textarea.style.position = 'fixed'
    textarea.style.opacity = '0'
    document.body.appendChild(textarea)
    textarea.select()
    const ok = document.execCommand('copy')
    textarea.remove()
    return ok
  } catch {
    return false
  }
}
