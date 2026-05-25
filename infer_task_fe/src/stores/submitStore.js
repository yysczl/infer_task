// stores/submitStore.js
import { defineStore } from 'pinia'
import { ref } from 'vue'

export const useSubmitStore = defineStore('submit',{
    state: () => ({
        isSubmitting: false
      }),
      getters: {
        formDisabled: state => state.isSubmitting
      },
      actions: {
        handleBeforeUnload(e) {
          e.preventDefault()
          e.returnValue = ''
        },
        startSubmit() {
          this.isSubmitting = true
          this.beforeUnloadHandler = (e) => this.handleBeforeUnload(e)
          window.addEventListener('beforeunload', this.beforeUnloadHandler)
        },
        finishSubmit() {
          this.isSubmitting = false
          if (this.beforeUnloadHandler) {
            window.removeEventListener('beforeunload', this.beforeUnloadHandler)
          }
        }
      }
//   const startSubmit = () => {
//     isSubmitting.value = true
//     window.addEventListener('beforeunload', handleBeforeUnload)
//   }

//   const finishSubmit = () => {
//     isSubmitting.value = false
//     window.removeEventListener('beforeunload', handleBeforeUnload)
//   }

//   const handleBeforeUnload = (e) => {
//     e.preventDefault()
//     e.returnValue = '任务正在提交中，确定要离开吗？'
//   }

//   return { isSubmitting, startSubmit, finishSubmit }
})