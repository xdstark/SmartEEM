import { defineStore } from 'pinia'
import { ElNotification } from 'element-plus'
import { createAnalysisJob, getJob } from '../api'

function sleep(ms: number) {
  return new Promise(resolve => window.setTimeout(resolve, ms))
}

export const useAnalysisStore = defineStore('analysis', {
  state: () => ({
    jobs: {} as Record<string, any>,
    results: {} as Record<string, any>,
    running: {} as Record<string, boolean>,
  }),
  actions: {
    async run(path: string, payload: Record<string, unknown>, resultKey: string) {
      this.running[resultKey] = true
      this.results[resultKey] = null
      let current: any = { status: 'failed', error: 'Job was not started.' }
      try {
        const job = await createAnalysisJob(path, payload)
        this.jobs[resultKey] = job
        current = job
        if (current.status === 'completed' || current.status === 'failed') {
          current = await getJob(job.job_id)
          this.jobs[resultKey] = current
        }
        while (current.status === 'pending' || current.status === 'running') {
          await sleep(800)
          try {
            current = await getJob(job.job_id)
            this.jobs[resultKey] = current
          } catch (pollErr: any) {
            const detail = pollErr?.response?.data?.detail || pollErr?.message || String(pollErr)
            ElNotification({
              title: `${resultKey.toUpperCase()} failed`,
              message: typeof detail === 'string' ? detail : 'Lost contact with analysis job.',
              type: 'error',
              duration: 8000,
            })
            this.jobs[resultKey] = { ...current, status: 'failed', error: String(detail) }
            return this.jobs[resultKey]
          }
        }
        if (current.status === 'completed') {
          this.results[resultKey] = current.result ? { ...(current.result as Record<string, unknown>) } : null
        }
        if (current.status === 'failed') {
          ElNotification({
            title: `${resultKey.toUpperCase()} failed`,
            message: current.error || current.message || 'Analysis failed. Check parameters and data.',
            type: 'error',
            duration: 8000,
          })
        }
        return current
      } catch (err: any) {
        const detail = err?.response?.data?.detail || err?.message || String(err)
        ElNotification({
          title: `${resultKey.toUpperCase()} failed`,
          message: typeof detail === 'string' ? detail : 'Request failed.',
          type: 'error',
          duration: 8000,
        })
        this.jobs[resultKey] = { status: 'failed', error: String(detail) }
        return this.jobs[resultKey]
      } finally {
        this.running[resultKey] = false
      }
    },
    hydrateFromProject(analysisState: Record<string, any> = {}) {
      const mappings = [
        ['batch', 'batch'],
        ['statistics', 'statistics'],
        ['pca', 'pca'],
        ['parafac', 'parafac'],
        ['stern_volmer', 'sv'],
      ] as const
      for (const [sourceKey, targetKey] of mappings) {
        const scoped = analysisState[sourceKey]
        if (!scoped || typeof scoped !== 'object') continue
        const preferred = scoped.full || scoped.roi || Object.values(scoped)[0]
        this.results[targetKey] = preferred || null
      }
    },
    clearAll() {
      this.jobs = {}
      this.results = {}
      this.running = {}
    },
  },
})
