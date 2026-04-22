<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import DataTable from './DataTable.vue'
import ParamField from './ParamField.vue'
import PlotFigure from './PlotFigure.vue'
import { fetchDatasetCompare, fetchDatasetView } from '../api'
import { useI18n } from '../i18n'
import { useAppearanceStore } from '../stores/appearance'
import { useChatStore } from '../stores/chat'
import { useVisualizationStore } from '../stores/visualization'
import { useWorkspaceStore } from '../stores/workspace'

const workspace = useWorkspaceStore()
const appearance = useAppearanceStore()
const chat = useChatStore()
const visualization = useVisualizationStore()
const { t } = useI18n()
const mode = computed({
  get: () => visualization.mode,
  set: (value: 'single' | 'dual' | 'multi') => { visualization.mode = value },
})
const scopeRegion = computed({
  get: () => visualization.scopeRegion,
  set: (value: 'full' | 'roi') => { visualization.scopeRegion = value },
})
const selectedSamples = computed({
  get: () => visualization.selectedSamples,
  set: (value: string[]) => { visualization.selectedSamples = value },
})
const visualizationActivated = computed({
  get: () => visualization.visualizationActivated,
  set: (value: boolean) => { visualization.visualizationActivated = value },
})
const includeSfs = computed({
  get: () => visualization.includeSfs,
  set: (value: boolean) => { visualization.includeSfs = value },
})
const showRelativeDifference = computed({
  get: () => visualization.showRelativeDifference,
  set: (value: boolean) => { visualization.showRelativeDifference = value },
})
const deltaLambda = computed({
  get: () => visualization.deltaLambda,
  set: (value: number) => { visualization.deltaLambda = value },
})
const loading = ref(false)
const progress = ref(0)
const tableRows = ref<Record<string, unknown>[]>([])
const heatmaps = ref<any[]>([])
const extraHeatmaps = ref<Array<{ title: string; figure: any[] }>>([])
const sfsFigure = ref<any[]>([])
const currentTitle = ref('Visualization')
const subplotTitles = ref<string[]>([])

const sampleOptions = computed(() => workspace.datasets.map(item => item.sample_id))
const scopeOptions = computed(() => [
  { label: t('Full'), value: 'full' },
  { label: t('ROI'), value: 'roi' },
])
const effectiveScope = computed<'full' | 'roi'>(() => {
  return workspace.workspace?.processing?.roi_enabled ? scopeRegion.value : 'full'
})
const selectedSingle = computed({
  get: () => selectedSamples.value[0] || sampleOptions.value[0] || '',
  set: (value: string) => {
    selectedSamples.value = value ? [value] : []
  },
})

function formatCell(_row: Record<string, unknown>, _column: unknown, value: unknown) {
  return typeof value === 'number' ? value.toFixed(2) : value
}

function contourFromHeatmap(heatmap: any, title: string) {
  return [
    {
      z: heatmap.z,
      x: heatmap.ex,
      y: heatmap.em,
      type: 'contour',
      colorscale: appearance.colorScale,
      colorbar: { title: 'Intensity' },
      contours: { coloring: 'heatmap' },
      name: title,
    },
  ]
}

function lineFigure(rows: any[], xKey: string, yKey: string, nameKey: string) {
  return rows.map(item => ({
    x: item[xKey],
    y: item[yKey],
    type: 'scatter',
    mode: 'lines',
    name: item[nameKey],
  }))
}

function modeLabel(currentMode: 'single' | 'dual' | 'multi') {
  if (currentMode === 'single') return t('Single')
  if (currentMode === 'dual') return t('Dual')
  return t('Multi')
}

