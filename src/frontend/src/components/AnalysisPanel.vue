<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import DataTable from './DataTable.vue'
import ParamField from './ParamField.vue'
import PlotFigure from './PlotFigure.vue'
import { downloadUrl, fetchCurrentBatch, fetchParafacReconstruction } from '../api'
import { useI18n } from '../i18n'
import { useAnalysisStore } from '../stores/analysis'
import { useAppearanceStore } from '../stores/appearance'
import { useChatStore } from '../stores/chat'

const props = defineProps<{
  title: string
  path: string
  resultKey: string
  exportPath?: string
  defaultPayload?: Record<string, unknown>
  parameterHelp?: string[]
}>()

const analysis = useAnalysisStore()
const appearance = useAppearanceStore()
const chat = useChatStore()
const { t } = useI18n()
const scopeRegion = ref<'full' | 'roi'>('full')
const payload = ref<Record<string, unknown>>({ ...(props.defaultPayload || {}) })
const parafacReconstruction = ref<any | null>(null)
const reconstructionLoading = ref(false)
const reconstructionError = ref('')
const selectedReconstructionKey = ref('mean')

const result = computed(() => analysis.results[props.resultKey])
const job = computed(() => analysis.jobs[props.resultKey] as any)
const running = computed(() => analysis.running[props.resultKey])
const scopeOptions = computed(() => [
  { label: t('Full'), value: 'full' },
  { label: t('ROI'), value: 'roi' },
])

const aiBlockId = computed(() => {
  const mapping: Record<string, string> = {
    batch: 'feature_calculation',
    statistics: 'correlation_clustering',
    pca: 'pca',
    parafac: 'parafac',
    sv: 'stern_volmer',
  }
  const prefix = mapping[props.resultKey]
  return prefix ? `${prefix}:${scopeRegion.value}` : ''
})

function openDownload(path: string) {
  window.open(downloadUrl(path), '_blank')
}

async function runAnalysis() {
  if (props.resultKey === 'batch') {
    batchError.value = ''
  }
  if (props.resultKey === 'parafac') {
    parafacReconstruction.value = null
    reconstructionError.value = ''
    selectedReconstructionKey.value = 'mean'
  }
  const current = await analysis.run(props.path, { scope_region: scopeRegion.value, ...payload.value }, props.resultKey)
  await chat.refreshAll()
  if (props.resultKey === 'batch') {
    try {
      const fetched = await fetchCurrentBatch({ scope_region: scopeRegion.value })
      analysis.results.batch = { ...(fetched as Record<string, unknown>) }
    } catch {
      if (current?.result) {
        analysis.results.batch = { ...(current.result as Record<string, unknown>) }
      }
    }
  }
}

async function addToAiContext() {
  if (!aiBlockId.value) return
  await chat.addContextBlock(aiBlockId.value)
  ElMessage.success('Context block added to AI Copilot.')
}

async function loadParafacReconstruction() {
  if (props.resultKey !== 'parafac' || reconstructionLoading.value) return
  reconstructionLoading.value = true
  reconstructionError.value = ''
  try {
    parafacReconstruction.value = await fetchParafacReconstruction({ scope_region: scopeRegion.value })
  } catch (error: any) {
    reconstructionError.value = error?.response?.data?.detail || error?.message || t('Failed to load PARAFAC reconstruction.')
  } finally {
    reconstructionLoading.value = false
  }
}

function tableColumns(rows: Record<string, unknown>[]) {
  return Object.keys(rows[0] || {})
}

function formatCell(_row: Record<string, unknown>, _column: unknown, value: unknown) {
  return typeof value === 'number' ? value.toFixed(2) : value
}

const pcaOutlierIds = computed(() => {
  if (props.resultKey !== 'pca' || !result.value?.outliers?.rows?.length) return new Set<string>()
  return new Set((result.value.outliers.rows as any[]).filter((r: any) => r.Is_Outlier).map((r: any) => r.SampleID))
})

