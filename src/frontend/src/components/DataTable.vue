<script setup lang="ts">
import { computed, ref, watch, onMounted } from 'vue'
import { QuestionFilled } from '@element-plus/icons-vue'
import { useI18n } from '../i18n'
import { fetchFeatureMetadata } from '../api'

const props = defineProps<{
  rows: Record<string, unknown>[]
  columns?: string[]
  defaultPageSize?: number
  pageSizeOptions?: number[]
  emptyText?: string
}>()

const { t } = useI18n()

const currentPage = ref(1)
const pageSize = ref(props.defaultPageSize || 10)
const sortKey = ref('')
const sortOrder = ref<'ascending' | 'descending' | ''>('')
const featureMeta = ref<Record<string, { name: string; formula: string; citation: string; interpretation: string }>>({})

onMounted(async () => {
  try {
    featureMeta.value = await fetchFeatureMetadata()
  } catch { /* metadata is optional */ }
})

function tooltipFor(column: string): string {
  const meta = featureMeta.value[column]
  if (!meta) return ''
  return `${meta.name}\n${meta.formula}\n${meta.citation}\n${meta.interpretation}`
}

const tableColumns = computed(() => props.columns?.length ? props.columns : Object.keys(props.rows[0] || {}))

const sortedRows = computed(() => {
  const rows = [...props.rows]
  if (!sortKey.value || !sortOrder.value) {
    return rows
  }
  return rows.sort((left, right) => {
    const a = left[sortKey.value]
    const b = right[sortKey.value]
    if (typeof a === 'number' && typeof b === 'number') {
      return sortOrder.value === 'ascending' ? a - b : b - a
    }
    return sortOrder.value === 'ascending'
      ? String(a ?? '').localeCompare(String(b ?? ''))
      : String(b ?? '').localeCompare(String(a ?? ''))
  })
})

const pagedRows = computed(() => {
  const start = (currentPage.value - 1) * pageSize.value
  return sortedRows.value.slice(start, start + pageSize.value)
})

function formatCell(_row: Record<string, unknown>, _column: unknown, value: unknown) {
  return typeof value === 'number' ? value.toFixed(2) : value
}

function onSortChange(payload: { prop?: string; order?: 'ascending' | 'descending' | null }) {
  sortKey.value = payload.prop || ''
  sortOrder.value = payload.order || ''
}

watch(() => props.rows, () => {
  currentPage.value = 1
})
</script>

<template>
  <div class="table-shell">
    <div class="table-toolbar">
      <div class="table-meta">{{ t('Rows: {count}', { count: rows.length }) }}</div>
      <div class="table-toolbar-right">
        <span class="field-help">{{ t('Rows per page') }}</span>
        <el-select v-model="pageSize" style="width: 100px">
          <el-option v-for="size in pageSizeOptions || [10, 20, 50, 100]" :key="size" :label="String(size)" :value="size" />
        </el-select>
      </div>
    </div>
    <el-table
      :data="pagedRows"
      class="result-table"
      stripe
      border
      :empty-text="t(emptyText || 'No rows available.')"
      @sort-change="onSortChange"
    >
      <el-table-column
        v-for="column in tableColumns"
        :key="column"
        :prop="column"
        :formatter="formatCell"
        min-width="120"
        sortable="custom"
        show-overflow-tooltip
      >
        <template #header>
          <span>{{ t(column) }}</span>
          <el-tooltip v-if="featureMeta[column]" placement="top" :show-after="200">
            <template #content>
              <div style="max-width:360px;line-height:1.5">
                <div style="font-weight:700;margin-bottom:4px">{{ featureMeta[column].name }}</div>
                <div><b>Formula:</b> {{ featureMeta[column].formula }}</div>
                <div style="margin-top:2px"><b>Citation:</b> {{ featureMeta[column].citation }}</div>
                <div style="margin-top:2px"><b>Interpretation:</b> {{ featureMeta[column].interpretation }}</div>
              </div>
            </template>
            <el-icon style="margin-left:3px;vertical-align:middle;cursor:help;color:var(--el-color-info)"><QuestionFilled /></el-icon>
          </el-tooltip>
        </template>
      </el-table-column>
    </el-table>
    <div v-if="rows.length > pageSize" class="table-pagination">
      <el-pagination
        v-model:current-page="currentPage"
        v-model:page-size="pageSize"
        background
        layout="total, prev, pager, next"
        :total="rows.length"
      />
    </div>
  </div>
</template>
