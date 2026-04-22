<script setup lang="ts">
import { useAppearanceStore } from '../stores/appearance'
import { useI18n } from '../i18n'

defineProps<{
  title: string
  projectName?: string
  projectDirty?: boolean
  lastSavedAt?: string | null
}>()

const emits = defineEmits<{
  (e: 'new-project'): void
  (e: 'open-project'): void
  (e: 'save-project'): void
  (e: 'save-as-project'): void
  (e: 'restore-project'): void
  (e: 'report'): void
  (e: 'appearance'): void
  (e: 'help'): void
  (e: 'about'): void
}>()

const appearance = useAppearanceStore()
const { locale, t } = useI18n()

function formatSavedAt(value?: string | null) {
  if (!value) return t('Not saved yet')
  const date = new Date(value)
  const language = locale.value === 'zh-CN' ? 'zh-CN' : 'en-US'
  return t('Last saved: {value}', { value: date.toLocaleString(language) })
}
</script>

<template>
  <div class="top-nav">
    <div class="brand-block">
      <div class="brand-row">
        <div class="brand-title">{{ title }}</div>
        <div class="brand-logo" aria-hidden="true">
          <svg viewBox="0 0 72 72" class="brand-logo-svg">
            <defs>
              <linearGradient id="smarteemLogo" x1="0%" y1="0%" x2="100%" y2="100%">
                <stop offset="0%" stop-color="#ecfeff" />
                <stop offset="100%" stop-color="#dbeafe" />
              </linearGradient>
              <linearGradient id="eemSurfaceTop" x1="10%" y1="0%" x2="90%" y2="100%">
                <stop offset="0%" stop-color="#34d399" />
                <stop offset="55%" stop-color="#22c55e" />
                <stop offset="100%" stop-color="#0f766e" />
              </linearGradient>
              <linearGradient id="eemSurfaceFront" x1="0%" y1="0%" x2="100%" y2="100%">
                <stop offset="0%" stop-color="#0f766e" />
                <stop offset="100%" stop-color="#134e4a" />
              </linearGradient>
              <linearGradient id="eemSurfaceSide" x1="0%" y1="0%" x2="100%" y2="100%">
                <stop offset="0%" stop-color="#14b8a6" />
                <stop offset="100%" stop-color="#115e59" />
              </linearGradient>
            </defs>
            <rect x="4" y="4" width="64" height="64" rx="18" fill="url(#smarteemLogo)" />
            <ellipse cx="38" cy="58" rx="20" ry="5.5" fill="#94a3b8" opacity="0.28" />
            <polygon points="17,45 41,36 57,45 33,54" fill="url(#eemSurfaceFront)" />
            <polygon points="41,20 57,29 57,45 41,36" fill="url(#eemSurfaceSide)" />
            <path
              d="M17 29
                 C22 22, 27 21, 31 24
                 C35 27, 38 31, 42 29
                 C46 27, 50 20, 57 29
                 L57 45
                 L33 54
                 L17 45 Z"
              fill="url(#eemSurfaceTop)"
              stroke="#0f766e"
              stroke-width="1.6"
              stroke-linejoin="round"
            />
            <path d="M20 41 C26 34, 30 35, 34 39 C38 43, 43 43, 48 37 C51 34, 54 34, 56 37" fill="none" stroke="#ecfeff" stroke-width="1.8" stroke-linecap="round" opacity="0.95" />
            <path d="M18 35 C24 30, 29 29, 34 32 C39 35, 45 35, 50 30 C53 27, 55 27, 57 29" fill="none" stroke="#bbf7d0" stroke-width="1.5" stroke-linecap="round" opacity="0.9" />
            <path d="M25 27 L25 48" stroke="#d1fae5" stroke-width="1.2" opacity="0.55" />
            <path d="M33 24 L33 51" stroke="#d1fae5" stroke-width="1.2" opacity="0.55" />
            <path d="M41 23 L41 50" stroke="#d1fae5" stroke-width="1.2" opacity="0.55" />
            <path d="M49 25 L49 47" stroke="#d1fae5" stroke-width="1.2" opacity="0.55" />
            <circle cx="40" cy="30" r="3.2" fill="#fde68a" stroke="#f59e0b" stroke-width="1.2" />
            <circle cx="40" cy="30" r="1.4" fill="#fff7ed" />
          </svg>
        </div>
      </div>
      <div class="brand-meta-row compact">
        <div class="brand-subtitle">{{ projectName }}</div>
        <span :class="['project-status-badge', projectDirty ? 'dirty' : 'saved']">
          {{ projectDirty ? t('Unsaved changes') : t('Saved') }}
        </span>
        <div class="brand-caption inline">{{ formatSavedAt(lastSavedAt) }}</div>
      </div>
    </div>
    <div class="nav-actions">
      <el-button text @click="emits('new-project')">{{ t('New Project') }}</el-button>
      <el-button text @click="emits('open-project')">{{ t('Open Project') }}</el-button>
      <el-button text @click="emits('save-project')">{{ t('Save') }}</el-button>
      <el-button text @click="emits('save-as-project')">{{ t('Save As') }}</el-button>
      <el-button text @click="emits('restore-project')">{{ t('Restore Last Session') }}</el-button>
      <el-button type="primary" @click="emits('report')">{{ t('Generate Report') }}</el-button>
      <el-button text @click="emits('appearance')">{{ t('Appearance') }}</el-button>
      <el-button text @click="emits('help')">{{ t('Help') }}</el-button>
      <el-button text @click="emits('about')">{{ t('About') }}</el-button>
      <div class="locale-switch">
        <span class="brand-caption">{{ t('Language') }}</span>
        <el-select v-model="appearance.locale" size="small" style="width: 104px" @change="appearance.applyUiTheme">
          <el-option :label="t('English')" value="en" />
          <el-option :label="t('中文')" value="zh-CN" />
        </el-select>
      </div>
    </div>
  </div>
</template>
