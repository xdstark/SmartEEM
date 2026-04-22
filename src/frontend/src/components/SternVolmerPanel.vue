<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import DataTable from './DataTable.vue'
import ParamField from './ParamField.vue'
import PlotFigure from './PlotFigure.vue'
import { api, downloadUrl, fetchCurrentBatch } from '../api'
import { useI18n } from '../i18n'
import { useAnalysisStore } from '../stores/analysis'
import { useChatStore } from '../stores/chat'

const analysis = useAnalysisStore()
const chat = useChatStore()
const { t } = useI18n()
const scopeRegion = ref<'full' | 'roi'>('full')
/** Strict mode: user types the batch column name (e.g. Peak_*). */
const featureStrict = ref('Peak_A')
/** Generic mode: Y and X from batch table (two different numeric features). */
const genericY = ref('')
const genericX = ref('')
const fitMode = ref<'stern_volmer' | 'generic_response'>('stern_volmer')
const explicitF0 = ref('')
const metadataColumns = ref<string[]>([])
const scopeOptions = computed(() => [
  { label: t('Full'), value: 'full' },
  { label: t('ROI'), value: 'roi' },
])
const fitModeOptions = computed(() => [
  { label: t('Strict Stern-Volmer'), value: 'stern_volmer' },
  { label: t('Generic response fit'), value: 'generic_response' },
])

const batchColumns = ref<string[]>([])

function metaCols(cols: string[]) {
  const skip = ['SampleID', 'SourceFile', 'InstrumentType', 'FormatID', 'Scope', 'FeatureError']
  return cols.filter((col: string) => !skip.includes(col))
}

type BatchCurrentPayload = { table?: { columns?: string[] }; columns?: string[] }

function columnsFromBatchPayload(data: BatchCurrentPayload | null | undefined): string[] {
  if (!data) return []
  const cols = data.table?.columns ?? data.columns
  return metaCols(Array.isArray(cols) ? cols : [])
}

async function refreshBatchColumnsForScope() {
  try {
    const data = (await fetchCurrentBatch({ scope_region: scopeRegion.value })) as BatchCurrentPayload
    batchColumns.value = columnsFromBatchPayload(data)
  } catch {
    const batch = analysis.results.batch as BatchCurrentPayload | null
    batchColumns.value = columnsFromBatchPayload(batch)
  }
}

watch(
  scopeRegion,
  () => {
    void refreshBatchColumnsForScope()
  },
  { immediate: true },
)

watch(
  () => analysis.results.batch,
  () => {
    void refreshBatchColumnsForScope()
  },
  { deep: true },
)

function pickDefaultGenericAxes() {
  const cols = batchColumns.value
  if (!cols.length) return
  if (!genericY.value || !cols.includes(genericY.value)) {
    genericY.value = cols.includes('FI') ? 'FI' : cols[0]
  }
  if (!genericX.value || !cols.includes(genericX.value) || genericX.value === genericY.value) {
    genericX.value = cols.find(c => c !== genericY.value) || ''
  }
}

watch(batchColumns, () => {
  if (fitMode.value === 'generic_response')
    pickDefaultGenericAxes()
}, { immediate: true })

watch(fitMode, (m) => {
  if (m === 'generic_response')
    pickDefaultGenericAxes()
})

watch(genericY, (y) => {
  if (genericX.value === y) {
    genericX.value = batchColumns.value.find(c => c !== y) || ''
  }
})

const genericXOptions = computed(() => batchColumns.value.filter(c => c !== genericY.value))
const genericYOptions = computed(() => batchColumns.value.filter(c => c !== genericX.value))

async function onMetadataUpload(uploadFile: any) {
  if (!uploadFile.raw) return
  const formData = new FormData()
  formData.append('file', uploadFile.raw)
  const { data } = await api.post('/analysis/stern-volmer/metadata', formData)
  metadataColumns.value = data.columns
}

