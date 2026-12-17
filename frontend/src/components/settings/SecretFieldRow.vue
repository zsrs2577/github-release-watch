<script setup lang="ts">
import { NCheckbox, NInput, NTag } from 'naive-ui'
import type { SettingFieldDef } from '../../utils/settingsFields'

const props = withDefaults(
  defineProps<{
    def: SettingFieldDef
    configured: boolean
    modelValue: string
    clear: boolean
    sensitive?: boolean
    changed?: boolean
    disabled?: boolean
    anchorId?: string
  }>(),
  {
    sensitive: false,
    changed: false,
    disabled: false,
    anchorId: undefined,
  },
)

const emit = defineEmits<{
  'update:modelValue': [value: string]
  'update:clear': [value: boolean]
}>()

function handleClearChange(checked: boolean): void {
  emit('update:clear', checked)
  if (checked) emit('update:modelValue', '')
}
</script>

<template>
  <div :id="anchorId" class="setting-item" :class="{ 'setting-item--changed': changed }">
    <div class="setting-item-info">
      <div class="setting-item-label">
        <span>{{ def.label }}</span>
        <n-tag v-if="sensitive" type="warning" size="small" :bordered="false">需二次验证</n-tag>
        <n-tag type="default" size="small" :bordered="false">只写密钥</n-tag>
        <n-tag v-if="changed" type="info" size="small" :bordered="false">已修改</n-tag>
      </div>
      <p v-if="def.description" class="setting-item-desc">{{ def.description }}</p>
      <p class="setting-item-meta muted small">
        密钥只写：接口永不返回明文。{{ configured ? '已保存密钥，留空表示保持不变。' : '当前未配置密钥。' }}
      </p>
    </div>
    <div class="setting-item-control secret-control">
      <div class="secret-status">
        <n-tag :type="configured ? 'success' : 'default'" size="small" :bordered="false">
          {{ configured ? '已配置（只写，不显示）' : '未配置' }}
        </n-tag>
      </div>
      <n-input
        :value="modelValue"
        type="password"
        show-password-on="click"
        :placeholder="configured ? '已保存，留空保持不变；输入新值可覆盖' : '请输入密钥（保存后不可回显）'"
        autocomplete="new-password"
        clearable
        :disabled="disabled || clear"
        @update:value="(next: string) => emit('update:modelValue', next)"
      />
      <n-checkbox
        v-if="configured"
        :checked="clear"
        :disabled="disabled"
        @update:checked="handleClearChange"
      >
        清除已保存的密钥（保存后生效，提交 null）
      </n-checkbox>
      <p v-if="clear" class="muted small">将清除已保存的密钥；如需重新配置，请取消勾选后填写新值。</p>
      <p v-if="changed && !clear && !modelValue.trim()" class="muted small">尚未填写新值，保存时不会修改该密钥。</p>
    </div>
  </div>
</template>
