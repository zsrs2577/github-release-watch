<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { NButton, NInputNumber, NModal } from 'naive-ui'

/**
 * 长按上下移按钮（阈值由设置项 `repo_move_long_press_ms` 决定）后弹出的「一次移动多位」面板。
 * 记忆的步数由调用方读写 localStorage，组件本身只负责交互与校验。
 */
const props = withDefaults(
  defineProps<{
    show: boolean
    /** 方向：决定标题与按钮文案。 */
    direction: 'up' | 'down'
    /** 当前项在列表中的位置（1 起）与总数，用于上限提示。 */
    position: number
    total: number
    /** 预填的步数（上次记忆值）。 */
    defaultSteps?: number
    /** 长按阈值提示文本，例如「0.3 秒」。 */
    longPressHint?: string
    loading?: boolean
  }>(),
  { defaultSteps: 1, loading: false, longPressHint: '0.3 秒' },
)

const emit = defineEmits<{
  'update:show': [value: boolean]
  confirm: [steps: number]
}>()

const steps = ref<number>(props.defaultSteps)

const maxSteps = computed(() => {
  if (props.total <= 0) return 1
  return props.direction === 'up' ? Math.max(1, props.position - 1) : Math.max(1, props.total - props.position)
})

const canMove = computed(() => maxSteps.value >= 1 && steps.value >= 1)

const hint = computed(() => {
  if (maxSteps.value <= 0) return '已在边界，无法继续移动'
  const target = props.direction === 'up'
    ? Math.max(1, props.position - steps.value)
    : Math.min(props.total, props.position + steps.value)
  return `将移动到第 ${target} 位（共 ${props.total} 位，最多可移动 ${maxSteps.value} 位）`
})

watch(
  () => props.show,
  (visible) => {
    if (!visible) return
    steps.value = Math.min(Math.max(1, props.defaultSteps || 1), Math.max(1, maxSteps.value))
  },
  { immediate: true },
)

function close(): void {
  emit('update:show', false)
}

function confirmMove(): void {
  if (!canMove.value) return
  emit('confirm', Math.min(steps.value, Math.max(1, maxSteps.value)))
}
</script>

<template>
  <n-modal
    :show="show"
    preset="card"
    :title="direction === 'up' ? '一次上移多位' : '一次下移多位'"
    class="move-steps-modal"
    :mask-closable="!loading"
    :closable="!loading"
    @update:show="emit('update:show', $event)"
  >
    <p class="muted small mb-8">
      按住 ↑ / ↓ 按钮 {{ longPressHint }} 可打开此面板。输入的位数会被记住，下次长按时自动填入。
    </p>
    <div class="move-steps-field">
      <span>移动</span>
      <n-input-number
        v-model:value="steps"
        :min="1"
        :max="Math.max(1, maxSteps)"
        :step="1"
        size="small"
        class="move-steps-input"
        :disabled="loading"
        @keyup.enter="confirmMove"
      />
      <span>位</span>
    </div>
    <p class="muted small move-steps-hint">{{ hint }}</p>
    <template #footer>
      <div class="move-steps-footer">
        <n-button size="small" :disabled="loading" @click="close">取消</n-button>
        <n-button
          size="small"
          type="primary"
          :loading="loading"
          :disabled="!canMove"
          @click="confirmMove"
        >
          移动
        </n-button>
      </div>
    </template>
  </n-modal>
</template>
