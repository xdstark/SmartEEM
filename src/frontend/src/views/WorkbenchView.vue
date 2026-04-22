<script setup lang="ts">
import { ElMessageBox } from 'element-plus'
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { fetchAbout, fetchHelp } from '../api'
import AboutDialog from '../components/AboutDialog.vue'
import AlignmentDialog from '../components/AlignmentDialog.vue'
import AnalysisPanel from '../components/AnalysisPanel.vue'
import AppearanceDrawer from '../components/AppearanceDrawer.vue'
import ChatPanel from '../components/ChatPanel.vue'
import DatasetSidebar from '../components/DatasetSidebar.vue'
import HelpDrawer from '../components/HelpDrawer.vue'
import MLExportPanel from '../components/MLExportPanel.vue'
import ParamField from '../components/ParamField.vue'
import ReportDrawer from '../components/ReportDrawer.vue'
import ScriptPanel from '../components/ScriptPanel.vue'
import SternVolmerPanel from '../components/SternVolmerPanel.vue'
import TopNavBar from '../components/TopNavBar.vue'
import VisualizationPanel from '../components/VisualizationPanel.vue'
import { useI18n } from '../i18n'
import { useAnalysisStore } from '../stores/analysis'
import { useAppearanceStore } from '../stores/appearance'
import { useChatStore } from '../stores/chat'
import { useReportStore } from '../stores/report'
import { useScriptStore } from '../stores/script'
import { useVisualizationStore } from '../stores/visualization'
import { useWorkspaceStore } from '../stores/workspace'

const workspace = useWorkspaceStore()
const analysis = useAnalysisStore()
const appearance = useAppearanceStore()
const chat = useChatStore()
const script = useScriptStore()
const visualization = useVisualizationStore()
const report = useReportStore()
const { t } = useI18n()
const activeTab = ref('visualization')
const appearanceVisible = ref(false)
const helpVisible = ref(false)
const aboutVisible = ref(false)
const reportVisible = ref(false)
const helpContent = ref<Record<string, unknown> | null>(null)
const aboutContent = ref<Record<string, unknown> | null>(null)
const projectInput = ref<HTMLInputElement | null>(null)
const initialized = ref(false)
const autosaveSuspended = ref(false)
let autosaveTimer: number | null = null
const hcaModeOptions = computed(() => [
  { label: t('spectral'), value: 'spectral' },
  { label: t('feature'), value: 'feature' },
])
const linkageOptions = computed(() => [
  { label: t('average'), value: 'average' },
  { label: t('complete'), value: 'complete' },
  { label: t('single'), value: 'single' },
  { label: t('ward'), value: 'ward' },
])
const distanceOptions = computed(() => [
  { label: t('correlation'), value: 'correlation' },
  { label: t('euclidean'), value: 'euclidean' },
  { label: t('cosine'), value: 'cosine' },
  { label: t('cityblock'), value: 'cityblock' },
])
const scalingOptions = computed(() => [
  { label: t('autoscale'), value: 'autoscale' },
  { label: t('pareto'), value: 'pareto' },
  { label: t('none'), value: 'none' },
])

function hasUnsavedChanges() {
  return Boolean(workspace.workspace?.project_dirty || workspace.frontendDirty)
}

function buildFrontendState() {
  return {
    appearance: appearance.exportState(),
    chat: chat.exportState(),
    script: script.exportState(),
    visualization: visualization.exportState(),
    report: report.exportState(),
  }
}

function applyFrontendState(frontendState: Record<string, any> = {}) {
  appearance.importState(frontendState.appearance || {})
  chat.importState(frontendState.chat || {})
  script.importState(frontendState.script || {}, workspace.auxFiles, script.featureSets)
  visualization.importState(frontendState.visualization || {})
  report.importState(frontendState.report || {})
}

function applyAnalysisState(analysisState: Record<string, any> = {}) {
  analysis.hydrateFromProject(analysisState)
}

