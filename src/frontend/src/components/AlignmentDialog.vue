<script setup lang="ts">
import { computed, ref } from 'vue'
import { useI18n } from '../i18n'
import { useWorkspaceStore } from '../stores/workspace'

const store = useWorkspaceStore()
const { t } = useI18n()
const mode = ref<'strict_reject' | 'interpolate_to_reference' | 'common_intersection'>('interpolate_to_reference')
const referenceSampleId = computed(() => String(store.workspace?.alignment_summary?.reference_sample_id || ''))

async function confirm() {
  await store.applyAlignment({ mode: mode.value, reference_sample_id: referenceSampleId.value })
}
</script>

<template>
  <el-dialog :model-value="store.alignmentDialogVisible" :title="t('Alignment Setup')" width="640px" :close-on-click-modal="false" :show-close="false">
    <p>{{ t('The uploaded datasets do not share a consistent Ex/Em grid. Choose the alignment strategy once for this workspace.') }}</p>
    <el-descriptions :column="1" border v-if="store.workspace?.alignment_summary">
      <el-descriptions-item :label="t('Reference sample')">{{ store.workspace.alignment_summary.reference_sample_id }}</el-descriptions-item>
      <el-descriptions-item :label="t('Mismatch count')">{{ store.workspace.alignment_summary.mismatches?.length || 0 }}</el-descriptions-item>
    </el-descriptions>
    <el-radio-group v-model="mode" class="full-width-radio">
      <el-radio label="strict_reject">{{ t('Strict reject') }}</el-radio>
      <el-radio label="interpolate_to_reference">{{ t('Interpolate to reference') }}</el-radio>
      <el-radio label="common_intersection">{{ t('Common intersection') }}</el-radio>
    </el-radio-group>
    <template #footer>
      <el-button type="primary" @click="confirm">{{ t('Confirm alignment') }}</el-button>
    </template>
  </el-dialog>
</template>