async function refreshPlot() {
  if (!visualizationActivated.value || workspace.loading) return
  if (!sampleOptions.value.length) return
  if (!selectedSamples.value.length) {
    selectedSamples.value = [sampleOptions.value[0]]
  }
  if (mode.value === 'single' && selectedSamples.value.length > 1) {
    selectedSamples.value = [selectedSamples.value[0]]
    await nextTick()
  }
  if (mode.value === 'dual' && selectedSamples.value.length > 2) {
    selectedSamples.value = selectedSamples.value.slice(0, 2)
    await nextTick()
  }
  loading.value = true
  progress.value = 15
  heatmaps.value = []
  extraHeatmaps.value = []
  sfsFigure.value = []
  subplotTitles.value = []
  try {
    if (mode.value === 'single') {
      const data = await fetchDatasetView({
        sample_id: selectedSamples.value[0],
        scope_region: effectiveScope.value,
        include_sfs: includeSfs.value,
        delta_lambda: deltaLambda.value,
      })
      progress.value = 70
      currentTitle.value = workspace.workspace?.processing?.roi_enabled || scopeRegion.value === 'full'
        ? `${data.sample_id} | ${effectiveScope.value === 'roi' ? t('ROI') : t('Full')}`
        : `${data.sample_id} | ${t('Full')} (ROI disabled)`
      tableRows.value = [data.features]
      heatmaps.value = contourFromHeatmap(data.heatmap, currentTitle.value)
      subplotTitles.value = [data.sample_id]
      if (includeSfs.value && data.sfs?.rows?.length) {
        sfsFigure.value = [
          {
            x: data.sfs.rows.map((row: any) => row.Excitation),
            y: data.sfs.rows.map((row: any) => row.Intensity),
            type: 'scatter',
            mode: 'lines',
            name: data.sample_id,
          },
        ]
      }
    } else {
      const compare = await fetchDatasetCompare({
        sample_ids: selectedSamples.value.join(','),
        scope_region: effectiveScope.value,
        include_sfs: includeSfs.value,
        delta_lambda: deltaLambda.value,
      })
      progress.value = 70
      currentTitle.value = workspace.workspace?.processing?.roi_enabled || scopeRegion.value === 'full'
        ? `${modeLabel(mode.value)} comparison | ${effectiveScope.value === 'roi' ? t('ROI') : t('Full')}`
        : `${modeLabel(mode.value)} comparison | ${t('Full')} (ROI disabled)`
      tableRows.value = compare.feature_table.rows
      subplotTitles.value = compare.samples.map((item: any) => item.sample_id)
      heatmaps.value = compare.samples.flatMap((item: any, index: number) => [
        {
          z: item.heatmap.z,
          x: item.heatmap.ex,
          y: item.heatmap.em,
          type: 'contour',
          colorscale: appearance.colorScale,
          colorbar: { title: index === 0 ? 'Intensity' : '' },
          showscale: index === 0,
          contours: { coloring: 'heatmap' },
          name: item.sample_id,
          xaxis: `x${index + 1}`,
          yaxis: `y${index + 1}`,
        },
      ])
      extraHeatmaps.value = []
      if (compare.difference) {
        extraHeatmaps.value.push({ title: t('Dual-Sample Absolute Difference Map'), figure: contourFromHeatmap(compare.difference, t('Absolute Difference')) })
      }
      if (showRelativeDifference.value && compare.relative_difference) {
        extraHeatmaps.value.push({ title: t('Dual-Sample Relative Difference Map'), figure: contourFromHeatmap(compare.relative_difference, t('Relative Difference')) })
      }
      if (includeSfs.value && compare.samples.every((item: any) => item.sfs?.rows?.length)) {
        sfsFigure.value = compare.samples.map((item: any) => ({
          x: item.sfs.rows.map((row: any) => row.Excitation),
          y: item.sfs.rows.map((row: any) => row.Intensity),
          type: 'scatter',
          mode: 'lines',
          name: item.sample_id,
        }))
      }
    }
    progress.value = 100
  } catch (err: any) {
    const msg = err?.response?.data?.detail || err?.message || String(err)
    ElMessage.error(typeof msg === 'string' ? msg : 'Visualization request failed.')
  } finally {
    loading.value = false
    window.setTimeout(() => {
      progress.value = 0
    }, 300)
  }
}

function startVisualization() {
  visualizationActivated.value = true
  refreshPlot()
}

function addVisualizationToAiContext() {
  if (!selectedSamples.value.length) return
  const sampleIds = [...selectedSamples.value]
  const blockId = `visualization:${mode.value}:${effectiveScope.value}:${sampleIds.join(',')}`
  chat.upsertTransientContextBlock({
    block_id: blockId,
    block_type: 'analysis_result',
    source_module: t('Visualization'),
    title: `${t('Visualization')} (${modeLabel(mode.value)}, ${effectiveScope.value === 'roi' ? t('ROI') : t('Full')})`,
    scope_region: effectiveScope.value,
    summary_text: `${t('Visualization')} mode=${mode.value}, scope=${effectiveScope.value}, samples=${sampleIds.join(', ')}, synchronous_fluorescence=${includeSfs.value ? 'enabled' : 'disabled'}.`,
    table_excerpt: tableRows.value.slice(0, 8),
    table_columns: Object.keys(tableRows.value[0] || {}),
    figure_refs: [{ figure_mode: mode.value, has_sfs: includeSfs.value }],
    sample_ids: sampleIds,
  })
}

watch([mode, scopeRegion, selectedSamples, includeSfs, showRelativeDifference, deltaLambda], () => {
  if (visualizationActivated.value) {
    refreshPlot()
  }
}, { deep: true })
watch(() => workspace.datasets, () => {
  heatmaps.value = []
  extraHeatmaps.value = []
  sfsFigure.value = []
  tableRows.value = []
  subplotTitles.value = []
  if (visualizationActivated.value && workspace.datasets.length) {
    nextTick(() => refreshPlot())
  }
}, { deep: true })
</script>

