<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import DataTable from './DataTable.vue'
import ParamField from './ParamField.vue'
import { downloadUrl } from '../api'
import { useI18n } from '../i18n'
import { useAnalysisStore } from '../stores/analysis'
import { useChatStore } from '../stores/chat'
import { useScriptStore } from '../stores/script'

const scriptStore = useScriptStore()
const analysis = useAnalysisStore()
const chat = useChatStore()
const { t } = useI18n()
const scopeRegion = ref<'full' | 'roi'>('full')
const scopeOptions = computed(() => [
  { label: t('Full'), value: 'full' },
  { label: t('ROI'), value: 'roi' },
])
const examples = computed(() => {
  const value = scriptStore.reference?.examples
  return Array.isArray(value) ? value as Array<{ title: string; description: string; code: string }> : []
})
const selectedFeatureSet = computed(() => scriptStore.selectedFeatureSet)
const previewRows = computed(() => analysis.results.script?.table?.rows || scriptStore.lastPreview?.table?.rows || [])
const previewColumns = computed(() => analysis.results.script?.table?.columns || scriptStore.lastPreview?.table?.columns || [])

onMounted(async () => {
  await scriptStore.loadReference()
  await scriptStore.loadFeatureSets()
})

async function onAuxUpload(uploadFile: any) {
  if (uploadFile.raw) {
    await scriptStore.addAuxFile(uploadFile.raw)
    ElMessage.success(t('Aux file uploaded.'))
  }
}

async function runScript() {
  const current = await analysis.run(
    '/script/run',
    { scope_region: scopeRegion.value, code: scriptStore.draftCode, aux_file_ids: scriptStore.selectedAuxFileIds },
    'script',
  )
  if (current?.result) {
    scriptStore.setPreview(current.result)
    ElMessage.success(t('Script preview generated.'))
  }
}

async function saveAsFeatureSet() {
  if (!scriptStore.draftName.trim()) {
    ElMessage.warning(t('Enter a feature set name first.'))
    return
  }
  await scriptStore.savePreviewAsFeatureSet(scopeRegion.value, false)
  await chat.refreshAll()
  ElMessage.success(t('Feature set saved.'))
}

async function duplicateFeatureSet() {
  if (!scriptStore.draftName.trim()) {
    ElMessage.warning(t('Enter a feature set name first.'))
    return
  }
  await scriptStore.savePreviewAsFeatureSet(scopeRegion.value, true)
  await chat.refreshAll()
  ElMessage.success(t('Feature set duplicated.'))
}

async function deleteFeatureSet() {
  if (!selectedFeatureSet.value) return
  try {
    await ElMessageBox.confirm(t('Delete feature set "{name}"?', { name: selectedFeatureSet.value.name }), t('Delete Feature Set'), {
      type: 'warning',
      confirmButtonText: t('Delete'),
      cancelButtonText: t('Cancel'),
    })
  } catch {
    return
  }
  await scriptStore.deleteFeatureSet(selectedFeatureSet.value.feature_set_id)
  await chat.refreshAll()
  ElMessage.success(t('Feature set deleted.'))
}

function loadExample(code: string) {
  scriptStore.draftCode = code
}

function openFeatureSetDownload(featureSetId: string, kind: 'csv' | 'py') {
  window.open(downloadUrl(`/script/feature-sets/${featureSetId}/download?kind=${kind}`), '_blank')
}

function onFeatureSetSelected(value: string | number | boolean | undefined) {
  scriptStore.selectFeatureSet(String(value || ''))
}

async function addSelectedFeatureSetToAiContext() {
  if (!selectedFeatureSet.value) return
  await chat.addContextBlock(`script_feature_set:${selectedFeatureSet.value.feature_set_id}`)
  ElMessage.success(t('Feature set added to AI context.'))
}
</script>

