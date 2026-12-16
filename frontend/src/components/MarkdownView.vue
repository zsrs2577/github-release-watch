<script setup lang="ts">
import { computed } from 'vue'
import MarkdownIt from 'markdown-it'
import DOMPurify from 'dompurify'
import type { Config } from 'dompurify'

const props = withDefaults(
  defineProps<{
    /** Markdown 源文本（原文、草稿、定稿、日报等）。 */
    source?: string | null
    emptyText?: string
    /** 是否启用滚动高度限制（用于版本对比面板）。 */
    scrollable?: boolean
  }>(),
  {
    source: '',
    emptyText: '（暂无内容）',
    scrollable: false,
  },
)

// 仅渲染 Markdown + 受控 HTML；不加载任何远程图片。
const md = new MarkdownIt({
  html: true,
  linkify: true,
  breaks: true,
  typographer: false,
})

// 图片语法不渲染 <img>：远程图片仅显示为占位文字 / 外链，绝不自动加载。
md.renderer.rules.image = (tokens, idx) => {
  const token = tokens[idx]
  if (!token) return ''
  const alt = String(token.content || '未命名图片')
  const src = String(token.attrGet('src') ?? '')
  const escapedAlt = md.utils.escapeHtml(alt)
  if (/^https?:\/\//i.test(src)) {
    return `<a href="${md.utils.escapeHtml(src)}" target="_blank" rel="noopener noreferrer nofollow" class="md-image-placeholder">[图片：${escapedAlt}]</a>`
  }
  return `<span class="md-image-placeholder">[图片已禁用：${escapedAlt}]</span>`
}

const sanitizeConfig: Config = {
  USE_PROFILES: { html: true },
  FORBID_TAGS: [
    'img',
    'picture',
    'source',
    'iframe',
    'frame',
    'frameset',
    'object',
    'embed',
    'video',
    'audio',
    'track',
    'svg',
    'math',
    'canvas',
    'map',
    'area',
    'style',
    'link',
    'meta',
    'base',
    'form',
    'input',
    'button',
    'textarea',
    'select',
    'option',
    'portal',
  ],
  FORBID_ATTR: ['style', 'srcset', 'poster', 'background', 'action', 'formaction', 'ping'],
  ALLOW_DATA_ATTR: false,
  ALLOW_UNKNOWN_PROTOCOLS: false,
}

function isSafeHref(href: string): boolean {
  const trimmed = href.trim().toLowerCase()
  if (!trimmed) return false
  if (trimmed.startsWith('#')) return true
  if (trimmed.startsWith('/') && !trimmed.startsWith('//')) return true
  if (trimmed.startsWith('http://') || trimmed.startsWith('https://') || trimmed.startsWith('mailto:')) {
    return true
  }
  return false
}

// 模块级仅注册一次：所有外链在新窗口打开并带 rel=noopener；移除内联样式与危险链接。
DOMPurify.addHook('afterSanitizeAttributes', (node) => {
  if (!(node instanceof Element)) return
  if (node.tagName === 'A') {
    const href = node.getAttribute('href')
    if (href && !isSafeHref(href)) {
      node.removeAttribute('href')
    }
    node.setAttribute('target', '_blank')
    node.setAttribute('rel', 'noopener noreferrer nofollow')
  }
})

const rendered = computed(() => {
  const raw = props.source ?? ''
  if (!raw.trim()) return ''
  const html = md.render(raw)
  return DOMPurify.sanitize(html, sanitizeConfig) as string
})

const isEmpty = computed(() => rendered.value.trim() === '')
</script>

<template>
  <div class="markdown-view" :class="{ 'markdown-view--scrollable': scrollable }">
    <div v-if="isEmpty" class="markdown-empty">{{ emptyText }}</div>
    <!-- eslint-disable-next-line vue/no-v-html — 已通过 DOMPurify 消毒并禁止远程图片 -->
    <div v-else class="markdown-body" v-html="rendered" />
  </div>
</template>