<template>
  <div class="work-panel">
    <div class="panel-title">{{ t('Visualization') }}</div>
    <div class="control-bar">
      <ParamField :label="t('Display mode')" :tip="t('Choose single-sample viewing, dual-sample comparison, or multi-sample comparison.')">
        <el-radio-group v-model="mode">
          <el-radio-button label="single">{{ t('Single') }}</el-radio-button>
          <el-radio-button label="dual">{{ t('Dual') }}</el-radio-button>
          <el-radio-button label="multi">{{ t('Multi') }}</el-radio-button>
        </el-radio-group>
      </ParamField>
      <ParamField :label="t('Analysis region')" :tip="t('When ROI is disabled, selecting ROI will automatically fall back to the full EEM region.')">
        <el-segmented v-model="scopeRegion" :options="scopeOptions" />
      </ParamField>
      <ParamField :label="t('Samples')" :tip="t('Choose one sample for single mode, two samples for dual mode, or multiple samples for overlay comparison.')">
        <el-select v-if="mode === 'single'" v-model="selectedSingle" style="min-width: 320px">
          <el-option v-for="sample in sampleOptions" :key="sample" :label="sample" :value="sample" />
        </el-select>
        <el-select v-else v-model="selectedSamples" multiple style="min-width: 320px">
          <el-option v-for="sample in sampleOptions" :key="sample" :label="sample" :value="sample" />
        </el-select>
      </ParamField>
      <ParamField :label="t('Synchronous fluorescence')" :tip="t('Generate synchronous fluorescence traces from the selected EEMs.')">
        <el-switch v-model="includeSfs" :active-text="t('Enable')" />
      </ParamField>
      <ParamField :label="t('Delta lambda')" :tip="t('Delta lambda used for synchronous fluorescence extraction.')">
        <el-input-number v-model="deltaLambda" :min="10" :max="150" />
      </ParamField>
      <ParamField v-if="mode === 'dual'" :label="t('Relative difference map')" :tip="t('Show the dual-sample relative difference map in addition to the absolute difference map.')">
        <el-checkbox v-model="showRelativeDifference">{{ t('Display relative difference') }}</el-checkbox>
      </ParamField>
      <el-button type="primary" @click="startVisualization">{{ t('Start') }}</el-button>
      <el-button plain @click="addVisualizationToAiContext">{{ t('Add to AI Context') }}</el-button>
    </div>
    <el-progress v-if="progress > 0" :percentage="progress" :indeterminate="loading && progress < 100" class="progress-block" />
    <PlotFigure
      v-if="heatmaps.length"
      :data="heatmaps"
      :layout="{
        title: mode === 'single' ? t('Fluorescence Excitation-Emission Matrix') : t('Comparative Fluorescence Excitation-Emission Matrix Visualization'),
        grid: mode === 'single' ? undefined : { rows: 1, columns: Math.max(selectedSamples.length, 1), pattern: 'independent' },
        annotations: mode === 'single'
          ? undefined
          : subplotTitles.map((sampleId, index) => ({
              text: sampleId,
              x: (index + 0.5) / Math.max(subplotTitles.length, 1),
              y: 1.08,
              xref: 'paper',
              yref: 'paper',
              showarrow: false,
              font: { size: 13 },
            })),
      }"
      :height="mode === 'single' ? 520 : 460"
    />
    <p v-if="heatmaps.length" class="result-caption">{{ t('Figure. EEM visualization for the currently selected sample set and analysis region.') }}</p>
    <div v-if="extraHeatmaps.length" class="extra-grid">
      <div v-for="item in extraHeatmaps" :key="item.title">
        <PlotFigure :data="item.figure" :layout="{ title: item.title }" :height="360" />
        <p class="result-caption">{{ t('Figure. Difference-oriented visualization for dual-sample EEM comparison.') }}</p>
      </div>
    </div>
    <PlotFigure v-if="sfsFigure.length" :data="sfsFigure" :layout="{ title: t('Synchronous Fluorescence Overlay Curves'), xaxis: { title: t('Excitation (nm)') }, yaxis: { title: t('Intensity') } }" :height="360" />
    <p v-if="sfsFigure.length" class="result-caption">{{ t('Figure. Synchronous fluorescence overlay extracted from the selected EEM datasets.') }}</p>
    <DataTable :rows="tableRows" :columns="Object.keys(tableRows[0] || {})" empty-text="No feature comparison table is available yet." />
    <p v-if="tableRows.length" class="result-caption">{{ t('Table. Comparative feature summary for the currently visualized EEM samples.') }}</p>
  </div>
</template>
