import { defineStore } from 'pinia'
import {
  clearChatSession,
  createChatSession,
  deleteChatAttachment,
  deleteChatSession,
  duplicateChatSession,
  fetchChatContextBlocks,
  fetchChatSessions,
  sendChatMessage,
  updateChatSession,
  uploadChatAttachment,
} from '../api'
import type { AIContextBlockPayload, ChatAttachmentPayload, ChatSessionPayload } from '../types'

function unique(values: string[]) {
  return Array.from(new Set(values.filter(Boolean)))
}

function sanitizeAttachment(attachment: ChatAttachmentPayload) {
  const { storage_path: _storagePath, ...payload } = attachment as ChatAttachmentPayload & { storage_path?: string }
  return payload
}

export const useChatStore = defineStore('chat', {
  state: () => ({
    apiKey: '',
    endpointId: '',
    sessions: [] as ChatSessionPayload[],
    currentSessionId: '' as string,
    availableContextBlocks: [] as AIContextBlockPayload[],
    attachmentsBySession: {} as Record<string, ChatAttachmentPayload[]>,
    draftInputBySession: {} as Record<string, string>,
    transientContextBlocksBySession: {} as Record<string, AIContextBlockPayload[]>,
    loading: false,
    sending: false,
    error: '',
  }),
  getters: {
    currentSession(state) {
      return state.sessions.find((item) => item.session_id === state.currentSessionId) || null
    },
    currentAttachments(state): ChatAttachmentPayload[] {
      return state.attachmentsBySession[state.currentSessionId] || []
    },
    currentTransientBlocks(state): AIContextBlockPayload[] {
      return state.transientContextBlocksBySession[state.currentSessionId] || []
    },
    selectedBlockIds(state): string[] {
      return state.sessions.find((item) => item.session_id === state.currentSessionId)?.selected_block_ids || []
    },
    webEnabled(state): boolean {
      return Boolean(state.sessions.find((item) => item.session_id === state.currentSessionId)?.web_enabled)
    },
  },
  actions: {
    _hydrateSessions(data: any) {
      const sessions = Array.isArray(data?.sessions) ? data.sessions : []
      this.sessions = sessions
      this.currentSessionId = data?.active_session_id || sessions[0]?.session_id || ''
      this.availableContextBlocks = Array.isArray(data?.context_blocks) ? data.context_blocks : this.availableContextBlocks
      const grouped: Record<string, ChatAttachmentPayload[]> = {}
      for (const attachment of Array.isArray(data?.attachments) ? data.attachments : []) {
        const sessionId = String(attachment.session_id || '')
        if (!grouped[sessionId]) grouped[sessionId] = []
        grouped[sessionId].push(attachment)
      }
      this.attachmentsBySession = grouped
      for (const session of this.sessions) {
        if (!(session.session_id in this.draftInputBySession)) {
          this.draftInputBySession[session.session_id] = ''
        }
        if (!(session.session_id in this.transientContextBlocksBySession)) {
          this.transientContextBlocksBySession[session.session_id] = []
        }
      }
    },
    async refreshAll() {
      this.loading = true
      try {
        const [sessionData, blockData] = await Promise.all([fetchChatSessions(), fetchChatContextBlocks()])
        this._hydrateSessions({ ...sessionData, context_blocks: blockData.blocks })
      } finally {
        this.loading = false
      }
    },
    async newSession() {
      const data = await createChatSession({})
      await this.refreshAll()
      this.currentSessionId = data.active_session_id || data.session?.session_id || this.currentSessionId
    },
    async renameCurrentSession(title: string) {
      if (!this.currentSessionId) return
      await updateChatSession(this.currentSessionId, { title })
      await this.refreshAll()
    },
    async duplicateCurrentSession() {
      if (!this.currentSessionId) return
      const data = await duplicateChatSession(this.currentSessionId)
      await this.refreshAll()
      this.currentSessionId = data.active_session_id || data.session?.session_id || this.currentSessionId
    },
    async clearCurrentSession() {
      if (!this.currentSessionId) return
      await clearChatSession(this.currentSessionId)
      await this.refreshAll()
    },
    async deleteCurrentSession() {
      if (!this.currentSessionId) return
      const data = await deleteChatSession(this.currentSessionId)
      await this.refreshAll()
      this.currentSessionId = data.active_session_id || this.sessions[0]?.session_id || ''
    },
    async setCurrentSession(sessionId: string) {
      this.currentSessionId = sessionId
      await updateChatSession(sessionId, {})
    },
    async setSelectedBlocks(blockIds: string[]) {
      if (!this.currentSessionId) return
      await updateChatSession(this.currentSessionId, { selected_block_ids: unique(blockIds) })
      const session = this.sessions.find((item) => item.session_id === this.currentSessionId)
      if (session) session.selected_block_ids = unique(blockIds)
    },
    async toggleBlock(blockId: string) {
      const current = this.selectedBlockIds
      const next = current.includes(blockId) ? current.filter((item) => item !== blockId) : [...current, blockId]
      await this.setSelectedBlocks(next)
    },
    async addContextBlock(blockId: string) {
      try {
        await this.refreshAll()
      } catch {
        // Still record selection; context list can be stale until next successful refresh.
      }
      const next = unique([...this.selectedBlockIds, blockId])
      await this.setSelectedBlocks(next)
    },
    upsertTransientContextBlock(block: AIContextBlockPayload) {
      if (!this.currentSessionId) return
      const current = this.transientContextBlocksBySession[this.currentSessionId] || []
      const next = current.filter((item) => item.block_id !== block.block_id)
      next.push(block)
      this.transientContextBlocksBySession[this.currentSessionId] = next
    },
    removeTransientContextBlock(blockId: string) {
      if (!this.currentSessionId) return
      this.transientContextBlocksBySession[this.currentSessionId] = (this.transientContextBlocksBySession[this.currentSessionId] || []).filter(
        (item) => item.block_id !== blockId,
      )
    },
    async setWebEnabled(enabled: boolean) {
      if (!this.currentSessionId) return
      await updateChatSession(this.currentSessionId, { web_enabled: enabled })
      const session = this.sessions.find((item) => item.session_id === this.currentSessionId)
      if (session) session.web_enabled = enabled
    },
    async addAttachment(file: File) {
      if (!this.currentSessionId) {
        await this.newSession()
      }
      const data = await uploadChatAttachment(this.currentSessionId, file)
      const current = this.attachmentsBySession[this.currentSessionId] || []
      this.attachmentsBySession[this.currentSessionId] = [...current, data.attachment]
      const session = this.sessions.find((item) => item.session_id === this.currentSessionId)
      if (session && !session.attachment_ids.includes(data.attachment.attachment_id)) {
        session.attachment_ids.push(data.attachment.attachment_id)
      }
    },
    async removeAttachment(attachmentId: string) {
      await deleteChatAttachment(attachmentId)
      for (const [sessionId, attachments] of Object.entries(this.attachmentsBySession)) {
        this.attachmentsBySession[sessionId] = attachments.filter((item) => item.attachment_id !== attachmentId)
      }
      const session = this.currentSession
      if (session) {
        session.attachment_ids = session.attachment_ids.filter((item) => item !== attachmentId)
      }
    },
    async send(transientContextBlocks: Record<string, unknown>[] = []) {
      if (!this.currentSessionId) {
        await this.newSession()
      }
      const session = this.currentSession
      const message = (this.draftInputBySession[this.currentSessionId] || '').trim()
      if (!session || !message) return
      this.sending = true
      this.error = ''
      try {
        const data = await sendChatMessage({
          api_key: this.apiKey,
          model_id: this.endpointId,
          session_id: this.currentSessionId,
          message,
          selected_block_ids: session.selected_block_ids,
          attachment_ids: session.attachment_ids,
          web_enabled: session.web_enabled,
          transient_context_blocks: [...this.currentTransientBlocks, ...transientContextBlocks],
          chat_state: this.exportState(),
        })
        const nextSession = data.session as ChatSessionPayload
        this.sessions = this.sessions.map((item) => (item.session_id === nextSession.session_id ? nextSession : item))
        if (!this.sessions.some((item) => item.session_id === nextSession.session_id)) {
          this.sessions.unshift(nextSession)
        }
        this.currentSessionId = nextSession.session_id
        this.draftInputBySession[this.currentSessionId] = ''
      } catch (error: any) {
        this.error = error?.response?.data?.detail || error?.message || 'Failed to contact Doubao.'
        throw error
      } finally {
        this.sending = false
      }
    },
    exportState() {
      const attachmentsBySession = Object.fromEntries(
        Object.entries(this.attachmentsBySession).map(([sessionId, attachments]) => [
          sessionId,
          attachments.map((attachment) => sanitizeAttachment(attachment)),
        ]),
      )
      return {
        endpointId: this.endpointId,
        sessions: this.sessions,
        currentSessionId: this.currentSessionId,
        availableContextBlocks: this.availableContextBlocks,
        attachmentsBySession,
        draftInputBySession: this.draftInputBySession,
        transientContextBlocksBySession: this.transientContextBlocksBySession,
      }
    },
    importState(payload: Record<string, any> = {}) {
      this.endpointId = payload.endpointId || ''
      this.sessions = Array.isArray(payload.sessions) ? payload.sessions : []
      this.currentSessionId = payload.currentSessionId || this.sessions[0]?.session_id || ''
      this.availableContextBlocks = Array.isArray(payload.availableContextBlocks) ? payload.availableContextBlocks : []
      this.attachmentsBySession = payload.attachmentsBySession || {}
      this.draftInputBySession = payload.draftInputBySession || {}
      this.transientContextBlocksBySession = payload.transientContextBlocksBySession || {}
      for (const session of this.sessions) {
        if (!(session.session_id in this.draftInputBySession)) {
          this.draftInputBySession[session.session_id] = ''
        }
        if (!(session.session_id in this.transientContextBlocksBySession)) {
          this.transientContextBlocksBySession[session.session_id] = []
        }
      }
    },
  },
})
