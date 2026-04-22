<script setup lang="ts">
import { QuestionFilled } from '@element-plus/icons-vue'

defineProps<{
  label: string
  tip?: string
}>()
</script>

<template>
  <div class="param-field">
    <div class="param-field-label">
      <span>{{ label }}</span>
      <el-tooltip v-if="tip" :content="tip" placement="top">
        <el-icon class="param-hint-icon"><QuestionFilled /></el-icon>
      </el-tooltip>
    </div>
    <div class="param-field-input">
      <slot />
    </div>
  </div>
</template>
