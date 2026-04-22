import axios from 'axios'

export const api = axios.create({
  baseURL: '/api',
})

export async function fetchWorkspaceSummary() {
  const { data } = await api.get('/workspace/summary')
  return data
}

export async function fetchCurrentProject() {
  const { data } = await api.get('/project/current')
  return data
}

export async function fetchHelp() {
  const { data } = await api.get('/docs/help')
  return data
}

export async function fetchFeatureMetadata(): Promise<Record<string, { name: string; formula: string; citation: string; interpretation: string }>> {
  const { data } = await api.get('/docs/feature-metadata')
  return data
}

export async function fetchAbout() {
  const { data } = await api.get('/docs/about')
  return data
}

export async function uploadWorkspace(files: File[], onProgress?: (percent: number) => void) {
  const formData = new FormData()
  files.forEach(file => formData.append('files', file))
  const { data } = await api.post('/workspace/upload', formData, {
    onUploadProgress: (event) => {
      if (!onProgress || !event.total) return
      onProgress(Math.round((event.loaded / event.total) * 100))
    },
  })
  return data
}

export async function newProject() {
  const { data } = await api.post('/project/new')
  return data
}

export async function saveProject(payload: Record<string, unknown>, saveAs = false) {
  const path = saveAs ? '/project/save-as' : '/project/save'
  const response = await api.post(path, payload, { responseType: 'blob' })
  return {
    blob: response.data as Blob,
    filename: response.headers['content-disposition']?.match(/filename=\"?([^"]+)\"?/)?.[1] || 'Untitled.smarteem',
  }
}

export async function autosaveProject(payload: Record<string, unknown>) {
  const { data } = await api.post('/project/autosave', payload)
  return data
}

export async function restoreLastProject() {
  const { data } = await api.post('/project/restore-last')
  return data
}

export async function loadProject(file: File) {
  const formData = new FormData()
  formData.append('file', file)
  const { data } = await api.post('/project/load', formData)
  return data
}

export async function updateProcessing(payload: Record<string, unknown>) {
  const { data } = await api.post('/workspace/processing', payload)
  return data
}

export async function removeWorkspaceFile(filename: string) {
  const { data } = await api.delete(`/workspace/files/${encodeURIComponent(filename)}`)
  return data
}

export async function clearWorkspaceFiles() {
  const { data } = await api.delete('/workspace/files')
  return data
}

export async function auditAlignment() {
  const { data } = await api.get('/alignment/audit')
  return data
}

export async function confirmAlignment(payload: Record<string, unknown>) {
  const { data } = await api.post('/alignment/confirm', payload)
  return data
}

export async function fetchDatasetView(params: Record<string, unknown>) {
  const { data } = await api.get('/datasets/view', { params })
  return data
}

export async function fetchDatasetCompare(params: Record<string, unknown>) {
  const { data } = await api.get('/datasets/compare', { params })
  return data
}

export async function fetchParafacReconstruction(params: Record<string, unknown>) {
  const { data } = await api.get('/analysis/parafac/reconstruction', { params })
  return data
}

export async function fetchCurrentBatch(params: Record<string, unknown>) {
  const { data } = await api.get('/analysis/batch/current', { params })
  return data
}

export async function createAnalysisJob(path: string, payload: Record<string, unknown>) {
  const { data } = await api.post(path, payload)
  return data
}

export async function getJob(jobId: string) {
  const { data } = await api.get(`/jobs/${jobId}`)
  return data
}

export async function uploadAuxFile(file: File) {
  const formData = new FormData()
  formData.append('file', file)
  const { data } = await api.post('/script/aux-files', formData)
  return data
}

export async function uploadLabels(file: File) {
  const formData = new FormData()
  formData.append('file', file)
  const { data } = await api.post('/workspace/labels', formData)
  return data
}

export async function fetchScriptReference() {
  const { data } = await api.get('/script/reference')
  return data
}

export async function fetchChatSessions() {
  const { data } = await api.get('/chat/sessions')
  return data
}

export async function createChatSession(payload: Record<string, unknown> = {}) {
  const { data } = await api.post('/chat/sessions', payload)
  return data
}

export async function updateChatSession(sessionId: string, payload: Record<string, unknown>) {
  const { data } = await api.put(`/chat/sessions/${sessionId}`, payload)
  return data
}

export async function deleteChatSession(sessionId: string) {
  const { data } = await api.delete(`/chat/sessions/${sessionId}`)
  return data
}

export async function duplicateChatSession(sessionId: string) {
  const { data } = await api.post(`/chat/sessions/${sessionId}/duplicate`)
  return data
}

export async function clearChatSession(sessionId: string) {
  const { data } = await api.post(`/chat/sessions/${sessionId}/clear`)
  return data
}

export async function fetchChatContextBlocks() {
  const { data } = await api.get('/chat/context-blocks')
  return data
}

export async function uploadChatAttachment(sessionId: string, file: File) {
  const formData = new FormData()
  formData.append('session_id', sessionId)
  formData.append('file', file)
  const { data } = await api.post('/chat/attachments', formData)
  return data
}

export async function deleteChatAttachment(attachmentId: string) {
  const { data } = await api.delete(`/chat/attachments/${attachmentId}`)
  return data
}

export async function sendChatMessage(payload: Record<string, unknown>) {
  const { data } = await api.post('/chat/message', payload)
  return data
}

export async function listScriptFeatureSets() {
  const { data } = await api.get('/script/feature-sets')
  return data
}

export async function createScriptFeatureSet(payload: Record<string, unknown>) {
  const { data } = await api.post('/script/feature-sets', payload)
  return data
}

export async function updateScriptFeatureSet(featureSetId: string, payload: Record<string, unknown>) {
  const { data } = await api.put(`/script/feature-sets/${featureSetId}`, payload)
  return data
}

export async function deleteScriptFeatureSet(featureSetId: string) {
  const { data } = await api.delete(`/script/feature-sets/${featureSetId}`)
  return data
}

export async function rerunScriptFeatureSet(featureSetId: string) {
  const { data } = await api.post(`/script/feature-sets/${featureSetId}/rerun`)
  return data
}

export function downloadUrl(path: string) {
  return `${api.defaults.baseURL}${path}`
}
