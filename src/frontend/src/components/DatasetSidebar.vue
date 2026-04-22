<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import DataTable from './DataTable.vue'
import ParamField from './ParamField.vue'
import { useI18n } from '../i18n'
import { useWorkspaceStore } from '../stores/workspace'

const store = useWorkspaceStore()
const { t } = useI18n()
const uploadRef = ref()
const selectedFiles = ref<File[]>([])
const processing = reactive({
  clip_enabled: true,
  clip_threshold: 0,
  roi_enabled: false,
  roi_bounds: [200, 600, 250, 800],
})
const selectedRemoval = reactive({ name: '' })
const fileSummaryTitle = computed(() => t('Files: {files} | Samples: {samples}', {
  files: store.workspace?.uploaded_files?.length || 0,
  samples: store.workspace?.dataset_count || 0,
}))

function onUploadChange(_uploadFile: any, uploadFiles: any[]) {
  selectedFiles.value = uploadFiles.map(item => item.raw).filter(Boolean)
}

async function loadSelectedFiles() {
  if (!selectedFiles.value.length) return
  await store.upload(selectedFiles.value)
  selectedFiles.value = []
  uploadRef.value?.clearFiles?.()
}

async function applyProcessing() {
  await store.saveProcessing(processing)
}
</script>

<template>
  <div class="sidebar-panel">
    <div class="panel-title">{{ t('Data Files') }}</div>
    <p class="field-help">{{ t('Upload EEM data files (`.csv`, `.txt`, `.dat`). Standard CSV layout: first row = excitation wavelengths, first column = emission wavelengths. You can add more later, remove selected files, or clear all.') }}</p>
    <el-upload ref="uploadRef" :show-file-list="false" drag action="#" :auto-upload="false" multiple :on-change="onUploadChange">
      <div>{{ t('Drop files here or click to upload') }}</div>
    </el-upload>
    <p class="field-help" v-if="selectedFiles.length">{{ t('Selected files ready to load: {count}', { count: selectedFiles.length }) }}</p>
    <el-progress v-if="store.uploadProgress > 0" :percentage="store.uploadProgress" :indeterminate="store.loading && store.uploadProgress < 100" class="progress-block" />
    <div class="control-bar compact">
      <el-button type="primary" :disabled="!selectedFiles.length || store.loading" @click="loadSelectedFiles">{{ t('Load Data') }}</el-button>
      <el-button @click="store.refresh">{{ t('Refresh') }}</el-button>
      <el-button type="danger" plain @click="store.clearFiles">{{ t('Clear All') }}</el-button>
    </div>
    <el-alert
      :title="fileSummaryTitle"
      type="info"
      show-icon
    />
    <DataTable
      :rows="store.workspace?.uploaded_files || []"
      :columns="['name', 'size_kb']"
      empty-text="No files uploaded."
    />
    <div class="control-bar compact">
      <el-select v-model="selectedRemoval.name" :placeholder="t('Select a file to remove')" style="width: 100%">
        <el-option
          v-for="file in store.workspace?.uploaded_files || []"
          :key="file.name"
          :label="`${file.name} (${file.size_kb} KB)`"
          :value="file.name"
        />
      </el-select>
      <el-button :disabled="!selectedRemoval.name" type="danger" plain @click="store.removeFile(selectedRemoval.name); selectedRemoval.name = ''">{{ t('Remove Selected') }}</el-button>
    </div>

    <el-divider />

    <div class="panel-title">{{ t('Processing') }}</div>
    <el-progress v-if="store.processingBusy || store.processingProgress > 0" :percentage="store.processingProgress" :indeterminate="store.processingBusy && store.processingProgress < 100" class="progress-block" />
    <el-form label-position="top" class="sidebar-form">
      <el-card shadow="never" class="setting-card">
        <template #header>{{ t('Clip negatives') }}</template>
        <p class="field-help">{{ t('Replace negative fluorescence values with the threshold below.') }}</p>
        <ParamField :label="t('Enable clipping')" :tip="t('When enabled, fluorescence values below the threshold are clipped to the threshold value.')">
          <el-switch v-model="processing.clip_enabled" :active-text="t('Enable clip')" />
        </ParamField>
        <ParamField :label="t('Clip threshold')" :tip="t('Numeric threshold applied during negative value clipping.')">
          <el-input-number v-model="processing.clip_threshold" :step="0.1" />
        </ParamField>
      </el-card>

      <el-card shadow="never" class="setting-card">
        <template #header>{{ t('ROI') }}</template>
        <p class="field-help">{{ t('Restrict the downstream analysis region in Ex/Em space.') }}</p>
        <ParamField :label="t('Enable ROI')" :tip="t('Enable or disable the region-of-interest crop for downstream analysis.')">
          <el-switch v-model="processing.roi_enabled" :active-text="t('Enable ROI')" />
        </ParamField>
        <div class="roi-grid">
          <el-input-number v-model="processing.roi_bounds[0]" />
          <el-input-number v-model="processing.roi_bounds[1]" />
          <el-input-number v-model="processing.roi_bounds[2]" />
          <el-input-number v-model="processing.roi_bounds[3]" />
        </div>
      </el-card>

      <el-button type="primary" @click="applyProcessing">{{ t('Apply Processing') }}</el-button>
    </el-form>
  </div>
</template>
