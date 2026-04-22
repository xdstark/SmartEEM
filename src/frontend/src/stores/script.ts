import { defineStore } from 'pinia'
import {
  createScriptFeatureSet,
  deleteScriptFeatureSet,
  fetchScriptReference,
  listScriptFeatureSets,
  rerunScriptFeatureSet,
  updateScriptFeatureSet,
  uploadAuxFile,
} from '../api'
import type { ScriptFeatureSetPayload } from '../types'

export const useScriptStore = defineStore('script', {
  state: () => ({
    reference: null as Record<string, unknown> | null,
    auxFiles: [] as Record<string, unknown>[],
    draftCode:
      "def run(dataset, frame, scope, context=None):\n" +
      "    return {'SampleID': dataset.sample_id, 'MeanIntensity': float(frame.to_numpy().mean())}\n",
    draftName: '',
    draftDescription: '',
    selectedAuxFileIds: [] as string[],
    featureSets: [] as ScriptFeatureSetPayload[],
    selectedFeatureSetId: '' as string,
    lastPreview: null as null | {
      scope_region: 'full' | 'roi'
      table: { rows: Record<string, unknown>[]; columns: string[]; row_count: number }
      summaries: string[]
      aux_file_ids: string[]
      column_schema: string[]
      sample_coverage: number
    },
    mlSelectedFeatureSetIds: [] as string[],
  }),
  getters: {
    selectedFeatureSet(state) {
      return state.featureSets.find((item) => item.feature_set_id === state.selectedFeatureSetId) || null
    },
    validFeatureSets(state) {
      return state.featureSets.filter((item) => item.dependency_status === 'valid')
    },
  },
  actions: {
    async loadReference() {
      this.reference = await fetchScriptReference()
    },
    async loadFeatureSets() {
      const data = await listScriptFeatureSets()
      this.featureSets = Array.isArray(data.feature_sets) ? data.feature_sets : []
      if (this.selectedFeatureSetId && !this.featureSets.some((item) => item.feature_set_id === this.selectedFeatureSetId)) {
        this.selectedFeatureSetId = ''
      }
    },
    async addAuxFile(file: File) {
      const record = await uploadAuxFile(file)
      this.auxFiles.push(record)
    },
    setPreview(preview: any) {
      this.lastPreview = preview
    },
    selectFeatureSet(featureSetId: string) {
      this.selectedFeatureSetId = featureSetId
      const featureSet = this.featureSets.find((item) => item.feature_set_id === featureSetId)
      if (!featureSet) return
      this.draftCode = featureSet.code
      this.draftName = featureSet.name
      this.draftDescription = featureSet.description
      this.selectedAuxFileIds = Array.isArray(featureSet.aux_dependencies)
        ? featureSet.aux_dependencies.map((item: Record<string, any>) => String(item.aux_id))
        : []
    },
    async savePreviewAsFeatureSet(scopeRegion: 'full' | 'roi', duplicate = false) {
      if (!this.lastPreview) {
        throw new Error('Run the script first to create a preview.')
      }
      const payload = {
        name: this.draftName,
        description: this.draftDescription,
        scope_region: scopeRegion,
        code: this.draftCode,
        table_rows: this.lastPreview.table.rows,
        summaries: this.lastPreview.summaries,
        aux_file_ids: this.selectedAuxFileIds,
        duplicate,
        feature_set_id: duplicate ? undefined : this.selectedFeatureSetId || undefined,
      }
      const featureSet = this.selectedFeatureSetId && !duplicate
        ? await updateScriptFeatureSet(this.selectedFeatureSetId, payload)
        : await createScriptFeatureSet(payload)
      await this.loadFeatureSets()
      this.selectedFeatureSetId = featureSet.feature_set_id
      this.selectFeatureSet(featureSet.feature_set_id)
      return featureSet
    },
    async deleteFeatureSet(featureSetId: string) {
      await deleteScriptFeatureSet(featureSetId)
      if (this.selectedFeatureSetId === featureSetId) {
        this.selectedFeatureSetId = ''
      }
      this.mlSelectedFeatureSetIds = this.mlSelectedFeatureSetIds.filter((item) => item !== featureSetId)
      await this.loadFeatureSets()
    },
    async rerunFeatureSet(featureSetId: string) {
      return rerunScriptFeatureSet(featureSetId)
    },
    exportState() {
      return {
        draft: {
          code: this.draftCode,
          name: this.draftName,
          description: this.draftDescription,
          selectedAuxFileIds: this.selectedAuxFileIds,
        },
        selection: {
          selectedFeatureSetId: this.selectedFeatureSetId,
          mlSelectedFeatureSetIds: this.mlSelectedFeatureSetIds,
        },
      }
    },
    importState(payload: Record<string, any> = {}, auxFiles: Record<string, unknown>[] = [], featureSets: ScriptFeatureSetPayload[] = []) {
      this.auxFiles = auxFiles
      this.featureSets = featureSets
      const draft = payload.draft || {}
      const selection = payload.selection || {}
      this.draftCode = draft.code || this.draftCode
      this.draftName = draft.name || ''
      this.draftDescription = draft.description || ''
      this.selectedAuxFileIds = Array.isArray(draft.selectedAuxFileIds) ? draft.selectedAuxFileIds : []
      this.selectedFeatureSetId = selection.selectedFeatureSetId || ''
      this.mlSelectedFeatureSetIds = Array.isArray(selection.mlSelectedFeatureSetIds) ? selection.mlSelectedFeatureSetIds : []
      if (this.selectedFeatureSetId) {
        this.selectFeatureSet(this.selectedFeatureSetId)
      }
    },
  },
})
