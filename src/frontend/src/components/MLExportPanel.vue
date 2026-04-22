<script setup lang="ts">
import { computed, ref } from 'vue'
import DataTable from './DataTable.vue'
import ParamField from './ParamField.vue'
import { downloadUrl } from '../api'
import { useI18n } from '../i18n'
import { useAnalysisStore } from '../stores/analysis'
import { useScriptStore } from '../stores/script'

const analysis = useAnalysisStore()
const scriptStore = useScriptStore()
const { t } = useI18n()

const scopeRegion = ref<'full' | 'roi'>('full')
const taskType = ref('classification')
const packageType = ref('hybrid')
const includeBatch = ref(true)
const includePca = ref(false)
const includeParafac = ref(false)
const includeScript = ref(false)
const splitStrategy = ref('random')
const splitLabelColumn = ref('')
const splitGroupColumn = ref('')
const randomSeed = ref(42)
const includeTrainingTemplates = ref(true)

const result = computed(() => analysis.results.ml)
const job = computed(() => analysis.jobs.ml as any)
const scopeOptions = computed(() => [
  { label: t('Full'), value: 'full' },
  { label: t('ROI'), value: 'roi' },
])
const taskOptions = computed(() => [
  { label: t('classification'), value: 'classification' },
  { label: t('regression'), value: 'regression' },
  { label: t('clustering'), value: 'clustering' },
  { label: t('representation learning'), value: 'representation_learning' },
])
const packageOptions = computed(() => [
  { label: t('hybrid'), value: 'hybrid' },
  { label: t('classical_ml'), value: 'classical_ml' },
  { label: t('spectral_table'), value: 'spectral_table' },
  { label: t('deep_learning_tensor'), value: 'deep_learning_tensor' },
  { label: t('image_dataset'), value: 'image_dataset' },
])
const splitOptions = computed(() => [
  { label: t('random'), value: 'random' },
  { label: t('stratified'), value: 'stratified' },
  { label: t('grouped'), value: 'grouped' },
])

const generatedFilesSummary = computed(() => {
  const files: string[] = ['manifest', 'splits', 'dataset card', 'labels']
  if (packageType.value === 'hybrid') {
    files.unshift('features', 'unfolded spectra', 'tensor dataset', 'image dataset')
  } else if (packageType.value === 'classical_ml') {
    files.unshift('features')
  } else if (packageType.value === 'spectral_table') {
    files.unshift('features', 'unfolded spectra')
  } else if (packageType.value === 'deep_learning_tensor') {
    files.unshift('tensor dataset')
  } else if (packageType.value === 'image_dataset') {
    files.unshift('image dataset')
  }
  if (includeTrainingTemplates.value) {
    files.push('starter scripts')
  }
  return files.join(', ')
})

const selectedFeatureSetRows = computed(() =>
  scriptStore.featureSets
    .filter((item) => scriptStore.mlSelectedFeatureSetIds.includes(item.feature_set_id))
    .map((item) => ({
      Name: item.name,
      Scope: t(item.scope_region === 'roi' ? 'ROI' : 'Full'),
      Columns: item.column_schema.length,
      Coverage: item.sample_coverage,
      DependencyStatus: t(item.dependency_status),
      UpdatedAt: item.updated_at,
    })),
)

async function runExport() {
  await analysis.run(
    '/export/ml',
    {
      scope_region: scopeRegion.value,
      task_type: taskType.value,
      package_type: packageType.value,
      feature_sources: {
        batch: includeBatch.value,
        pca: includePca.value,
        parafac: includeParafac.value,
        script: includeScript.value,
      },
      script_feature_set_ids: includeScript.value ? scriptStore.mlSelectedFeatureSetIds : [],
      split_strategy: splitStrategy.value,
      split_label_column: splitLabelColumn.value || undefined,
      split_group_column: splitGroupColumn.value || undefined,
      random_seed: randomSeed.value,
      split_ratios: { train: 0.7, val: 0.15, test: 0.15 },
      include_training_templates: includeTrainingTemplates.value,
      column_conflict_policy: 'prefix',
    },
    'ml',
  )
}

function openDownload() {
  if (!job.value?.job_id) return
  window.open(downloadUrl(`/export/download/${job.value.job_id}`), '_blank')
}
</script>

