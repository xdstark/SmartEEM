<script setup lang="ts">
import { computed } from 'vue'
import { downloadUrl } from '../api'
import { useI18n } from '../i18n'
import { useAnalysisStore } from '../stores/analysis'
import { useReportStore } from '../stores/report'

const props = defineProps<{ visible: boolean }>()
const emits = defineEmits<{ (e: 'update:visible', value: boolean): void }>()
const analysis = useAnalysisStore()
const report = useReportStore()
const { t } = useI18n()
const scopeOptions = computed(() => [
  { label: t('Full'), value: 'full' },
  { label: t('ROI'), value: 'roi' },
])

async function generate() {
  await analysis.run('/export/report', { ...report.exportState() }, 'report')
}

function openDownload(path: string) {
  window.open(downloadUrl(path), '_blank')
}
</script>

<template>
  <el-drawer :model-value="props.visible" :title="t('Interactive Report HTML')" size="420px" @close="emits('update:visible', false)">
    <el-form label-position="top">
      <el-form-item :label="t('Analysis region')">
        <el-segmented v-model="report.scope_region" :options="scopeOptions" />
      </el-form-item>
      <el-form-item :label="t('Sections')">
        <el-checkbox-group v-model="report.sections">
          <el-checkbox label="feature_summary">{{ t('Feature summary') }}</el-checkbox>
          <el-checkbox label="pca">{{ t('PCA') }}</el-checkbox>
          <el-checkbox label="parafac">{{ t('PARAFAC') }}</el-checkbox>
          <el-checkbox label="stern_volmer">{{ t('Stern-Volmer') }}</el-checkbox>
        </el-checkbox-group>
      </el-form-item>
      <el-form-item :label="t('Content options')">
        <el-checkbox v-model="report.include_tables">{{ t('Include tables') }}</el-checkbox>
        <el-checkbox v-model="report.include_figures">{{ t('Include figure placeholders') }}</el-checkbox>
      </el-form-item>
      <el-button type="primary" @click="generate">{{ t('Generate HTML Report') }}</el-button>
      <el-progress
        v-if="analysis.jobs.report"
        :percentage="Math.round((Number(analysis.jobs.report.progress || 0)) * 100)"
        :indeterminate="analysis.running.report && Number(analysis.jobs.report.progress || 0) < 1"
        class="progress-block"
      />
      <p v-if="analysis.jobs.report?.message" class="field-help">{{ analysis.jobs.report.message }}</p>
      <el-alert v-if="analysis.jobs.report?.status === 'failed'" :title="String(analysis.jobs.report.error || analysis.jobs.report.message || t('Report generation failed.'))" type="error" :closable="false" show-icon />
      <el-button
        v-if="analysis.jobs.report?.status === 'completed' && analysis.jobs.report?.job_id"
        type="success"
        size="large"
        class="download-action-button prominent-download-button"
        @click="openDownload(`/export/download/${analysis.jobs.report.job_id}`)"
      >
        {{ t('Download Report HTML') }}
      </el-button>
    </el-form>
  </el-drawer>
</template>
