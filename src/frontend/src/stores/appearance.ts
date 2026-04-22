import { defineStore } from 'pinia'
import type { AppearanceState } from '../types'

function detectLocale() {
  if (typeof window === 'undefined') return 'en'
  const stored = window.localStorage.getItem('smarteem-locale')
  if (stored?.toLowerCase().startsWith('zh')) return 'zh-CN'
  if (stored === 'en') return 'en'
  return 'en'
}

export const useAppearanceStore = defineStore('appearance', {
  state: (): AppearanceState => ({
    locale: detectLocale(),
    uiTheme: 'scientific',
    primaryColor: '#1b4332',
    plotTemplate: 'plotly_white',
    colorScale: 'Viridis',
    fontFamily: 'Avenir, Helvetica, Arial, sans-serif',
    baseFontSize: 13,
    titleFontSize: 18,
    axisFontSize: 13,
  }),
  actions: {
    applyUiTheme() {
      const root = document.documentElement
      root.dataset.theme = this.uiTheme
      root.lang = this.locale
      root.style.setProperty('--smarteem-primary', this.primaryColor)
      if (typeof window !== 'undefined') {
        window.localStorage.setItem('smarteem-locale', this.locale)
      }
    },
    exportState() {
      return {
        locale: this.locale,
        uiTheme: this.uiTheme,
        primaryColor: this.primaryColor,
        plotTemplate: this.plotTemplate,
        colorScale: this.colorScale,
        fontFamily: this.fontFamily,
        baseFontSize: this.baseFontSize,
        titleFontSize: this.titleFontSize,
        axisFontSize: this.axisFontSize,
      }
    },
    importState(payload: Record<string, any> = {}) {
      this.locale = payload.locale || this.locale
      this.uiTheme = payload.uiTheme || this.uiTheme
      this.primaryColor = payload.primaryColor || this.primaryColor
      this.plotTemplate = payload.plotTemplate || this.plotTemplate
      this.colorScale = payload.colorScale || this.colorScale
      this.fontFamily = payload.fontFamily || this.fontFamily
      this.baseFontSize = Number(payload.baseFontSize || this.baseFontSize)
      this.titleFontSize = Number(payload.titleFontSize || this.titleFontSize)
      this.axisFontSize = Number(payload.axisFontSize || this.axisFontSize)
      this.applyUiTheme()
    },
  },
})