<template>
  <div class="work-panel">
    <div class="panel-title">{{ t('ML Export') }}</div>
    <div class="control-bar">
      <ParamField :label="t('Analysis region')" :tip="t('Choose whether to export features and tensors from the full EEM or the ROI scope.')">
        <el-segmented v-model="scopeRegion" :options="scopeOptions" />
      </ParamField>
      <ParamField :label="t('Task type')" :tip="t('Choose the intended downstream learning objective for this exported dataset package.')">
        <el-select v-model="taskType">
          <el-option v-for="option in taskOptions" :key="option.value" :label="option.label" :value="option.value" />
        </el-select>
      </ParamField>
      <ParamField :label="t('Package type')" :tip="t('Hybrid exports tabular features, spectral tables, tensors, images, metadata, and starter scripts together.')">
        <el-select v-model="packageType">
          <el-option v-for="option in packageOptions" :key="option.value" :label="option.label" :value="option.value" />
        </el-select>
      </ParamField>
      <ParamField :label="t('Split strategy')" :tip="t('Generate full dataset outputs and train/validation/test splits in the same package.')">
        <el-select v-model="splitStrategy">
          <el-option v-for="option in splitOptions" :key="option.value" :label="option.label" :value="option.value" />
        </el-select>
      </ParamField>
      <ParamField :label="t('Random seed')" :tip="t('Use a fixed random seed so exported train/validation/test splits are reproducible.')">
        <el-input-number v-model="randomSeed" :min="0" :step="1" />
      </ParamField>
      <ParamField
        v-if="splitStrategy === 'stratified'"
        :label="t('Stratify column')"
        :tip="t('Name of the label column used to preserve class balance across train/validation/test splits.')"
      >
        <el-input v-model="splitLabelColumn" placeholder="e.g. Target" style="width: 180px" />
      </ParamField>
      <ParamField
        v-if="splitStrategy === 'grouped'"
        :label="t('Group column')"
        :tip="t('Name of the metadata column whose groups must not be split across train/validation/test partitions.')"
      >
        <el-input v-model="splitGroupColumn" placeholder="e.g. SiteID" style="width: 180px" />
      </ParamField>
      <el-button type="primary" @click="runExport">{{ t('Build Dataset Package') }}</el-button>
      <el-button v-if="result?.download_ready" class="prominent-download-button" @click="openDownload">{{ t('Download Dataset Package') }}</el-button>
    </div>

    <el-progress
      v-if="job"
      :percentage="Math.round((Number(job.progress || 0)) * 100)"
      :indeterminate="analysis.running.ml && Number(job.progress || 0) < 1"
      class="progress-block"
    />

    <el-card class="result-table">
      <template #header>
        <div class="panel-title-small">{{ t('Feature Sources') }}</div>
      </template>
      <div class="checkbox-grid">
        <el-checkbox v-model="includeBatch">{{ t('Batch features') }}</el-checkbox>
        <el-checkbox v-model="includePca">{{ t('PCA scores') }}</el-checkbox>
        <el-checkbox v-model="includeParafac">{{ t('PARAFAC sample scores') }}</el-checkbox>
        <el-checkbox v-model="includeScript">{{ t('Saved Script Feature Sets') }}</el-checkbox>
        <el-checkbox v-model="includeTrainingTemplates">{{ t('Starter scripts') }}</el-checkbox>
      </div>
      <ParamField
        v-if="includeScript"
        :label="t('Selected script feature sets')"
        :tip="t('Only valid saved script feature sets can be merged into the exported ML feature table.')"
      >
        <el-select v-model="scriptStore.mlSelectedFeatureSetIds" multiple collapse-tags style="width: 100%">
          <el-option
            v-for="featureSet in scriptStore.validFeatureSets"
            :key="featureSet.feature_set_id"
            :label="`${featureSet.name} (${t(featureSet.scope_region === 'roi' ? 'ROI' : 'Full')})`"
            :value="featureSet.feature_set_id"
          />
        </el-select>
      </ParamField>
      <DataTable
        v-if="includeScript"
        :rows="selectedFeatureSetRows"
        :columns="['Name', 'Scope', 'Columns', 'Coverage', 'DependencyStatus', 'UpdatedAt']"
        empty-text="No saved script feature sets selected for ML export."
      />
    </el-card>

    <el-card class="result-table">
      <template #header>
        <div class="panel-title-small">{{ t('Export Preview') }}</div>
      </template>
      <el-descriptions :column="1" border>
        <el-descriptions-item :label="t('Task type')">{{ t(taskType) }}</el-descriptions-item>
        <el-descriptions-item :label="t('Package type')">{{ t(packageType) }}</el-descriptions-item>
        <el-descriptions-item :label="t('Feature sources')">
          {{
            [
              includeBatch ? t('Batch') : null,
              includePca ? t('PCA') : null,
              includeParafac ? t('PARAFAC') : null,
              includeScript ? t('Script ({count})', { count: scriptStore.mlSelectedFeatureSetIds.length }) : null,
            ].filter(Boolean).join(', ')
          }}
        </el-descriptions-item>
        <el-descriptions-item :label="t('Generated files')">
          {{ generatedFilesSummary }}
        </el-descriptions-item>
      </el-descriptions>
    </el-card>
  </div>
</template>