function scheduleAutosave() {
  if (autosaveTimer) {
    window.clearTimeout(autosaveTimer)
  }
  autosaveTimer = window.setTimeout(async () => {
    await workspace.autosave(buildFrontendState())
  }, 1500)
}

function normalizeProjectName(name: string) {
  return name.replace(/\.smarteem$/i, '')
}

function availableHcaDistanceOptions(method: unknown) {
  return String(method) === 'ward'
    ? distanceOptions.value.filter((option) => option.value === 'euclidean')
    : distanceOptions.value
}

function constrainHcaMetric(payload: Record<string, any>) {
  if (payload.method === 'ward' && payload.metric !== 'euclidean') {
    payload.metric = 'euclidean'
  }
}

async function chooseProjectSaveTarget(defaultName: string) {
  const pickerApi = (window as any).showSaveFilePicker
  if (pickerApi) {
    const handle = await pickerApi({
      suggestedName: `${normalizeProjectName(defaultName) || t('Untitled')}.smarteem`,
      types: [
        {
          description: t('SmartEEM Project'),
          accept: { 'application/octet-stream': ['.smarteem'] },
        },
      ],
    })
    if (!handle) return null
    workspace.projectFileHandle = handle
    return normalizeProjectName(handle.name || defaultName || t('Untitled'))
  }
  const requested = window.prompt(t('Project name'), normalizeProjectName(defaultName) || t('Untitled'))
  if (!requested) return null
  return normalizeProjectName(requested)
}

async function saveProject(saveAs = false) {
  const currentName = workspace.workspace?.project_name || t('Untitled')
  const needsTargetSelection = saveAs || !workspace.projectFileHandle
  const requested = needsTargetSelection
    ? await chooseProjectSaveTarget(currentName)
    : normalizeProjectName(currentName)
  if (!requested) return
  autosaveSuspended.value = true
  await workspace.saveProjectFile(requested, buildFrontendState())
  window.setTimeout(() => {
    autosaveSuspended.value = false
  }, 300)
}

async function confirmNavigateWithoutSaving(actionLabel: string) {
  if (!hasUnsavedChanges()) return true
  try {
    await ElMessageBox.confirm(
      t('Current project has unsaved changes. Continue with {action}?', { action: actionLabel }),
      t('Unsaved Project Changes'),
      {
        type: 'warning',
        confirmButtonText: t('Continue'),
        cancelButtonText: t('Cancel'),
      },
    )
    return true
  } catch {
    return false
  }
}

async function openProjectPicker() {
  if (!(await confirmNavigateWithoutSaving(t('opening another project')))) return
  const pickerApi = (window as any).showOpenFilePicker
  if (pickerApi) {
    const [handle] = await pickerApi({
      multiple: false,
      types: [
        {
          description: t('SmartEEM Project'),
          accept: { 'application/octet-stream': ['.smarteem'] },
        },
      ],
    })
    if (!handle) return
    const file = await handle.getFile()
    autosaveSuspended.value = true
    const data = await workspace.openProject(file, handle)
    await script.loadFeatureSets()
    applyFrontendState(data.frontend_state || {})
    applyAnalysisState(data.analysis_state || {})
    await chat.refreshAll()
    window.setTimeout(() => {
      autosaveSuspended.value = false
    }, 300)
    return
  }
  projectInput.value?.click()
}

async function onProjectSelected(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  if (!file) return
  autosaveSuspended.value = true
  const data = await workspace.openProject(file)
  await script.loadFeatureSets()
  applyFrontendState(data.frontend_state || {})
  applyAnalysisState(data.analysis_state || {})
  await chat.refreshAll()
  input.value = ''
  window.setTimeout(() => {
    autosaveSuspended.value = false
  }, 300)
}

async function restoreLastSession() {
  if (!(await confirmNavigateWithoutSaving(t('restoring the last session')))) return
  autosaveSuspended.value = true
  const data = await workspace.restoreLast()
  await script.loadFeatureSets()
  applyFrontendState(data.frontend_state || {})
  applyAnalysisState(data.analysis_state || {})
  await chat.refreshAll()
  window.setTimeout(() => {
    autosaveSuspended.value = false
  }, 300)
}

