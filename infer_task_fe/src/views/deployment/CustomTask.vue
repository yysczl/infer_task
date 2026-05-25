<template>
  <div class="page-container">
    <!-- 用户tag输入界面 -->
    <div v-if="!submitted" class="input-container">
      <h1 class="main-title">📋 执行任务</h1>
      <div class="tag-form">
        <h2 class="input-title">输入用户tag</h2>
        <el-input v-model="userTag" placeholder="请输入用户tag" class="large-input" @keyup.enter="handleSubmit" />
        <el-button type="primary" :disabled="!userTag" class="submit-btn" @click="handleSubmit">
          提交
        </el-button>
      </div>
    </div>

    <!-- 主界面 -->
    <div v-else class="main-interface">
      <h3>🔥 任务执行面板</h3>
      <el-card class="form-container">
        <el-form 
          :model="form" 
          :disabled="submitStore.formDisabled" 
          :class="{ 'form-disabled': submitStore.formDisabled }"
          label-width="120px" 
          label-position="left" 
          ref="taskForm"
        >
          <!-- 任务类型选择 -->
          <el-form-item label="任务类型" prop="taskType" required>
            <el-select v-model="form.taskType" placeholder="请选择任务类型" @change="handleTaskTypeChange">
              <el-option label="ttswer" value="ttswer" />
              <el-option label="sendtts" value="sendtts" />
            </el-select>
          </el-form-item>
          <!-- 设备数量 -->
          <el-form-item label="num-gpus" prop="numGpus" required>
            <el-input-number 
              v-model="form.numGpus" 
              :min="0" 
              :max="16" 
              placeholder="请输入需要的gpu数量"
            />
          </el-form-item>

          <!-- ttswer任务类型表单项 -->
          <template v-if="form.taskType === 'ttswer'">
            <!-- 输入目录 -->
            <el-form-item label="input_dir" prop="ttswer.inputDir" required>
              <el-input 
                v-model="form.ttswer.inputDir" 
                placeholder="请输入目录路径"
              />
            </el-form-item>
          </template>

          <!-- sendtts任务类型表单项 -->
          <template v-else-if="form.taskType === 'sendtts'">
            <el-form-item label="input_dir" prop="sendtts.inputDir" required>
              <el-input 
                v-model="form.sendtts.inputDir" 
                placeholder="请输入input_dir"
              />
            </el-form-item>

            <el-form-item label="langid" prop="sendtts.langId" required>
              <el-input 
                v-model="form.sendtts.langId" 
                placeholder="请输入langid"
              />
            </el-form-item>
            <el-form-item label="server" prop="sendtts.server" required>
              <el-input 
                v-model="form.sendtts.server" 
                placeholder="请输入server"
              />
            </el-form-item>
            <el-form-item label="stream" prop="sendtts.stream" required>
              <el-radio-group v-model="form.sendtts.stream">
                <el-radio :label="true">true</el-radio>
                <el-radio :label="false">false</el-radio>
              </el-radio-group>
            </el-form-item>
            <el-form-item label="max_workers" prop="sendtts.maxWorkers" required>
              <el-input 
                v-model="form.sendtts.maxWorkers" 
                placeholder="请输入max_workers"
              />
            </el-form-item>
            <el-form-item label="voice" prop="sendtts.voice" required>
              <el-input 
                v-model="form.sendtts.voice" 
                placeholder="请输入voice"
              />
            </el-form-item>
            <el-form-item label="output_dir" prop="sendtts.outputDir" required>
              <el-input 
                v-model="form.sendtts.outputDir" 
                placeholder="请输入output_dir"
              />
            </el-form-item>
          </template>

          <el-form-item class="action-buttons">
            <div class="button-group">
              <el-button 
                type="primary" 
                :loading="submitStore.isSubmitting" 
                :disabled="submitStore.formDisabled"
                @click="submitForm" 
                class="submit-btn"
              >
                立即执行
              </el-button>
              <el-button @click="resetForm" class="reset-btn">
                重置
              </el-button>
            </div>
          </el-form-item>
        </el-form>
      </el-card>
    </div>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { useSubmitStore } from '@/stores/submitStore'
import { ElMessageBox } from 'element-plus'
import { run_task } from '@/api/task'
import { useRouter } from 'vue-router'
import { userTag, submitted } from '@/utils/service.js'

const taskForm = ref(null)
const router = useRouter()
const submitStore = useSubmitStore()