<template>
  <div class="work-panel">
    <div class="panel-title">{{ t('Script Feature Workbench') }}</div>

    <el-progress
      v-if="analysis.jobs.script"
      :percentage="Math.round((Number(analysis.jobs.script.progress || 0)) * 100)"
      :indeterminate="analysis.running.script && Number(analysis.jobs.script.progress || 0) < 1"
      class="progress-block"
    />

    <div class="script-workbench-grid">
      <aside class="script-library-column">
        <el-card class="result-table script-library-card">
          <template #header>
            <div class="panel-title-small">{{ t('Feature Set Library') }}</div>
          </template>
          <ParamField :label="t('Saved feature set')" :tip="t('Select an existing feature set to inspect, update, or download.')">
            <el-select
              :model-value="scriptStore.selectedFeatureSetId"
              :placeholder="t('Select saved feature set')"
              clearable
              style="width: 100%"
              @update:model-value="onFeatureSetSelected"
            >
              <el-option
                v-for="featureSet in scriptStore.featureSets"
                :key="featureSet.feature_set_id"
                :label="`${featureSet.name} (${featureSet.scope_region})`"
                :value="featureSet.feature_set_id"
              />
            </el-select>
          </ParamField>
          <DataTable
            :rows="scriptStore.featureSets.map((item) => ({
              Name: item.name,
              Scope: t(item.scope_region === 'roi' ? 'ROI' : 'Full'),
              Rows: item.row_count,
              Columns: item.column_schema.length,
              Coverage: item.sample_coverage,
              DependencyStatus: t(item.dependency_status),
              UpdatedAt: item.updated_at,
            }))"
            :columns="['Name', 'Scope', 'Rows', 'Columns', 'Coverage', 'DependencyStatus', 'UpdatedAt']"
            empty-text="No saved script feature sets yet."
          />
          <div v-if="selectedFeatureSet" class="download-row">
            <el-button @click="addSelectedFeatureSetToAiContext">{{ t('Add to AI Context') }}</el-button>
            <el-button class="download-action-button" @click="openFeatureSetDownload(selectedFeatureSet.feature_set_id, 'csv')">{{ t('Download CSV') }}</el-button>
            <el-button class="download-action-button" @click="openFeatureSetDownload(selectedFeatureSet.feature_set_id, 'py')">{{ t('Download Code') }}</el-button>
          </div>
          <el-divider v-if="selectedFeatureSet" />
          <div v-if="selectedFeatureSet" class="script-library-meta">
            <div class="panel-title-small">{{ t('Selected Feature Set') }}</div>
            <el-descriptions :column="1" border>
              <el-descriptions-item :label="t('Name')">{{ selectedFeatureSet.name }}</el-descriptions-item>
              <el-descriptions-item :label="t('Description')">{{ selectedFeatureSet.description || t('N/A') }}</el-descriptions-item>
              <el-descriptions-item :label="t('Scope')">{{ t(selectedFeatureSet.scope_region === 'roi' ? 'ROI' : 'Full') }}</el-descriptions-item>
              <el-descriptions-item :label="t('Dependency status')">{{ t(selectedFeatureSet.dependency_status) }}</el-descriptions-item>
              <el-descriptions-item :label="t('Coverage')">{{ selectedFeatureSet.sample_coverage }}</el-descriptions-item>
              <el-descriptions-item :label="t('Updated')">{{ selectedFeatureSet.updated_at }}</el-descriptions-item>
            </el-descriptions>
            <DataTable
              v-if="selectedFeatureSet.table?.rows?.length"
              :rows="selectedFeatureSet.table.rows"
              :columns="selectedFeatureSet.table.columns"
              empty-text="Saved feature set table preview will appear here."
            />
          </div>
        </el-card>
      </aside>

      <section class="script-editor-column">
        <el-card class="result-table">
          <template #header>
            <div class="script-editor-header">
              <div class="panel-title-small">{{ t('Code Editor') }}</div>
              <div class="script-action-row">
                <el-button type="primary" @click="runScript">{{ t('Run Preview') }}</el-button>
                <el-button type="success" @click="saveAsFeatureSet">{{ t('Save as Feature Set') }}</el-button>
                <el-button @click="duplicateFeatureSet">{{ t('Duplicate as New') }}</el-button>
                <el-button type="danger" plain @click="deleteFeatureSet">{{ t('Delete') }}</el-button>
              </div>
            </div>
          </template>

          <div class="script-editor-grid">
            <ParamField :label="t('Analysis region')" :tip="t('Choose whether the script operates on the full EEM or the ROI-derived EEM.')">
              <el-segmented v-model="scopeRegion" :options="scopeOptions" />
            </ParamField>
            <ParamField :label="t('Feature set name')" :tip="t('Name the current preview before saving it into the project feature library.')">
              <el-input v-model="scriptStore.draftName" :placeholder="t('e.g. DOM_window_metrics')" />
            </ParamField>
            <ParamField :label="t('Description')" :tip="t('Optional description to document the meaning and intended downstream usage of this custom feature set.')">
              <el-input v-model="scriptStore.draftDescription" :placeholder="t('Short description')" />
            </ParamField>
            <ParamField :label="t('Bound auxiliary files')" :tip="t(`Only these aux files are exposed to context['aux_files'] and recorded as dependencies of the saved feature set.`)">
              <el-select v-model="scriptStore.selectedAuxFileIds" multiple collapse-tags style="width: 100%">
                <el-option
                  v-for="auxFile in scriptStore.auxFiles"
                  :key="String(auxFile.aux_id)"
                  :label="String(auxFile.name)"
                  :value="String(auxFile.aux_id)"
                />
              </el-select>
            </ParamField>
          </div>

          <div class="script-upload-strip">
            <span class="field-help">{{ t('Upload CSV, XLSX, JSON, or text files to use as metadata or settings within custom feature scripts.') }}</span>
            <el-upload :auto-upload="false" :show-file-list="false" action="#" :on-change="onAuxUpload">
              <el-button>{{ t('Upload Aux File') }}</el-button>
            </el-upload>
          </div>

          <el-input v-model="scriptStore.draftCode" type="textarea" :rows="18" />
        </el-card>

        <div class="script-bottom-grid">
          <el-card class="result-table">
            <template #header>
              <div class="panel-title-small">{{ t('Run Preview') }}</div>
            </template>
            <el-alert
              :title="t('Preview first, then save the result as a named feature set for downstream ML export.')"
              type="info"
              :closable="false"
              show-icon
              class="info-tip"
            />
            <DataTable
              v-if="previewRows.length"
              :rows="previewRows"
              :columns="previewColumns"
              empty-text="Run the current script to preview a custom feature table."
            />
            <el-card v-if="analysis.results.script?.summaries?.length || scriptStore.lastPreview?.summaries?.length" class="result-table">
              <div
                v-for="summary in (analysis.results.script?.summaries || scriptStore.lastPreview?.summaries || [])"
                :key="summary"
              >
                {{ summary }}
              </div>
            </el-card>
          </el-card>
        </div>
      </section>
    </div>

    <el-tabs type="border-card">
      <el-tab-pane :label="t('Overview')">
        <p>{{ t('Use Python to build custom feature sets from the current EEMs. Saved feature sets can be selected later in ML Export.') }}</p>
      </el-tab-pane>
      <el-tab-pane :label="t('API Reference')">
        <pre class="result-json">{{ JSON.stringify(scriptStore.reference, null, 2) }}</pre>
      </el-tab-pane>
      <el-tab-pane :label="t('Examples')">
        <el-collapse>
          <el-collapse-item v-for="example in examples" :key="example.title" :title="example.title">
            <p>{{ t(example.description) }}</p>
            <el-button size="small" @click="loadExample(example.code)">{{ t('Load into editor') }}</el-button>
            <pre class="result-json">{{ example.code }}</pre>
          </el-collapse-item>
        </el-collapse>
      </el-tab-pane>
    </el-tabs>
  </div>
</template>