async function createNewProject() {
  if (!(await confirmNavigateWithoutSaving(t('creating a new project')))) return
  autosaveSuspended.value = true
  await workspace.createNewProject()
  analysis.clearAll()
  await script.loadFeatureSets()
  applyFrontendState({})
  await chat.refreshAll()
  workspace.frontendDirty = false
  window.setTimeout(() => {
    autosaveSuspended.value = false
  }, 300)
}

onMounted(async () => {
  autosaveSuspended.value = true
  appearance.applyUiTheme()
  await workspace.refresh()
  await script.loadFeatureSets()
  applyFrontendState(workspace.frontendState || {})
  applyAnalysisState({})
  await chat.refreshAll()
  helpContent.value = await fetchHelp()
  aboutContent.value = await fetchAbout()
  if (workspace.workspace?.autosave_available) {
    try {
      await ElMessageBox.confirm(t('Restore the most recent SmartEEM session?'), t('Recent Session Found'), {
        type: 'info',
        confirmButtonText: t('Restore'),
        cancelButtonText: t('Skip'),
      })
      await restoreLastSession()
    } catch {
      // user skipped restore
    }
  }
  initialized.value = true
  window.setTimeout(() => {
    autosaveSuspended.value = false
  }, 300)
})

function handleBeforeUnload(event: BeforeUnloadEvent) {
  if (!hasUnsavedChanges()) return
  event.preventDefault()
  event.returnValue = ''
}

window.addEventListener('beforeunload', handleBeforeUnload)

onBeforeUnmount(() => {
  window.removeEventListener('beforeunload', handleBeforeUnload)
})

watch(
  () => [
    workspace.workspace?.project_dirty,
    workspace.workspace?.dataset_count,
    workspace.workspace?.processing,
    workspace.workspace?.alignment_profile,
    analysis.results,
    appearance.exportState(),
    chat.exportState(),
    script.exportState(),
    visualization.exportState(),
    report.exportState(),
    activeTab.value,
  ],
  () => {
    if (!workspace.workspace || !initialized.value || autosaveSuspended.value) return
    workspace.markProjectDirty()
    scheduleAutosave()
  },
  { deep: true },
)
</script>

