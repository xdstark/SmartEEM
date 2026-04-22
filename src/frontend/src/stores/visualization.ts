import { defineStore } from 'pinia'

export const useVisualizationStore = defineStore('visualization', {
  state: () => ({
    mode: 'single' as 'single' | 'dual' | 'multi',
    scopeRegion: 'full' as 'full' | 'roi',
    selectedSamples: [] as string[],
    visualizationActivated: false,
    includeSfs: false,
    showRelativeDifference: false,
    deltaLambda: 60,
  }),
  actions: {
    exportState() {
      return {
        mode: this.mode,
        scopeRegion: this.scopeRegion,
        selectedSamples: this.selectedSamples,
        visualizationActivated: this.visualizationActivated,
        includeSfs: this.includeSfs,
        showRelativeDifference: this.showRelativeDifference,
        deltaLambda: this.deltaLambda,
      }
    },
    importState(payload: Record<string, any> = {}) {
      this.mode = payload.mode || 'single'
      this.scopeRegion = payload.scopeRegion || 'full'
      this.selectedSamples = Array.isArray(payload.selectedSamples) ? payload.selectedSamples : []
      this.visualizationActivated = Boolean(payload.visualizationActivated)
      this.includeSfs = Boolean(payload.includeSfs)
      this.showRelativeDifference = Boolean(payload.showRelativeDifference)
      this.deltaLambda = Number(payload.deltaLambda || 60)
    },
  },
})
