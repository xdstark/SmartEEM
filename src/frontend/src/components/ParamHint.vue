<script setup lang="ts">
import { QuestionFilled } from '@element-plus/icons-vue'

defineProps<{
  label: string
  tip: string
}>()
</script>

<template>
  <div class="param-hint">
    <span>{{ label }}</span>
    <el-tooltip :content="tip" placement="top">
      <el-icon class="param-hint-icon"><QuestionFilled /></el-icon>
    </el-tooltip>
  </div>
</template>
