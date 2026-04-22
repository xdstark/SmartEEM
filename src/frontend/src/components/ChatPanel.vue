<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { useI18n } from '../i18n'
import { useChatStore } from '../stores/chat'
import type { AIContextBlockPayload } from '../types'

const chat = useChatStore()
const { t } = useI18n()
const renameDraft = ref('')
const draftInput = ref('')
const messagesHost = ref<HTMLElement | null>(null)
const currentSession = computed(() => chat.currentSession)

/** Include selected block IDs even if the last context refresh failed, so checkboxes stay in sync. */
const contextBlocksForSelector = computed(() => {
  const base = [...(chat.availableContextBlocks || [])]
  const seen = new Set(base.map(b => b.block_id))
  for (const id of chat.selectedBlockIds) {
    if (id && !seen.has(id)) {
      seen.add(id)
      const orphan: AIContextBlockPayload = {
        block_id: id,
        block_type: 'analysis_result',
        source_module: 'SmartEEM',
        title: id,
        scope_region: 'full',
        summary_text: '',
      }
      base.push(orphan)
    }
  }
  return base
})

function escapeHtml(value: string) {
  return value
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;')
}

function renderMarkdown(text: string) {
  let html = escapeHtml(text)
  html = html.replace(/```([\s\S]*?)```/g, (_match, code) => `<pre><code>${code.trim()}</code></pre>`)
  html = html.replace(/^### (.*)$/gm, '<h3>$1</h3>')
  html = html.replace(/^## (.*)$/gm, '<h2>$1</h2>')
  html = html.replace(/^# (.*)$/gm, '<h1>$1</h1>')
  html = html.replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
  html = html.replace(/\*(.+?)\*/g, '<em>$1</em>')
  html = html.replace(/`([^`]+)`/g, '<code>$1</code>')
  html = html.replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g, '<a href="$2" target="_blank" rel="noopener noreferrer">$1</a>')
  html = html.replace(/^- (.*)$/gm, '<li>$1</li>')
  html = html.replace(/(<li>.*<\/li>)/gs, '<ul>$1</ul>')
  html = html
    .split(/\n{2,}/)
    .map(block => {
      if (/^\s*<(h\d|pre|ul)/.test(block)) return block
      return `<p>${block.replace(/\n/g, '<br />')}</p>`
    })
    .join('')
  return html
}

function syncDraftFromStore() {
  draftInput.value = chat.draftInputBySession[chat.currentSessionId] || ''
}

function persistDraft() {
  if (!chat.currentSessionId) return
  chat.draftInputBySession[chat.currentSessionId] = draftInput.value
}

async function scrollMessagesToBottom() {
  await nextTick()
  const host = messagesHost.value
  if (!host) return
  host.scrollTop = host.scrollHeight
}

async function onAttachmentUpload(uploadFile: any) {
  if (!uploadFile.raw) return
  await chat.addAttachment(uploadFile.raw)
  ElMessage.success(t('Attachment uploaded to current session.'))
  await scrollMessagesToBottom()
}

async function sendMessage() {
  persistDraft()
  if (!draftInput.value.trim()) return
  await chat.send()
  syncDraftFromStore()
  await scrollMessagesToBottom()
}

async function renameSession() {
  if (!currentSession.value) return
  renameDraft.value = currentSession.value.title
  try {
    await ElMessageBox.prompt(t('Enter a new title for the current AI session.'), t('Rename Session'), {
      inputValue: renameDraft.value,
      confirmButtonText: t('Rename'),
      cancelButtonText: t('Cancel'),
    }).then(async ({ value }) => {
      await chat.renameCurrentSession(value)
      ElMessage.success(t('Session renamed.'))
    })
  } catch {
    // cancelled
  }
}

async function switchSession(sessionId: string) {
  persistDraft()
  await chat.setCurrentSession(String(sessionId || ''))
  syncDraftFromStore()
  await scrollMessagesToBottom()
}

watch(
  () => chat.currentSessionId,
  () => {
    syncDraftFromStore()
  },
  { immediate: true },
)

watch(
  () => currentSession.value?.messages.length || 0,
  async () => {
    await scrollMessagesToBottom()
  },
)

onMounted(async () => {
  await chat.refreshAll()
  syncDraftFromStore()
  await scrollMessagesToBottom()
})
</script>

<template>
  <div class="chat-panel chat-panel-focused">
    <div class="chat-header">
      <div>
        <div class="panel-title">{{ t('AI Copilot') }}</div>
        <p class="field-help">{{ t('Use Doubao to interpret SmartEEM results, session files, images, and selected analysis context.') }}</p>
      </div>
      <el-button size="small" type="primary" plain @click="chat.newSession">{{ t('New Session') }}</el-button>
    </div>

    <el-card class="result-table">
      <template #header>
        <div class="chat-section-header">
          <div class="panel-title-small">{{ t('Sessions') }}</div>
          <div class="download-row">
            <el-button size="small" @click="renameSession">{{ t('Rename') }}</el-button>
            <el-button size="small" @click="chat.duplicateCurrentSession">{{ t('Duplicate') }}</el-button>
            <el-button size="small" @click="chat.clearCurrentSession">{{ t('Clear') }}</el-button>
            <el-button size="small" type="danger" plain @click="chat.deleteCurrentSession">{{ t('Delete') }}</el-button>
          </div>
        </div>
      </template>
      <el-select
        :model-value="chat.currentSessionId"
        style="width: 100%"
        filterable
        :placeholder="t('Select an AI session')"
        @update:model-value="switchSession(String($event || ''))"
      >
        <el-option
          v-for="session in chat.sessions"
          :key="session.session_id"
          :label="session.title"
          :value="session.session_id"
        />
      </el-select>
      <div v-if="currentSession" class="chat-session-meta">
        <el-tag size="small" :type="currentSession.web_enabled ? 'warning' : 'info'">
          {{ currentSession.web_enabled ? t('Web Search Enabled') : t('Project-Only Mode') }}
        </el-tag>
        <span class="field-help">{{ t('Messages: {count}', { count: currentSession.messages.length }) }}</span>
      </div>
    </el-card>

    <el-collapse class="chat-collapsed-sections">
      <el-collapse-item name="connection" :title="t('Connection Settings')">
        <div class="chat-config-grid">
          <el-input
            v-model="chat.apiKey"
            type="password"
            :placeholder="t('Enter your Doubao API Key')"
            show-password
          />
          <el-input
            v-model="chat.endpointId"
            :placeholder="t('Enter your Doubao Endpoint ID / Model')"
          />
        </div>
      </el-collapse-item>
      <el-collapse-item name="context" :title="t('Context Selector')">
        <el-checkbox-group :model-value="chat.selectedBlockIds" class="checkbox-grid" @change="chat.setSelectedBlocks($event as string[])">
          <el-checkbox v-for="block in contextBlocksForSelector" :key="block.block_id" :label="block.block_id">
            {{ block.title }}
          </el-checkbox>
        </el-checkbox-group>
        <div v-if="chat.currentTransientBlocks.length" class="result-table">
          <div class="panel-title-small">{{ t('Transient Context') }}</div>
          <el-tag
            v-for="block in chat.currentTransientBlocks"
            :key="block.block_id"
            closable
            class="chat-block-tag"
            @close="chat.removeTransientContextBlock(block.block_id)"
          >
            {{ block.title }}
          </el-tag>
        </div>
      </el-collapse-item>
    </el-collapse>

    <div ref="messagesHost" class="chat-messages auto-scroll">
      <div
        v-for="(message, index) in currentSession?.messages || []"
        :key="`${message.role}-${index}`"
        :class="['chat-bubble', message.role]"
      >
        <strong>{{ message.role === 'assistant' ? t('SmartEEM AI') : t('User') }}</strong>
        <div class="chat-message-content markdown-body" v-html="renderMarkdown(message.content)" />
        <div v-if="message.evidence_cards?.length" class="chat-evidence-list">
          <el-card v-for="(card, cardIndex) in message.evidence_cards" :key="`${index}-${cardIndex}`" class="chat-evidence-card">
            <div class="panel-title-small">{{ card.source_label }}</div>
            <div class="field-help">{{ card.module_name }} · {{ card.scope }}</div>
            <div class="field-help">{{ card.confidence_note }}</div>
          </el-card>
        </div>
      </div>
    </div>

    <div class="chat-composer">
      <div class="chat-composer-toolbar">
        <el-upload :auto-upload="false" :show-file-list="false" action="#" :on-change="onAttachmentUpload">
          <el-button size="small">{{ t('Attach File / Image') }}</el-button>
        </el-upload>
        <el-switch
          :model-value="chat.webEnabled"
          :active-text="t('Web Search')"
          :inactive-text="t('Project Only')"
          @update:model-value="chat.setWebEnabled(Boolean($event))"
        />
      </div>

      <div v-if="chat.currentAttachments.length" class="chat-inline-attachments">
        <el-tag
          v-for="attachment in chat.currentAttachments"
          :key="attachment.attachment_id"
          closable
          class="chat-inline-attachment-tag"
          @close="chat.removeAttachment(attachment.attachment_id)"
        >
          {{ attachment.name }}
        </el-tag>
      </div>

      <el-alert v-if="chat.error" :title="chat.error" type="error" :closable="false" show-icon class="info-tip" />
      <el-input
        v-model="draftInput"
        type="textarea"
        :rows="5"
        resize="vertical"
        :placeholder="t('Ask SmartEEM AI to interpret selected results, compare samples, or use attached files and images.')"
        @blur="persistDraft"
      />
      <el-button type="primary" class="prominent-download-button" :loading="chat.sending" @click="sendMessage">{{ t('Send to Doubao Copilot') }}</el-button>
    </div>
  </div>
</template>
