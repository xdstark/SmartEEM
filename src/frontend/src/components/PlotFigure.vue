<script setup lang="ts">
import Plotly from 'plotly.js-dist-min'
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { useAppearanceStore } from '../stores/appearance'

const props = defineProps<{
  data: any[]
  layout?: Record<string, unknown>
  height?: number
}>()

const host = ref<HTMLDivElement | null>(null)
const appearance = useAppearanceStore()

const resolvedLayout = computed(() => {
  const title = props.layout?.title
  const titleObject =
    typeof title === 'string'
      ? {
          text: `<b>${title}</b>`,
          x: 0,
          xanchor: 'left',
          font: { size: Math.round(appearance.titleFontSize * 1.5) },
        }
      : {
          ...(title as Record<string, unknown> || {}),
          text: title && typeof title === 'object' && 'text' in title ? `<b>${String((title as any).text)}</b>` : undefined,
          x: 0,
          xanchor: 'left',
          font: {
            size: Math.round(appearance.titleFontSize * 1.5),
            ...(title && typeof title === 'object' && 'font' in title ? (title as any).font : {}),
          },
        }
  return {
    ...(props.layout || {}),
    template: appearance.plotTemplate,
    font: { family: appearance.fontFamily, size: appearance.baseFontSize },
    title: titleObject,
    xaxis: { title: { font: { size: appearance.axisFontSize } }, ...(props.layout?.xaxis as Record<string, unknown> || {}) },
    yaxis: { title: { font: { size: appearance.axisFontSize } }, ...(props.layout?.yaxis as Record<string, unknown> || {}) },
    margin: { t: 90, l: 60, r: 30, b: 60, ...(props.layout?.margin as Record<string, unknown> || {}) },
  }
})

async function render() {
  await nextTick()
  if (!host.value) return
  await Plotly.react(host.value, props.data, resolvedLayout.value)
}

onMounted(render)
watch(() => [props.data, resolvedLayout.value, appearance.plotTemplate, appearance.colorScale, appearance.baseFontSize, appearance.titleFontSize, appearance.axisFontSize], render, { deep: true })
</script>

<template>
  <div ref="host" class="plot-host" :style="{ minHeight: `${props.height || 420}px` }"></div>
</template>