const pcaScoresFigure = computed(() => {
  if (props.resultKey !== 'pca' || !result.value?.scores?.rows?.length) return []
  const rows = result.value.scores.rows as any[]
  const normals = rows.filter(row => !pcaOutlierIds.value.has(row.SampleID))
  const outliers = rows.filter(row => pcaOutlierIds.value.has(row.SampleID))
  const traces: any[] = []
  if (normals.length) {
    traces.push({
      x: normals.map(row => row.PC1),
      y: normals.map(row => row.PC2),
      text: normals.map(row => row.SampleID),
      type: 'scatter',
      mode: 'markers+text',
      textposition: 'top center',
      name: t('Normal'),
      marker: { size: 10, color: appearance.primaryColor },
    })
  }
  if (outliers.length) {
    traces.push({
      x: outliers.map(row => row.PC1),
      y: outliers.map(row => row.PC2),
      text: outliers.map(row => row.SampleID),
      type: 'scatter',
      mode: 'markers+text',
      textposition: 'top center',
      name: t('Outlier'),
      marker: { size: 12, color: '#e63946', symbol: 'diamond' },
    })
  }
  return traces
})

const pca3dFigure = computed(() => {
  if (props.resultKey !== 'pca' || !result.value?.scores?.rows?.length) return []
  const rows = result.value.scores.rows as any[]
  if (!result.value.scores.columns.includes('PC3')) return []
  return [
    {
      x: rows.map(row => row.PC1),
      y: rows.map(row => row.PC2),
      z: rows.map(row => row.PC3),
      text: rows.map(row => row.SampleID),
      type: 'scatter3d',
      mode: 'markers+text',
      textposition: 'top center',
      marker: { size: 5, color: appearance.primaryColor },
    },
  ]
})

const parafacEmissionFigure = computed(() => {
  if (props.resultKey !== 'parafac' || !result.value?.emission_loadings?.rows?.length) return []
  const rows = result.value.emission_loadings.rows as any[]
  const columns = result.value.emission_loadings.columns.filter((column: string) => column !== 'Emission')
  return columns.map((column: string) => ({
    x: rows.map((row) => row.Emission),
    y: rows.map((row) => row[column]),
    type: 'scatter',
    mode: 'lines',
    name: column,
  }))
})

const parafacExcitationFigure = computed(() => {
  if (props.resultKey !== 'parafac' || !result.value?.excitation_loadings?.rows?.length) return []
  const rows = result.value.excitation_loadings.rows as any[]
  const columns = result.value.excitation_loadings.columns.filter((column: string) => column !== 'Excitation')
  return columns.map((column: string) => ({
    x: rows.map((row) => row.Excitation),
    y: rows.map((row) => row[column]),
    type: 'scatter',
    mode: 'lines',
    name: column,
  }))
})

const pcaDiagFigure = computed(() => {
  if (props.resultKey !== 'pca' || !result.value?.outliers?.rows?.length) return []
  const rows = result.value.outliers.rows as any[]
  const outliers = rows.filter((r: any) => r.Is_Outlier)
  const normals = rows.filter((r: any) => !r.Is_Outlier)
  const traces: any[] = []
  if (normals.length) {
    traces.push({
      x: normals.map((r: any) => r.Hotelling_T2),
      y: normals.map((r: any) => r.Q_Residual),
      text: normals.map((r: any) => r.SampleID),
      type: 'scatter',
      mode: 'markers',
      name: t('Normal'),
      marker: { size: 7, color: appearance.primaryColor },
    })
  }
  if (outliers.length) {
    traces.push({
      x: outliers.map((r: any) => r.Hotelling_T2),
      y: outliers.map((r: any) => r.Q_Residual),
      text: outliers.map((r: any) => r.SampleID),
      type: 'scatter',
      mode: 'markers+text',
      textposition: 'top center',
      name: t('Outlier'),
      marker: { size: 10, color: '#e63946', symbol: 'diamond' },
    })
  }
  return traces
})

const pcaScreeFigure = computed(() => {
  if (props.resultKey !== 'pca' || !result.value?.scree?.component?.length) return []
  return [
    {
      x: result.value.scree.component,
      y: result.value.scree.eigenvalue,
      type: 'bar',
      name: 'Eigenvalue',
    },
    {
      x: result.value.scree.component,
      y: result.value.scree.cumulative_explained_variance,
      type: 'scatter',
      mode: 'lines+markers',
      yaxis: 'y2',
      name: 'Cumulative variance',
    },
  ]
})

const parafacScoreFigure = computed(() => {
  if (props.resultKey !== 'parafac' || !result.value?.sample_scores?.rows?.length) return []
  const rows = result.value.sample_scores.rows as any[]
  const componentColumns = result.value.sample_scores.columns.filter((column: string) => column !== 'SampleID')
  const first = componentColumns[0]
  const second = componentColumns[1] || componentColumns[0]
  return [
    {
      x: rows.map((row) => row[first]),
      y: rows.map((row) => row[second]),
      text: rows.map((row) => row.SampleID),
      type: 'scatter',
      mode: 'markers+text',
      textposition: 'top center',
    },
  ]
})

