<script setup lang="ts">
import { useI18n } from '../i18n'

defineProps<{
  visible: boolean
  content: Record<string, unknown> | null
}>()
const emits = defineEmits<{ (e: 'update:visible', value: boolean): void }>()
const { t } = useI18n()
</script>

<template>
  <el-dialog :model-value="visible" :title="t('About SmartEEM')" width="520px" @close="emits('update:visible', false)">
    <el-descriptions v-if="content" :column="1" border>
      <el-descriptions-item :label="t('Name')">{{ t(String(content.name || '')) }}</el-descriptions-item>
      <el-descriptions-item :label="t('Edition')">{{ t(String(content.edition || '')) }}</el-descriptions-item>
      <el-descriptions-item :label="t('Focus')">{{ t(String(content.focus || '')) }}</el-descriptions-item>
      <el-descriptions-item :label="t('Citation')">{{ t(String(content.citation_note || '')) }}</el-descriptions-item>
    </el-descriptions>
  </el-dialog>
</template>
