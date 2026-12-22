<script setup lang="ts">
import { nextTick, ref, watch } from 'vue'
import { NAlert, NButton, NInput, NModal, NSpace } from 'naive-ui'
import type { InputInst } from 'naive-ui'
import { useElevateStore } from '../stores/elevate'

const elevate = useElevateStore()
const code = ref('')
const inputRef = ref<InputInst | null>(null)

watch(
  () => elevate.visible,
  (visible) => {
    if (!visible) return
    code.value = ''
    void nextTick(() => {
      inputRef.value?.focus()
    })
  },
)

watch(code, (value) => {
  const digits = value.replace(/\D/g, '').slice(0, 6)
  if (digits !== value) code.value = digits
})

function handleShowChange(value: boolean): void {
  if (!value) elevate.cancel()
}

async function submit(): Promise<void> {
  if (elevate.submitting) return
  const ok = await elevate.submit(code.value)
  if (ok) code.value = ''
}
</script>

<template>
  <n-modal
    :show="elevate.visible"
    preset="card"
    title="安全验证"
    class="elevate-modal"
    :mask-closable="false"
    :closable="!elevate.submitting"
    :close-on-esc="!elevate.submitting"
    @update:show="handleShowChange"
  >
    <div class="elevate-body">
      <p class="elevate-desc">
        该操作涉及敏感设置或需要二次验证的动作。请输入认证器 App 中当前显示的 6 位 TOTP 验证码。
      </p>
      <n-alert v-if="elevate.error" type="error" :bordered="false" class="elevate-error">
        {{ elevate.error }}
      </n-alert>
      <n-input
        ref="inputRef"
        v-model:value="code"
        placeholder="6 位数字验证码"
        maxlength="6"
        :input-props="{
          id: 'elevate-totp',
          name: 'totp',
          autocomplete: 'one-time-code',
          inputmode: 'numeric',
          pattern: '[0-9]*',
          autocapitalize: 'off',
          spellcheck: false,
          'aria-label': 'TOTP verification code',
        }"
        size="large"
        :disabled="elevate.submitting"
        @keyup.enter="submit"
      />
      <p class="elevate-hint">
        验证成功后将自动重试刚才的操作；在本会话的二次验证有效期内无需重复输入。
      </p>
    </div>
    <template #footer>
      <n-space justify="end">
        <n-button :disabled="elevate.submitting" @click="elevate.cancel()">取消</n-button>
        <n-button
          type="primary"
          :loading="elevate.submitting"
          :disabled="code.length !== 6"
          @click="submit"
        >
          验证并继续
        </n-button>
      </n-space>
    </template>
  </n-modal>
</template>