const parafacReconstructionFigure = computed(() => {
  if (props.resultKey !== 'parafac' || !parafacReconstruction.value?.reconstructed_mean) return []
  const reconstructed = parafacReconstruction.value.reconstructed_mean
  return [
    {
      z: reconstructed.z,
      x: reconstructed.ex,
      y: reconstructed.em,
      type: 'surface',
      colorscale: appearance.colorScale,
      showscale: true,
    },
  ]
})

const reconstructionOptions = computed(() => {
  const options = [{ label: t('Mean reconstruction'), value: 'mean' }]
  const count = parafacReconstruction.value?.component_reconstructed?.length || 0
  for (let index = 0; index < count; index += 1) {
    options.push({ label: t('Component {index}', { index: index + 1 }), value: `component-${index + 1}` })
  }
  return options
})

const activeReconstructionFigure = computed(() => {
  if (!parafacReconstruction.value) return []
  if (selectedReconstructionKey.value === 'mean') return parafacReconstructionFigure.value
  const index = Number(selectedReconstructionKey.value.replace('component-', '')) - 1
  return parafacComponentReconstructionFigures.value[index]?.data || []
})

const activeReconstructionTitle = computed(() => {
  if (selectedReconstructionKey.value === 'mean') return t('PARAFAC Mean Three-Dimensional Reconstruction (All Components)')
  const index = Number(selectedReconstructionKey.value.replace('component-', ''))
  return t('PARAFAC Component {index} Three-Dimensional Reconstruction', { index })
})

const parafacComponentReconstructionFigures = computed(() => {
  if (props.resultKey !== 'parafac' || !parafacReconstruction.value?.component_reconstructed?.length) return []
  return parafacReconstruction.value.component_reconstructed.map((frame: any, index: number) => ({
    title: t('PARAFAC Component {index} Three-Dimensional Reconstruction', { index: index + 1 }),
    data: [
      {
        z: frame.z,
        x: frame.ex,
        y: frame.em,
        type: 'surface',
        colorscale: appearance.colorScale,
        showscale: true,
      },
    ],
  }))
})

const splitHalfFigure = computed(() => {
  if (props.resultKey !== 'parafac' || !result.value?.split_half_scores?.length) return []
  const xLabels = result.value.split_half_scores.map((_: unknown, index: number) => `Repeat ${index + 1}`)
  const traces: any[] = [
    {
      x: xLabels,
      y: result.value.split_half_scores,
      type: 'bar',
      name: 'Mean TCC',
    },
  ]
  if (result.value?.split_half_tcc_em?.length) {
    traces.push({
      x: xLabels,
      y: result.value.split_half_tcc_em,
      type: 'scatter',
      mode: 'lines+markers',
      name: 'TCC Em',
      line: { dash: 'dash' },
    })
  }
  if (result.value?.split_half_tcc_ex?.length) {
    traces.push({
      x: xLabels,
      y: result.value.split_half_tcc_ex,
      type: 'scatter',
      mode: 'lines+markers',
      name: 'TCC Ex',
      line: { dash: 'dot' },
    })
  }
  return traces
})

const componentSimilarityFigure = computed(() => {
  if (props.resultKey !== 'parafac' || !result.value?.component_similarity?.rows?.length) return []
  const rows = result.value.component_similarity.rows as any[]
  const columns = result.value.component_similarity.columns as string[]
  return [
    {
      z: rows.map((row: any) => columns.map((col: string) => row[col])),
      x: columns,
      y: columns,
      type: 'heatmap',
      colorscale: [[0, '#f7fbff'], [0.5, '#6baed6'], [1, '#08306b']],
      zmin: 0,
      zmax: 1,
      text: rows.map((row: any) => columns.map((col: string) => (typeof row[col] === 'number' ? row[col].toFixed(3) : ''))),
      texttemplate: '%{text}',
      hoverinfo: 'z',
    },
  ]
})