// 页面加载时恢复缓存
onMounted(() => {
  const savedTag = sessionStorage.getItem('serviceUserTag')
  if (savedTag) {
    userTag.value = savedTag
    submitted.value = true
  }
})

const handleSubmit = () => {
  if (userTag.value) {
    sessionStorage.setItem('serviceUserTag', userTag.value)
    submitted.value = true
  }
}

// 表单数据
const form = ref({
  taskType: 'ttswer',
  numGpus: 1,
  ttswer: {
    inputDir: ''
  },
  sendtts: {
    inputDir: '',
    langId: '',
    server: '',
    stream: true,
    maxWorkers: '',
    voice: '',
    outputDir: ''
  }
})

// 处理任务类型变更
const handleTaskTypeChange = (newTaskType) => {
  form.value.numGpus = 0
  // 重置当前任务类型的表单
  if (newTaskType === 'ttswer') {
    form.value.ttswer = {
      inputDir: ''
    }
  } else if (newTaskType === 'sendtts') {
    form.value.sendtts = {
      inputDir: '',
      langId: '',
      server: '',
      stream: true,
      maxWorkers: '',
      voice: '',
      outputDir: ''
    }
  }
}

// 重置表单
const resetForm = () => {
  form.value.numGpus = 0
  if (form.value.taskType === 'ttswer') {
    form.value.ttswer = {
      inputDir: ''
    }
  } else if (form.value.taskType === 'sendtts') {
    form.value.sendtts = {
      inputDir: '',
      langId: '',
      server: '',
      stream: true,
      maxWorkers: '',
      voice: '',
      outputDir: ''
    }
  }
}

// 提交表单
const submitForm = async () => {
  try {
    // 表单验证
    if (!form.value.taskType) {
      throw new Error('请选择任务类型')
    }
    if (form.value.numGpus<0) {
        throw new Error('请输入设备数量')
    }
    // 根据不同任务类型进行验证
    if (form.value.taskType === 'ttswer') {
      
      if (!form.value.ttswer.inputDir) {
        throw new Error('请输入输入目录路径')
      }
    } else if (form.value.taskType === 'sendtts') {
      if (!form.value.sendtts.inputDir) {
        throw new Error('请输入inputDir')
      }
      if (!form.value.sendtts.langId) {
        throw new Error('请输入langId')
      }
      if (!form.value.sendtts.server) {
        throw new Error('请输入server')
      }
      // stream改为布尔类型，不需要检查是否为空
      if (!form.value.sendtts.maxWorkers) {
        throw new Error('请输入maxWorkers')
      }
      if (!form.value.sendtts.voice) {
        throw new Error('请输入voice')
      }if (!form.value.sendtts.outputDir) {
        throw new Error('请输入outputDir')
      }
    } 
    // 构造提交数据
    let payload = {
      "task-type": form.value.taskType,
      "user-tag": userTag.value,
      "num-gpus": form.value.numGpus,
    }
    
    // 根据不同任务类型添加参数
    if (form.value.taskType === 'ttswer') {
      payload = {
        ...payload,
        "input_dir": form.value.ttswer.inputDir
      }
    } else if (form.value.taskType === 'sendtts') {
      payload = {
        ...payload,
        "input_dir": form.value.sendtts.inputDir,
        "langid": form.value.sendtts.langId,
        "server": form.value.sendtts.server,
        "stream": form.value.sendtts.stream,
        "max_workers": form.value.sendtts.maxWorkers,
        "voice": form.value.sendtts.voice,
        "output_dir": form.value.sendtts.outputDir
      }
    }

    // 显示加载状态
    submitStore.startSubmit()

    // 调用API并在后台等待结果
    const res = await run_task(payload)
    
    if (res.data && res.data.status === 'success') {
      ElMessageBox.alert(
        '任务已成功提交',
        '执行成功',
        {
          confirmButtonText: '确定',
          type: 'success'
        }
      )
      // 跳转到任务状态页面
      // router.push('/deployment/jobs')
    } else {
      throw new Error(res.data?.result.message || '任务提交失败')
    }
  } catch (error) {
    // 错误处理
    const errorMsg = error.response?.data?.message || error.message || '未知错误'
    
    ElMessageBox.alert(
      `<div style="line-height: 1.6;">${errorMsg}</div>`,
      '执行失败',
      {
        confirmButtonText: '确定',
        type: 'error',
        dangerouslyUseHTMLString: true,
        customClass: 'error-dialog'
      }
    )
  } finally {
    submitStore.finishSubmit()
  }
}
</script>

<style lang="scss" scoped>
@import "@/styles/ExcuteTask.scss";
</style>