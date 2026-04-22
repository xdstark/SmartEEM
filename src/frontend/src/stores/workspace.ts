import { defineStore } from 'pinia'
import { ElMessage } from 'element-plus'
import { auditAlignment, autosaveProject, clearWorkspaceFiles, confirmAlignment, fetchWorkspaceSummary, loadProject, newProject, removeWorkspaceFile, restoreLastProject, saveProject, updateProcessing, uploadWorkspace } from '../api'
import { translateCurrent } from '../i18n'
import type { DatasetSummary, WorkspacePayload, WorkspaceSummary } from '../types'

export const useWorkspaceStore = defineStore('workspace', {
  state: () => ({
    workspace: null as WorkspaceSummary | null,
    datasets: [] as DatasetSummary[],
    auxFiles: [] as Record<string, unknown>[],
    frontendState: {} as Record<string, any>,
    frontendDirty: false,
    projectFileHandle: null as any,
    loading: false,
    processingBusy: false,
    uploadProgress: 0,
    processingProgress: 0,
    alignmentDialogVisible: false,
  }),
  actions: {
    applyWorkspacePayload(data: WorkspacePayload) {
      this.workspace = data.workspace
      this.datasets = data.datasets
      this.auxFiles = data.aux_files
      this.frontendState = data.frontend_state || {}
      this.alignmentDialogVisible = Boolean(data.workspace.alignment_required && !data.workspace.alignment_confirmed)
    },
    async refresh() {
      this.loading = true
      try {
        const data = await fetchWorkspaceSummary()
        this.applyWorkspacePayload(data)
      } finally {
        this.loading = false
      }
    },
    async upload(files: File[]) {
      this.loading = true
      this.uploadProgress = 0
      try {
        const data = await uploadWorkspace(files, (percent) => {
          this.uploadProgress = percent
        })
        this.uploadProgress = 100
        this.applyWorkspacePayload(data)
        ElMessage.success(translateCurrent('Loaded {count} sample(s) successfully.', { count: data.datasets.length }))
      } finally {
        this.loading = false
        window.setTimeout(() => {
          this.uploadProgress = 0
        }, 500)
      }
    },
    async saveProcessing(payload: Record<string, unknown>) {
      this.processingBusy = true
      this.processingProgress = 25
      const data = await updateProcessing(payload)
      this.processingProgress = 100
      this.applyWorkspacePayload(data)
      window.setTimeout(() => {
        this.processingBusy = false
        this.processingProgress = 0
      }, 400)
    },
    async refreshAlignment() {
      const data = await auditAlignment()
      this.alignmentDialogVisible = Boolean(data.required)
      return data
    },
    async applyAlignment(payload: Record<string, unknown>) {
      const data = await confirmAlignment(payload)
      this.workspace = data.workspace
      this.alignmentDialogVisible = false
    },
    async removeFile(filename: string) {
      const data = await removeWorkspaceFile(filename)
      this.applyWorkspacePayload(data)
    },
    async clearFiles() {
      const data = await clearWorkspaceFiles()
      this.applyWorkspacePayload(data)
      this.alignmentDialogVisible = false
    },
    async createNewProject() {
      const data = await newProject()
      this.applyWorkspacePayload(data)
      this.frontendDirty = false
      this.projectFileHandle = null
    },
    async saveProjectFile(projectName: string, frontendState: Record<string, unknown>) {
      const { blob, filename } = await saveProject({ project_name: projectName, frontend_state: frontendState }, false)
      if (this.projectFileHandle) {
        const writable = await this.projectFileHandle.createWritable()
        await writable.write(blob)
        await writable.close()
      } else {
        const link = document.createElement('a')
        link.href = URL.createObjectURL(blob)
        link.download = filename
        link.click()
        URL.revokeObjectURL(link.href)
      }
      if (this.workspace) {
        this.workspace.project_name = filename.replace(/\.smarteem$/i, '')
        this.workspace.project_label = filename
        this.workspace.project_dirty = false
        this.workspace.last_saved_at = new Date().toISOString()
      }
      this.frontendDirty = false
      ElMessage.success(translateCurrent('Project saved as {filename}', { filename }))
    },
    async autosave(frontendState: Record<string, unknown>) {
      const data = await autosaveProject({ frontend_state: frontendState })
      if (this.workspace) {
        this.workspace.autosave_available = Boolean(data.workspace?.autosave_available)
      }
    },
    async restoreLast() {
      const data = await restoreLastProject()
      this.applyWorkspacePayload(data)
      this.frontendDirty = false
      this.projectFileHandle = null
      ElMessage.success(translateCurrent('Last session restored.'))
      return data
    },
    async openProject(file: File, handle: any = null) {
      const data = await loadProject(file)
      this.applyWorkspacePayload(data)
      this.frontendDirty = false
      this.projectFileHandle = handle
      ElMessage.success(translateCurrent('Project loaded: {filename}', { filename: data.workspace.project_label }))
      return data
    },
    markProjectDirty() {
      this.frontendDirty = true
      if (this.workspace) {
        this.workspace.project_dirty = true
      }
    },
  },
})