const sampleDiagFigure = computed(() => {
  if (props.resultKey !== 'parafac' || !result.value?.sample_diagnostics?.rows?.length) return []
  const rows = result.value.sample_diagnostics.rows as any[]
  const outliers = rows.filter((r: any) => r.Is_Outlier)
  const normals = rows.filter((r: any) => !r.Is_Outlier)
  const traces: any[] = []
  if (normals.length) {
    traces.push({
      x: normals.map((r: any) => r.Leverage),
      y: normals.map((r: any) => r.SampleRMSE),
      text: normals.map((r: any) => r.SampleID),
      type: 'scatter',
      mode: 'markers+text',
      textposition: 'top center',
      name: t('Normal'),
      marker: { size: 8, color: appearance.primaryColor },
    })
  }
  if (outliers.length) {
    traces.push({
      x: outliers.map((r: any) => r.Leverage),
      y: outliers.map((r: any) => r.SampleRMSE),
      text: outliers.map((r: any) => r.SampleID),
      type: 'scatter',
      mode: 'markers+text',
      textposition: 'top center',
      name: t('Outlier'),
      marker: { size: 10, color: '#e63946', symbol: 'diamond' },
    })
  }
  return traces
})

const statsCorrelationFigure = computed(() => {
  if (props.resultKey !== 'statistics' || !result.value?.correlation?.rows?.length) return []
  const rows = result.value.correlation.rows as any[]
  const columns = result.value.correlation.columns.filter((column: string) => column !== 'Variable')
  return [
    {
      z: rows.map((row) => columns.map((column: string) => row[column])),
      x: columns,
      y: rows.map((row) => row.Variable),
      type: 'heatmap',
      colorscale: appearance.colorScale,
      zmid: 0,
    },
  ]
})

const hcaMatrixFigure = computed(() => {
  if (props.resultKey !== 'statistics' || !result.value?.hca?.matrix?.length) return []
  const rows = result.value.hca.matrix as number[][]
  const labels = result.value.hca.labels || rows.map((_: unknown, index: number) => `Sample ${index + 1}`)
  const columnLabels = result.value.hca.column_labels?.length
    ? result.value.hca.column_labels
    : rows[0]?.map((_: unknown, index: number) => `Variable ${index + 1}`) || []
  return [
    {
      z: rows,
      x: columnLabels,
      y: labels,
      type: 'heatmap',
      colorscale: appearance.colorScale,
    },
  ]
})

const hcaLinkageFigure = computed(() => {
  if (props.resultKey !== 'statistics' || !result.value?.hca?.linkage?.length) return []
  return [
    {
      x: result.value.hca.linkage.map((_: unknown, index: number) => index + 1),
      y: result.value.hca.linkage.map((row: number[]) => row[2]),
      type: 'scatter',
      mode: 'lines+markers',
      name: 'Linkage distance',
    },
  ]
})

const hcaDendrogramFigure = computed(() => {
  if (props.resultKey !== 'statistics' || !result.value?.hca?.dendrogram?.traces?.length) return []
  return result.value.hca.dendrogram.traces
})

const batchTable = computed(() => (props.resultKey === 'batch' ? result.value?.table || null : null))
const batchRows = computed(() => batchTable.value?.rows || [])
const batchColumns = computed(() => batchTable.value?.columns || Object.keys(batchRows.value[0] || {}))
const batchError = ref('')

async function reloadBatchTable() {
  if (props.resultKey !== 'batch') return
  batchError.value = ''
  try {
    const fetched = await fetchCurrentBatch({ scope_region: scopeRegion.value })
    analysis.results.batch = { ...(fetched as Record<string, unknown>) }
  } catch (error: any) {
    analysis.results.batch = null
    batchError.value = error?.response?.data?.detail || error?.message || t('Failed to load feature table.')
  }
}

watch(
  () => [props.resultKey, scopeRegion.value, result.value?.reconstruction_ready],
  ([resultKey]) => {
    if (resultKey !== 'parafac') return
    parafacReconstruction.value = null
    reconstructionError.value = ''
    selectedReconstructionKey.value = 'mean'
  },
)

watch(
  () => [props.resultKey, scopeRegion.value],
  ([resultKey]) => {
    if (resultKey === 'batch') {
      batchError.value = ''
    }
  },
)

watch(
  () => job.value?.status,
  async (status) => {
    if (props.resultKey !== 'batch' || status !== 'completed') return
    try {
      await reloadBatchTable()
    } catch {
      // keep current payload; the error alert below surfaces fetch failures
    }
  },
)
</script>

