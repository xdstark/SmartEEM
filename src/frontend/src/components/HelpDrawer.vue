<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from '../i18n'

const props = defineProps<{
  visible: boolean
  content: Record<string, unknown> | null
}>()
const emits = defineEmits<{ (e: 'update:visible', value: boolean): void }>()
const { t } = useI18n()
const overview = computed(() => Array.isArray(props.content?.overview) ? props.content?.overview as string[] : [])
</script>

<template>
  <el-drawer :model-value="visible" :title="t('Help')" size="420px" @close="emits('update:visible', false)">
    <ul v-if="overview.length">
      <li v-for="item in overview" :key="item">{{ t(item) }}</li>
    </ul>
  </el-drawer>
</template>
