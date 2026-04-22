<script setup lang="ts">
import { storeToRefs } from 'pinia'
import { useI18n } from '../i18n'
import { useAppearanceStore } from '../stores/appearance'

const props = defineProps<{ visible: boolean }>()
const emits = defineEmits<{ (e: 'update:visible', value: boolean): void }>()
const store = useAppearanceStore()
const { t } = useI18n()
const { uiTheme, primaryColor, plotTemplate, colorScale, fontFamily, baseFontSize, titleFontSize, axisFontSize } = storeToRefs(store)

function close() {
  emits('update:visible', false)
}

function apply() {
  store.applyUiTheme()
}
</script>

<template>
  <el-drawer :model-value="props.visible" :title="t('Appearance')" size="380px" @close="close">
    <el-form label-position="top">
      <el-divider>{{ t('UI Theme') }}</el-divider>
      <el-radio-group v-model="uiTheme" @change="apply">
        <el-radio-button label="light">{{ t('Light') }}</el-radio-button>
        <el-radio-button label="dark">{{ t('Dark') }}</el-radio-button>
        <el-radio-button label="scientific">{{ t('Scientific') }}</el-radio-button>
      </el-radio-group>
      <el-color-picker v-model="primaryColor" @change="apply" />
      <el-divider>{{ t('Plot Theme') }}</el-divider>
      <el-select v-model="plotTemplate">
        <el-option label="plotly_white" value="plotly_white" />
        <el-option label="plotly_dark" value="plotly_dark" />
        <el-option label="ggplot2" value="ggplot2" />
      </el-select>
      <el-select v-model="colorScale" style="margin-top: 12px">
        <el-option label="Viridis" value="Viridis" />
        <el-option label="Cividis" value="Cividis" />
        <el-option label="RdBu" value="RdBu" />
      </el-select>
      <el-input v-model="fontFamily" style="margin-top: 12px" />
      <el-slider v-model="baseFontSize" :min="10" :max="22" show-input />
      <el-slider v-model="titleFontSize" :min="12" :max="30" show-input />
      <el-slider v-model="axisFontSize" :min="10" :max="24" show-input />
    </el-form>
  </el-drawer>
</template>