<template>
  <div class="work-panel">
    <div class="panel-title">{{ title }}</div>
    <div class="control-bar">
      <ParamField :label="t('Analysis region')" :tip="t('Choose whether the current analysis operates on the full EEM or the ROI-derived region.')">
        <el-segmented v-model="scopeRegion" :options="scopeOptions" />
      </ParamField>
      <slot name="controls" :payload="payload" />
      <el-button type="primary" @click="runAnalysis">{{ t('Run') }}</el-button>
      <el-button v-if="aiBlockId" plain @click="addToAiContext">{{ t('Add to AI Context') }}</el-button>
      <el-button
        v-if="props.exportPath"
        type="success"
        class="download-action-button"
        @click="openDownload(`${props.exportPath}?scope_region=${scopeRegion}`)"
      >
        {{ t('Download Export') }}
      </el-button>
    </div>
    <el-alert
      v-for="tip in props.parameterHelp || []"
      :key="tip"
      :title="tip"
      type="info"
      :closable="false"
      show-icon
      class="info-tip"
    />
    <el-progress
      v-if="job"
      :percentage="Math.round((Number(job.progress || 0)) * 100)"
      :indeterminate="running && Number(job.progress || 0) < 1"
      class="progress-block"
    />
    <p v-if="job?.message" class="field-help">{{ job.message }}</p>

    <template v-if="props.resultKey === 'batch'">
      <el-alert v-if="batchError" :title="batchError" type="error" :closable="false" show-icon class="info-tip" />
      <el-alert
        v-if="batchTable && batchRows.length"
        :title="t('Feature table ready: {rows} row(s), {columns} column(s).', { rows: batchRows.length, columns: batchColumns.length })"
        type="success"
        :closable="false"
        show-icon
        class="info-tip"
      />
      <DataTable v-if="batchRows.length" :rows="batchRows" :columns="batchColumns" />
      <el-alert v-else :title="t('No feature rows are currently available for the selected region.')" type="warning" :closable="false" show-icon />
      <p class="result-caption">{{ t('Table. Batch-derived fluorescence descriptors including indices, peak intensities, and fluorescence regional integration metrics.') }}</p>
    </template>

    <template v-else-if="props.resultKey === 'statistics' && result">
      <div class="plot-grid">
        <div v-if="statsCorrelationFigure.length">
          <PlotFigure
            :data="statsCorrelationFigure"
            :layout="{ title: t('Feature Correlation Matrix for Batch-Derived EEM Descriptors') }"
            :height="440"
          />
          <p class="result-caption">{{ t('Figure. Pairwise correlation structure among batch-derived fluorescence descriptors used for downstream interpretation.') }}</p>
        </div>
        <div v-if="hcaMatrixFigure.length">
          <PlotFigure
            :data="hcaMatrixFigure"
            :layout="{ title: result.hca.mode === 'feature' ? t('Feature-Based HCA Input Matrix') : t('Spectral HCA Input Matrix') }"
            :height="440"
          />
          <p class="result-caption">{{ t('Figure. Input matrix used for hierarchical clustering analysis under the selected HCA mode.') }}</p>
        </div>
        <div v-if="hcaLinkageFigure.length">
          <PlotFigure
            :data="hcaLinkageFigure"
            :layout="{ title: t('Hierarchical Clustering Linkage Distance Profile'), xaxis: { title: t('Merge step') }, yaxis: { title: t('Linkage distance') } }"
            :height="360"
          />
          <p class="result-caption">{{ t('Figure. Linkage distance profile across clustering merge steps for the selected HCA model.') }}</p>
        </div>
        <div v-if="hcaDendrogramFigure.length">
          <PlotFigure
            :data="hcaDendrogramFigure"
            :layout="{ title: t('Hierarchical Clustering Dendrogram'), xaxis: { title: t('Sample'), tickvals: result.hca.dendrogram.tickvals, ticktext: result.hca.dendrogram.ticktext, tickangle: -30 }, yaxis: { title: t('Linkage distance') } }"
            :height="420"
          />
          <p class="result-caption">{{ t('Figure. HCA dendrogram showing sample merges under the selected distance and linkage settings.') }}</p>
        </div>
      </div>
      <DataTable v-if="result.correlation?.rows?.length" :rows="result.correlation.rows" :columns="result.correlation.columns" />
      <p v-if="result.correlation?.rows?.length" class="result-caption">{{ t('Table. Correlation matrix of fluorescence variables and optional latent component scores.') }}</p>
      <el-descriptions v-if="result.hca" :column="2" border class="result-table">
        <el-descriptions-item :label="t('HCA mode')">{{ t(String(result.hca.mode || '')) }}</el-descriptions-item>
        <el-descriptions-item :label="t('Linkage')">{{ t(String(result.hca.method || '')) }}</el-descriptions-item>
        <el-descriptions-item :label="t('Distance')">{{ t(String(result.hca.metric || '')) }}</el-descriptions-item>
        <el-descriptions-item :label="t('Feature scaling')">{{ t(String(result.hca.scaling || 'none')) }}</el-descriptions-item>
        <el-descriptions-item :label="t('Samples')">{{ result.hca.labels?.length || 0 }}</el-descriptions-item>
      </el-descriptions>
    </template>

    <template v-else-if="props.resultKey === 'pca' && result">
      <div class="plot-grid">
        <div v-if="pcaScoresFigure.length">
          <PlotFigure :data="pcaScoresFigure" :layout="{ title: t('Principal Component Scores Plot (PC1 vs PC2)'), xaxis: { title: t('PC1') }, yaxis: { title: t('PC2') } }" :height="360" />
          <p class="result-caption">{{ t('Figure. Two-dimensional PCA score plot with sample identifiers.') }}</p>
        </div>
        <div v-if="pca3dFigure.length">
          <PlotFigure :data="pca3dFigure" :layout="{ title: t('Three-Dimensional Principal Component Scores Plot') }" :height="360" />
          <p class="result-caption">{{ t('Figure. Three-dimensional PCA score plot for the first three retained principal components.') }}</p>
        </div>
        <div v-if="pcaScreeFigure.length">
          <PlotFigure
            :data="pcaScreeFigure"
            :layout="{ title: t('Scree Plot and Cumulative Explained Variance'), xaxis: { title: t('Component') }, yaxis: { title: t('Eigenvalue') }, yaxis2: { overlaying: 'y', side: 'right', title: t('Cumulative variance') } }"
            :height="360"
          />
          <p class="result-caption">{{ t('Figure. Scree plot and cumulative explained variance profile for PCA model selection.') }}</p>
        </div>
      </div>
      <DataTable v-if="result.scores?.rows?.length" :rows="result.scores.rows" :columns="result.scores.columns" />
      <p v-if="result.scores?.rows?.length" class="result-caption">{{ t('Table. PCA score coordinates for each analyzed sample.') }}</p>
      <div v-if="pcaDiagFigure.length" class="plot-grid">
        <PlotFigure :data="pcaDiagFigure" :layout="{ title: t('PCA Outlier Diagnostic (Hotelling T² vs Q Residual)'), xaxis: { title: t('Hotelling T²') }, yaxis: { title: t('Q Residual') } }" :height="360" />
        <p class="result-caption">{{ t('Figure. Hotelling T² vs Q residual diagnostic scatter plot for PCA-based outlier identification.') }}</p>
      </div>
      <DataTable v-if="result.outliers?.rows?.length" :rows="result.outliers.rows" :columns="result.outliers.columns" />
      <p v-if="result.outliers?.rows?.length" class="result-caption">{{ t('Table. Outlier diagnostics based on Hotelling T² and Q residuals.') }}</p>
      <div class="plot-grid">
        <PlotFigure
          v-for="(loading, index) in result.loadings || []"
          :key="`loading-${index}`"
          :data="[{ z: loading.z, x: loading.ex, y: loading.em, type: 'contour', colorscale: appearance.colorScale, contours: { coloring: 'heatmap' } }]"
          :layout="{ title: t('Principal Component {index} Loading Map', { index: index + 1 }) }"
          :height="320"
        />
      </div>
      <p v-if="result.loadings?.length" class="result-caption">{{ t('Figure. PCA loading maps describing wavelength-space contributions to each retained principal component.') }}</p>
    </template>

    <template v-else-if="props.resultKey === 'parafac' && result">
      <el-descriptions :column="2" border class="result-table">
        <el-descriptions-item :label="t('Rank')">{{ result.rank }}</el-descriptions-item>
        <el-descriptions-item v-if="result.auto_rank_mode" :label="t('Rank selection')">{{ t('Auto (CORCONDIA scan)') }}</el-descriptions-item>
        <el-descriptions-item v-if="result.auto_rank_corcondia_threshold_pct != null && result.auto_rank_corcondia_threshold_pct !== ''" :label="t('CORCONDIA threshold (%)')">{{ result.auto_rank_corcondia_threshold_pct }}</el-descriptions-item>
        <el-descriptions-item :label="t('R² (uncentered)')">{{ result.r2 }}</el-descriptions-item>
        <el-descriptions-item :label="t('R² (centered)')">{{ result.r2_centered }}</el-descriptions-item>
        <el-descriptions-item :label="t('Core consistency')">{{ result.corcondia }}</el-descriptions-item>
        <el-descriptions-item :label="t('Residual norm')">{{ result.residual_norm }}</el-descriptions-item>
        <el-descriptions-item :label="t('Split-half TCC')">{{ result.split_half_consistency }}</el-descriptions-item>
      </el-descriptions>
      <el-alert v-if="result.corcondia_note" :title="result.corcondia_note" type="info" :closable="false" show-icon class="info-tip" />
      <el-alert v-if="result.auto_rank_selection_note" :title="String(result.auto_rank_selection_note)" type="success" :closable="false" show-icon class="info-tip" />
      <el-alert v-if="result.r2_note" :title="result.r2_note" type="info" :closable="false" show-icon class="info-tip" />
      <DataTable v-if="result.auto_rank_scan?.rows?.length" :rows="result.auto_rank_scan.rows" :columns="result.auto_rank_scan.columns" />
      <p v-if="result.auto_rank_scan?.rows?.length" class="result-caption">{{ t('Table. CORCONDIA scan used for automatic rank selection (quick fits; final model uses full random starts below).') }}</p>
      <div class="plot-grid">
        <div v-if="parafacScoreFigure.length">
          <PlotFigure :data="parafacScoreFigure" :layout="{ title: t('PARAFAC Sample Score Distribution') }" :height="360" />
          <p class="result-caption">{{ t('Figure. Sample score distribution across the first resolved PARAFAC components.') }}</p>
        </div>
        <div v-if="result.reconstruction_ready && !parafacReconstruction && !reconstructionLoading" class="reconstruction-load-block">
          <el-button type="primary" plain @click="loadParafacReconstruction">{{ t('Load 3D Reconstruction Viewer') }}</el-button>
          <p class="field-help">{{ t('Three-dimensional PARAFAC reconstruction surfaces are loaded on demand to keep result rendering responsive.') }}</p>
        </div>
        <div v-if="reconstructionLoading" class="reconstruction-load-block">
          <el-progress :indeterminate="true" />
          <p class="field-help">{{ t('Loading PARAFAC three-dimensional reconstructions...') }}</p>
        </div>
        <el-alert v-if="reconstructionError" :title="reconstructionError" type="error" :closable="false" show-icon />
        <div v-if="parafacReconstruction" class="result-block">
          <ParamField :label="t('3D reconstruction target')" :tip="t('Switch between the mean reconstruction and each resolved PARAFAC component without affecting the rest of the result layout.')">
            <el-select v-model="selectedReconstructionKey">
              <el-option v-for="option in reconstructionOptions" :key="option.value" :label="option.label" :value="option.value" />
            </el-select>
          </ParamField>
          <PlotFigure v-if="activeReconstructionFigure.length" :data="activeReconstructionFigure" :layout="{ title: activeReconstructionTitle }" :height="540" />
          <p v-if="activeReconstructionFigure.length" class="result-caption">
            {{ t('Figure. Three-dimensional reconstruction viewer for the selected PARAFAC target.') }}
          </p>
        </div>
        <div v-if="splitHalfFigure.length">
          <PlotFigure :data="splitHalfFigure" :layout="{ title: t('Split-Half TCC Across Validation Repeats (Murphy et al. 2013)'), yaxis: { title: t('Tucker Congruence Coefficient'), range: [0, 1.05] }, shapes: [{ type: 'line', x0: 0, x1: 1, xref: 'paper', y0: 0.95, y1: 0.95, line: { color: '#e63946', width: 2, dash: 'dash' } }], annotations: [{ x: 1, xref: 'paper', y: 0.95, yanchor: 'bottom', text: 'TCC = 0.95', showarrow: false, font: { color: '#e63946', size: 11 } }] }" :height="360" />
          <p class="result-caption">{{ t('Figure. Split-half Tucker Congruence Coefficients (TCC) for emission and excitation modes across repeated PARAFAC validation runs.') }}</p>
        </div>
      </div>
      <DataTable v-if="result.sample_scores?.rows?.length" :rows="result.sample_scores.rows" :columns="result.sample_scores.columns" />
      <p v-if="result.sample_scores?.rows?.length" class="result-caption">{{ t('Table. PARAFAC sample scores for each resolved fluorescent component.') }}</p>
      <div v-if="sampleDiagFigure.length" class="plot-grid">
        <PlotFigure :data="sampleDiagFigure" :layout="{ title: t('PARAFAC Sample Leverage vs Residual (Murphy et al. 2013)'), xaxis: { title: t('Leverage') }, yaxis: { title: t('Sample RMSE') } }" :height="360" />
        <p class="result-caption">{{ t('Figure. Leverage–residual diagnostic scatter plot for PARAFAC sample outlier screening.') }}</p>
      </div>
      <DataTable v-if="result.sample_diagnostics?.rows?.length" :rows="result.sample_diagnostics.rows" :columns="result.sample_diagnostics.columns" />
      <p v-if="result.sample_diagnostics?.rows?.length" class="result-caption">{{ t('Table. Per-sample leverage and residual diagnostics for PARAFAC outlier screening (Murphy et al. 2013).') }}</p>
      <DataTable v-if="result.validation_summary?.rows?.length" :rows="result.validation_summary.rows" :columns="result.validation_summary.columns" />
      <p v-if="result.validation_summary?.rows?.length" class="result-caption">{{ t('Table. PARAFAC validation summary including observed-entry R², core consistency, split-half TCC, and common support coverage.') }}</p>
      <DataTable v-if="result.random_start_summary?.rows?.length" :rows="result.random_start_summary.rows" :columns="result.random_start_summary.columns" />
      <p v-if="result.random_start_summary?.rows?.length" class="result-caption">{{ t('Table. Random-start convergence diagnostics for the fitted PARAFAC model.') }}</p>
      <div class="plot-grid">
        <div v-if="parafacEmissionFigure.length">
          <PlotFigure :data="parafacEmissionFigure" :layout="{ title: t('PARAFAC Emission Loading Profiles'), xaxis: { title: t('Emission (nm)') }, yaxis: { title: t('Loading') } }" :height="320" />
          <p class="result-caption">{{ t('Figure. Emission-mode loading profiles for resolved PARAFAC components.') }}</p>
        </div>
        <div v-if="parafacExcitationFigure.length">
          <PlotFigure :data="parafacExcitationFigure" :layout="{ title: t('PARAFAC Excitation Loading Profiles'), xaxis: { title: t('Excitation (nm)') }, yaxis: { title: t('Loading') } }" :height="320" />
          <p class="result-caption">{{ t('Figure. Excitation-mode loading profiles for resolved PARAFAC components.') }}</p>
        </div>
      </div>
      <DataTable v-if="result.component_peaks?.rows?.length" :rows="result.component_peaks.rows" :columns="result.component_peaks.columns" />
      <p v-if="result.component_peaks?.rows?.length" class="result-caption">{{ t('Table. Peak positions and loading maxima for each resolved PARAFAC component.') }}</p>
      <DataTable v-if="result.identifications?.rows?.length" :rows="result.identifications.rows" :columns="result.identifications.columns" />
      <p v-if="result.identifications?.rows?.length" class="result-caption">{{ t('Table. Tentative identity assignments for each resolved PARAFAC component.') }}</p>
      <div v-if="componentSimilarityFigure.length" class="plot-grid">
        <PlotFigure :data="componentSimilarityFigure" :layout="{ title: t('PARAFAC Component TCC Similarity Matrix'), xaxis: { title: '' }, yaxis: { title: '', autorange: 'reversed' } }" :height="360" />
        <p class="result-caption">{{ t('Figure. Tucker Congruence Coefficient similarity heatmap among resolved PARAFAC components.') }}</p>
      </div>
      <DataTable v-if="result.component_similarity?.rows?.length" :rows="result.component_similarity.rows" :columns="result.component_similarity.columns" />
      <p v-if="result.component_similarity?.rows?.length" class="result-caption">{{ t('Table. Pairwise TCC similarity matrix among resolved PARAFAC components.') }}</p>
    </template>

    <template v-else-if="props.resultKey === 'ml' && result">
      <el-result icon="success" :title="t('ML export ready')" :sub-title="t('The export package is available for download.')" />
      <el-button
        v-if="job?.job_id"
        type="success"
        size="large"
        class="download-action-button prominent-download-button"
        @click="openDownload(`/export/download/${job.job_id}`)"
      >
        {{ t('Download ML Package') }}
      </el-button>
    </template>

    <el-alert v-if="job?.status === 'failed'" :title="job.error || job.message || t('Analysis failed.')" type="error" :closable="false" show-icon />
  </div>
</template>