async function runSv() {
  if (fitMode.value === 'generic_response') {
    if (!genericY.value || !genericX.value) {
      ElMessage.warning(t('Select both response (Y) and predictor (X) from the feature table.'))
      return
    }
    if (genericY.value === genericX.value) {
      ElMessage.warning(t('Y and X must be two different columns.'))
      return
    }
  } else {
    const name = featureStrict.value?.trim()
    if (!name) {
      ElMessage.warning(t('Enter the response feature name for strict Stern-Volmer (e.g. Peak_A).'))
      return
    }
  }

  const payload: Record<string, unknown> = {
    scope_region: scopeRegion.value,
    feature: fitMode.value === 'stern_volmer' ? featureStrict.value.trim() : genericY.value,
    fit_mode: fitMode.value,
    explicit_f0: explicitF0.value || undefined,
  }
  if (fitMode.value === 'generic_response')
    payload.x_feature = genericX.value

  await analysis.run('/analysis/stern-volmer', payload, 'sv')
  await chat.refreshAll()
}

async function addToAiContext() {
  await chat.addContextBlock(`stern_volmer:${scopeRegion.value}`)
  ElMessage.success('Context block added to AI Copilot.')
}

const result = computed(() => analysis.results.sv as any)
const job = computed(() => analysis.jobs.sv as any)

function openDownload(path: string) {
  window.open(downloadUrl(path), '_blank')
}

const fitFigure = computed(() => {
  if (!result.value?.concentration?.length) return []
  return [
    {
      x: result.value.concentration,
      y: result.value.intensity,
      type: 'scatter',
      mode: 'markers',
      name: t('Observed'),
    },
    {
      x: result.value.concentration,
      y: result.value.best_model.Predicted,
      type: 'scatter',
      mode: 'lines',
      name: result.value.best_model.Model,
    },
  ]
})
const residualFigure = computed(() => {
  if (!result.value?.best_model?.Residuals?.length) return []
  return [
    {
      x: result.value.concentration,
      y: result.value.best_model.Residuals,
      type: 'bar',
      name: t('Residual'),
    },
  ]
})

function formatCell(_row: Record<string, unknown>, _column: unknown, value: unknown) {
  return typeof value === 'number' ? value.toFixed(2) : value
}
</script>