<template>
  <div class="app-shell">
    <TopNavBar
      title="SmartEEM"
      :project-name="workspace.workspace?.project_name || t('Untitled')"
      :project-dirty="workspace.workspace?.project_dirty || workspace.frontendDirty || false"
      :last-saved-at="workspace.workspace?.last_saved_at"
      @new-project="createNewProject"
      @open-project="openProjectPicker"
      @save-project="saveProject(false)"
      @save-as-project="saveProject(true)"
      @restore-project="restoreLastSession"
      @report="reportVisible = true"
      @appearance="appearanceVisible = true"
      @help="helpVisible = true"
      @about="aboutVisible = true"
    />
    <input ref="projectInput" type="file" accept=".smarteem,application/octet-stream" style="display: none" @change="onProjectSelected" />
    <div class="workbench-grid">
      <aside class="left-column">
        <DatasetSidebar />
      </aside>
      <main class="center-column">
        <el-tabs v-model="activeTab" stretch>
          <el-tab-pane :label="t('Visualization')" name="visualization">
            <VisualizationPanel />
          </el-tab-pane>
          <el-tab-pane :label="t('Feature Calculation')" name="batch">
            <AnalysisPanel
              :title="t('Feature Calculation')"
              path="/analysis/batch"
              result-key="batch"
              export-path="/export/batch"
              :parameter-help="[
                t('Batch extracts FI, BIX, HIX, peak features and FRI values for the selected region.'),
                t('Run Batch before Statistics and Stern-Volmer if you need derived feature tables.')
              ]"
            />
          </el-tab-pane>
          <el-tab-pane :label="t('Correlation & Clustering')" name="statistics">
            <AnalysisPanel
              :title="t('Correlation and Hierarchical Clustering')"
              path="/analysis/statistics"
              result-key="statistics"
              :default-payload="{ mode: 'spectral', method: 'average', metric: 'correlation', scaling: 'autoscale' }"
              :parameter-help="[
                t('HCA mode chooses whether clustering is based on unfolded spectra or the batch feature table.'),
                t('Feature mode clusters samples using the batch-derived scalar descriptors such as FI, BIX, HIX, peaks, and FRI percentages after finite-value cleaning.'),
                t('For feature-mode HCA, autoscale is recommended when mixing indices, peak intensities, and integrated fluorescence volumes.'),
                t('Ward linkage is only scientifically valid with Euclidean distance.')
              ]"
              export-path="/export/statistics"
            >
              <template #controls="{ payload }">
                <ParamField :label="t('HCA mode')" :tip="t('Choose spectral clustering on unfolded EEMs or feature-based clustering on the batch table.')">
                  <el-select v-model="payload.mode">
                    <el-option v-for="option in hcaModeOptions" :key="option.value" :label="option.label" :value="option.value" />
                  </el-select>
                </ParamField>
                <ParamField :label="t('Linkage')" :tip="t('Average is a robust default. Ward should only be used with Euclidean distance.')">
                  <el-select v-model="payload.method" @change="constrainHcaMetric(payload)">
                    <el-option v-for="option in linkageOptions" :key="option.value" :label="option.label" :value="option.value" />
                  </el-select>
                </ParamField>
                <ParamField :label="t('Distance')" :tip="t('Correlation is usually suitable for spectra with shape-driven similarity.')">
                  <el-select v-model="payload.metric">
                    <el-option v-for="option in availableHcaDistanceOptions(payload.method)" :key="option.value" :label="option.label" :value="option.value" />
                  </el-select>
                </ParamField>
                <ParamField v-if="payload.mode === 'feature'" :label="t('Scaling')" :tip="t('Autoscale standardizes mixed-scale feature tables before HCA; Pareto partially scales large variances.')">
                  <el-select v-model="payload.scaling">
                    <el-option v-for="option in scalingOptions" :key="option.value" :label="option.label" :value="option.value" />
                  </el-select>
                </ParamField>
              </template>
            </AnalysisPanel>
          </el-tab-pane>
          <el-tab-pane :label="t('PCA')" name="pca">
            <AnalysisPanel
              :title="t('PCA')"
              path="/analysis/pca"
              result-key="pca"
              export-path="/export/pca"
              :default-payload="{ n_components: 3, scaling: 'autoscale', mode: 'feature' }"
              :parameter-help="[
                t('Spectral mode runs PCA on the flattened EEM tensor; Feature mode runs PCA on fluorescence indices and PARAFAC scores.'),
                t('Autoscale is usually preferred when variables differ strongly in variance.')
              ]"
            >
              <template #controls="{ payload }">
                <ParamField :label="t('PCA mode')" :tip="t('Spectral: PCA on raw EEM spectra. Feature: PCA on fluorescence indices and PARAFAC scores (requires batch feature calculation first).')">
                  <el-radio-group v-model="payload.mode">
                    <el-radio-button value="spectral">{{ t('Spectral') }}</el-radio-button>
                    <el-radio-button value="feature">{{ t('Feature') }}</el-radio-button>
                  </el-radio-group>
                </ParamField>
                <ParamField :label="t('Components')" :tip="t('Number of principal components retained in the PCA model.')">
                  <el-input-number v-model="payload.n_components" :min="2" :max="6" />
                </ParamField>
                <ParamField :label="t('Scaling')" :tip="t('Autoscale standardizes variables; Pareto partially scales large variances.')">
                  <el-select v-model="payload.scaling">
                    <el-option v-for="option in scalingOptions" :key="option.value" :label="option.label" :value="option.value" />
                  </el-select>
                </ParamField>
              </template>
            </AnalysisPanel>
          </el-tab-pane>
          <el-tab-pane :label="t('PARAFAC')" name="parafac">
            <AnalysisPanel
              :title="t('PARAFAC')"
              path="/analysis/parafac"
              result-key="parafac"
              export-path="/export/parafac"
              :default-payload="{ rank: 3, n_starts: 10, random_seed: 42, split_half_enabled: false, split_half_repeats: 3, auto_rank: false, rank_min: 2, rank_max: 7, corcondia_threshold_pct: 40 }"
              :parameter-help="[
                t('Manual rank fixes the number of components; auto-rank scans CORCONDIA across a range (like reference validation scripts) then refits.'),
                t('Random starts improve stability; split-half repeats support robustness assessment.')
              ]"
            >
              <template #controls="{ payload }">
                <ParamField :label="t('Auto-select rank')" :tip="t('Scan ranks from min to max with a quick fit each, pick the highest rank with CORCONDIA above the threshold (default 40%); otherwise the rank with maximum CORCONDIA. Then run a full fit at that rank.')">
                  <el-checkbox v-model="payload.auto_rank">{{ t('Use CORCONDIA scan to choose rank') }}</el-checkbox>
                </ParamField>
                <ParamField v-if="!payload.auto_rank" :label="t('Rank')" :tip="t('Target number of PARAFAC components (must be less than sample count).')">
                  <el-input-number v-model="payload.rank" :min="2" :max="7" />
                </ParamField>
                <template v-if="payload.auto_rank">
                  <ParamField :label="t('Scan rank min')" :tip="t('Lowest rank in the CORCONDIA scan.')">
                    <el-input-number v-model="payload.rank_min" :min="2" :max="7" />
                  </ParamField>
                  <ParamField :label="t('Scan rank max')" :tip="t('Highest rank in the scan (capped by sample count − 1).')">
                    <el-input-number v-model="payload.rank_max" :min="2" :max="7" />
                  </ParamField>
                  <ParamField :label="t('CORCONDIA threshold (%)')" :tip="t('When auto-selecting, prefer the highest rank whose CORCONDIA exceeds this value (Bro & Kiers style rule of thumb).')">
                    <el-input-number v-model="payload.corcondia_threshold_pct" :min="5" :max="95" :step="5" />
                  </ParamField>
                </template>
                <ParamField :label="t('Random starts')" :tip="t('More starts reduce the chance of local minima in PARAFAC.')">
                  <el-input-number v-model="payload.n_starts" :min="1" :max="20" />
                </ParamField>
                <ParamField :label="t('Random seed')" :tip="t('Base random seed used to initialize repeated PARAFAC starts and validation runs.')">
                  <el-input-number v-model="payload.random_seed" :min="0" :max="999999" />
                </ParamField>
                <ParamField :label="t('Enable split-half')" :tip="t('Enable robustness assessment with repeated split-half validation.')">
                  <el-checkbox v-model="payload.split_half_enabled">{{ t('Run split-half validation') }}</el-checkbox>
                </ParamField>
                <ParamField v-if="payload.split_half_enabled" :label="t('Split-half repeats')" :tip="t('Number of split-half repeats used to assess component stability.')">
                  <el-input-number v-model="payload.split_half_repeats" :min="1" :max="10" />
                </ParamField>
              </template>
            </AnalysisPanel>
          </el-tab-pane>
          <el-tab-pane :label="t('Stern-Volmer')" name="sv">
            <SternVolmerPanel />
          </el-tab-pane>
          <el-tab-pane :label="t('Script Feature Workbench')" name="script">
            <ScriptPanel />
          </el-tab-pane>
          <el-tab-pane :label="t('ML Export')" name="ml">
            <MLExportPanel />
          </el-tab-pane>
        </el-tabs>
      </main>
      <aside class="right-column">
        <ChatPanel />
      </aside>
    </div>
    <AppearanceDrawer v-model:visible="appearanceVisible" />
    <ReportDrawer v-model:visible="reportVisible" />
    <AlignmentDialog />
    <HelpDrawer v-model:visible="helpVisible" :content="helpContent" />
    <AboutDialog v-model:visible="aboutVisible" :content="aboutContent" />
  </div>
</template>
