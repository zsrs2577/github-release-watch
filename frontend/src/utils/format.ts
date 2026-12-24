import dayjs from 'dayjs'

const EMPTY = '—'

export function formatDateTime(value: string | null | undefined, fallback = EMPTY): string {
  if (!value) return fallback
  const parsed = dayjs(value)
  return parsed.isValid() ? parsed.format('YYYY-MM-DD HH:mm:ss') : fallback
}

export function formatDate(value: string | null | undefined, fallback = EMPTY): string {
  if (!value) return fallback
  const parsed = dayjs(value)
  return parsed.isValid() ? parsed.format('YYYY-MM-DD') : fallback
}

export function formatTime(value: string | null | undefined, fallback = EMPTY): string {
  if (!value) return fallback
  const parsed = dayjs(value)
  return parsed.isValid() ? parsed.format('HH:mm') : fallback
}

/** 将毫秒差格式化为简短中文时长。 */
function formatDurationMs(ms: number): string {
  const abs = Math.max(0, Math.abs(ms))
  if (abs < 1000) return `${abs} 毫秒`
  if (abs < 60_000) return `${(abs / 1000).toFixed(abs < 10_000 ? 1 : 0)} 秒`
  if (abs < 3_600_000) {
    const minutes = Math.floor(abs / 60_000)
    const seconds = Math.round((abs % 60_000) / 1000)
    return seconds > 0 ? `${minutes} 分 ${seconds} 秒` : `${minutes} 分钟`
  }
  if (abs < 86_400_000) {
    const hours = Math.floor(abs / 3_600_000)
    const minutes = Math.round((abs % 3_600_000) / 60_000)
    return minutes > 0 ? `${hours} 小时 ${minutes} 分` : `${hours} 小时`
  }
  const days = Math.floor(abs / 86_400_000)
  const hours = Math.round((abs % 86_400_000) / 3_600_000)
  return hours > 0 ? `${days} 天 ${hours} 小时` : `${days} 天`
}

export function formatRelative(value: string | null | undefined, now: number = Date.now(), fallback = EMPTY): string {
  if (!value) return fallback
  const target = dayjs(value)
  if (!target.isValid()) return fallback
  const diff = target.valueOf() - now
  return diff >= 0 ? `${formatDurationMs(diff)}后` : `${formatDurationMs(diff)}前`
}

/** 紧凑日期：月-日 时:分，用于仓库卡片等空间有限的位置。 */
export function formatDateTimeShort(value: string | null | undefined, fallback = EMPTY): string {
  if (!value) return fallback
  const parsed = dayjs(value)
  return parsed.isValid() ? parsed.format('MM-DD HH:mm') : fallback
}

export function formatRunDuration(startedAt: string, finishedAt: string | null): string {
  if (!finishedAt) return '进行中'
  const start = dayjs(startedAt)
  const end = dayjs(finishedAt)
  if (!start.isValid() || !end.isValid()) return EMPTY
  return formatDurationMs(end.valueOf() - start.valueOf())
}

export function formatNumber(value: number | null | undefined, fallback = EMPTY): string {
  if (value === null || value === undefined || Number.isNaN(value)) return fallback
  return value.toLocaleString('zh-CN')
}

export function formatBytes(value: number | null | undefined, fallback = EMPTY): string {
  if (value === null || value === undefined || Number.isNaN(value) || value < 0) return fallback
  if (value === 0) return '0 B'
  const units = ['B', 'KB', 'MB', 'GB', 'TB']
  const index = Math.min(Math.floor(Math.log(value) / Math.log(1024)), units.length - 1)
  const amount = value / 1024 ** index
  return `${amount.toFixed(index === 0 ? 0 : amount >= 10 ? 1 : 2)} ${units[index]}`
}

export function formatCost(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) return EMPTY
  if (value === 0) return '$0'
  if (value < 0.01) return `$${value.toFixed(6).replace(/0+$/, '').replace(/\.$/, '')}`
  return `$${value.toFixed(4).replace(/0+$/, '').replace(/\.$/, '')}`
}

export function truncate(text: string | null | undefined, maxLength = 160): string {
  if (!text) return ''
  const normalized = text.replace(/\s+/g, ' ').trim()
  if (normalized.length <= maxLength) return normalized
  return `${normalized.slice(0, maxLength)}…`
}

/** 将 Markdown 粗略转成纯文本，用于列表摘要。 */
export function markdownToPlainText(markdown: string | null | undefined, maxLength = 180): string {
  if (!markdown) return ''
  const plain = markdown
    .replace(/```[\s\S]*?```/g, ' ')
    .replace(/`([^`]*)`/g, '$1')
    .replace(/!\[[^\]]*\]\([^)]*\)/g, ' ')
    .replace(/\[([^\]]*)\]\([^)]*\)/g, '$1')
    .replace(/^#{1,6}\s+/gm, '')
    .replace(/^\s*[-*+]\s+/gm, '')
    .replace(/^\s*>\s?/gm, '')
    .replace(/[*_~]{1,3}/g, '')
    .replace(/<[^>]+>/g, ' ')
    .replace(/\s+/g, ' ')
    .trim()
  return truncate(plain, maxLength)
}

export function prettyJson(value: unknown): string {
  if (value === null || value === undefined) return ''
  if (typeof value === 'string') return value
  try {
    return JSON.stringify(value, null, 2)
  } catch {
    return String(value)
  }
}