<template>
  <div class="work-panel">
    <div class="panel-title">{{ t('Stern-Volmer') }}</div>
    <div class="control-bar">
      <ParamField :label="t('Analysis region')" :tip="t('Choose the full EEM or ROI-derived batch feature table for Stern-Volmer modeling.')">
        <el-segmented v-model="scopeRegion" :options="scopeOptions" />
      </ParamField>
      <ParamField :label="t('Fit mode')" :tip="t('Strict: intensity-like Y from typed column name + [Q] from metadata. Generic: empirical Y vs X from two batch columns (no Stern-Volmer constant without validation).')">
        <el-select v-model="fitMode" style="width: 240px">
          <el-option v-for="option in fitModeOptions" :key="option.value" :label="option.label" :value="option.value" />
        </el-select>
      </ParamField>

      <template v-if="fitMode === 'stern_volmer'">
        <ParamField
          :label="t('Response feature (manual)')"
          :tip="t('Exact column name in the batch table, e.g. Peak_A, Region_I_Vol. Strict mode needs intensity-like responses and concentration metadata.')"
        >
          <el-input v-model="featureStrict" :placeholder="t('e.g. Peak_A')" style="width: 240px" />
        </ParamField>
        <ParamField :label="t('Concentration metadata')" :tip="t('Upload a table with Concentration and SampleID or SourceFile (or use workspace labels with Concentration).')">
          <el-upload :auto-upload="false" :show-file-list="false" action="#" :on-change="onMetadataUpload">
            <el-button>{{ t('Upload metadata') }}</el-button>
          </el-upload>
        </ParamField>
      </template>

      <template v-else>
        <ParamField
          :label="t('Response (Y)')"
          :tip="t('Fluorescence-related response from the current batch feature table (e.g. FI).')"
        >
          <el-select v-model="genericY" filterable :placeholder="t('Select Y')" style="width: 240px" :disabled="!batchColumns.length">
            <el-option v-for="col in genericYOptions.length ? genericYOptions : batchColumns" :key="col" :label="col" :value="col" />
          </el-select>
        </ParamField>
        <ParamField
          :label="t('Predictor (X)')"
          :tip="t('Second batch column for the horizontal axis (e.g. another index, integrated region, or any numeric covariate). Must differ from Y.')"
        >
          <el-select v-model="genericX" filterable :placeholder="t('Select X')" style="width: 240px" :disabled="!batchColumns.length">
            <el-option v-for="col in genericXOptions" :key="col" :label="col" :value="col" />
          </el-select>
        </ParamField>
      </template>

      <ParamField :label="t('Explicit F0 (optional)')" :tip="t('Leave blank to use the response at [Q]=0. Provide a positive baseline only when the reference response is known independently.')">
        <el-input v-model="explicitF0" placeholder="Optional positive baseline" style="width: 220px" />
      </ParamField>
      <el-button type="primary" @click="runSv">{{ t('Run') }}</el-button>
      <el-button plain @click="addToAiContext">{{ t('Add to AI Context') }}</el-button>
      <el-button
        type="success"
        class="download-action-button"
        @click="openDownload(`/export/stern-volmer?scope_region=${scopeRegion}`)"
      >
        {{ t('Download Export') }}
      </el-button>
    </div>
    <el-alert
      v-if="fitMode === 'stern_volmer'"
      :title="t('Strict mode: upload concentration metadata (or labels with Concentration). Response must be intensity-like (Peak_*, Region_*_Vol, etc.).')"
      type="info"
      :closable="false"
      show-icon
      class="info-tip"
    />
    <el-alert
      v-else
      :title="t('Generic mode: choose Y and X from the batch table only — FI alone is not enough; pick a second column for the x-axis. Run Feature Calculation first if the list is empty.')"
      type="info"
      :closable="false"
      show-icon
      class="info-tip"
    />
    <el-alert
      :title="fitMode === 'stern_volmer'
        ? t('Strict Stern-Volmer mode only supports intensity-like fluorescence responses such as Peak_* or Region_*_Vol / Total_Volume.')
        : t('Generic response mode fits Y vs X empirically; do not interpret coefficients as Stern-Volmer Ksv without physical validation.')"
      type="warning"
      :closable="false"
      show-icon
      class="info-tip"
    />
    <el-progress
      v-if="job"
      :percentage="Math.round((Number(job.progress || 0)) * 100)"
      :indeterminate="analysis.running.sv && Number(job.progress || 0) < 1"
      class="progress-block"
    />
    <el-alert v-if="metadataColumns.length" :title="t('Metadata columns: {columns}', { columns: metadataColumns.join(', ') })" type="success" show-icon />
    <PlotFigure v-if="fitFigure.length" :data="fitFigure" :layout="{ title: t('Stern-Volmer Model Fit and Observed Fluorescence Response'), xaxis: { title: '[Q]' }, yaxis: { title: result?.response_metric || t('Intensity') } }" :height="340" />
    <p v-if="fitFigure.length" class="result-caption">{{ t('Figure. Observed fluorescence response and fitted Stern-Volmer model under the selected feature definition.') }}</p>
    <PlotFigure v-if="residualFigure.length" :data="residualFigure" :layout="{ title: t('Residual Distribution for the Selected Stern-Volmer Model'), xaxis: { title: '[Q]' }, yaxis: { title: t('Residual') } }" :height="280" />
    <p v-if="residualFigure.length" class="result-caption">{{ t('Figure. Residual distribution of the selected Stern-Volmer model across quencher concentration levels.') }}</p>
    <DataTable v-if="result?.model_comparison?.rows?.length" :rows="result.model_comparison.rows" :columns="result.model_comparison.columns" />
    <p v-if="result?.model_comparison?.rows?.length" class="result-caption">{{ t('Table. Comparative statistics for all fitted Stern-Volmer model candidates.') }}</p>
    <el-descriptions v-if="result?.best_model" :column="1" border class="result-table">
      <el-descriptions-item :label="t('Fit mode')">{{ result.fit_mode }}</el-descriptions-item>
      <el-descriptions-item :label="t('Best model')">{{ result.best_model.Model }}</el-descriptions-item>
      <el-descriptions-item label="F0">{{ result.f0 }}</el-descriptions-item>
      <el-descriptions-item :label="t('Response metric')">{{ result.response_metric }}</el-descriptions-item>
      <el-descriptions-item :label="t('Parameters')">{{ JSON.stringify(result.best_model.Parameters) }}</el-descriptions-item>
      <el-descriptions-item :label="t('Confidence intervals')">{{ JSON.stringify(result.best_model.ConfidenceIntervals) }}</el-descriptions-item>
      <el-descriptions-item :label="t('Method note')">{{ result.method_note }}</el-descriptions-item>
    </el-descriptions>
    <el-alert v-if="job?.status === 'failed'" :title="String(job.error || job.message || t('Stern-Volmer analysis failed.'))" type="error" :closable="false" show-icon />
  </div>
</template>
