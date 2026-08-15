// stores/comparison.js
import { defineStore } from 'pinia'
import { isDemoMode } from '@/config/runtime'
import { createDemoComparisonResult } from '@/mocks/data'

// stores/comparison.js
export const useComparisonStore = defineStore('comparison', {
  state: () => ({
    jobResult: isDemoMode ? createDemoComparisonResult() : null,
    shouldConfirm: false
  }),
  actions: {
    setJobResult(payload) {
      this.jobResult = payload
      this.shouldConfirm = true
      // this.setupUnloadProtection()
    },
    clearJobResult() {
      this.jobResult = null
      this.shouldConfirm = false
    },
    setupUnloadProtection() {
      // 处理页面刷新/关闭
      const handler = (e) => {
        if (this.shouldConfirm) {
          e.preventDefault()
          return e.returnValue = '您有未保存的更改，确定要离开吗？'
        }
      }

      window.addEventListener('beforeunload', handler)
      return () => window.removeEventListener('beforeunload', handler)
    }
  }
})
