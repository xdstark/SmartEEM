import { defineStore } from 'pinia'

export const useReportStore = defineStore('report', {
  state: () => ({
    scope_region: 'full',
    sections: ['feature_summary', 'pca', 'parafac', 'stern_volmer'] as string[],
    include_tables: true,
    include_figures: true,
  }),
  actions: {
    exportState() {
      return {
        scope_region: this.scope_region,
        sections: this.sections,
        include_tables: this.include_tables,
        include_figures: this.include_figures,
      }
    },
    importState(payload: Record<string, any> = {}) {
      this.scope_region = payload.scope_region || 'full'
      this.sections = Array.isArray(payload.sections) ? payload.sections : ['feature_summary', 'pca', 'parafac', 'stern_volmer']
      this.include_tables = payload.include_tables !== undefined ? Boolean(payload.include_tables) : true
      this.include_figures = payload.include_figures !== undefined ? Boolean(payload.include_figures) : true
    },
  },
})
