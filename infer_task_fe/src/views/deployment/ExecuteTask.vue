<template>
  <div class="page-container">
    <!-- 修改后的用户tag输入界面 -->
    <div v-if="!submitted" class="input-container">
      <h1 class="main-title">🚀 执行任务</h1> <!-- 改为h1提升标题层级 -->
      <div class="tag-form">
        <h2 class="input-title">输入用户tag</h2> <!-- 添加独立标题 -->
        <el-input v-model="userTag" placeholder="请输入用户tag" class="large-input" @keyup.enter="handleSubmit" />
        <el-button type="primary" :disabled="!userTag" class="tag-submit-btn" @click="handleSubmit">
          提交
        </el-button>
      </div>
    </div>

    <!-- 主界面 -->
    <div v-else class="main-interface">
      <h3>⚡ Job 执行面板</h3>
      <el-card class="form-container">
        <el-form :model="form" :disabled="submitStore.formDisabled" :class="{ 'form-disabled': submitStore.formDisabled }"
          label-width="120px" label-position="left" :rules="dynamicRules" ref="taskForm">
          <!-- 任务类型选择 -->
          <el-form-item label="任务类型" prop="taskType">
            <el-radio-group v-model="form.taskType" :disabled="submitStore.formDisabled">
              <el-radio label="preproduct">preproduct</el-radio>
              <el-radio label="offline_evaluation">offline_evaluation</el-radio>
              <el-radio label="offline_benchmark">offline_benchmark</el-radio>
              <el-radio label="offline_multi_turn_benchmark">offline_multi_turn_benchmark</el-radio>
            </el-radio-group>
          </el-form-item>

          <!-- Preproduct 专属表单 -->
          <template v-if="form.taskType === 'preproduct'">

            <el-form-item label="量化类型" prop="quantizationType">
              <el-select v-model="form.quantizationType">
                <el-option label="FULL量化（zrole业务Mistral模型，其他业务不建议使用）" value="full" />
                <el-option label="FP8量化" value="fp8" />
                <el-option label="NVFP4量化" value="nvfp4" />
              </el-select>
            </el-form-item>

            <!-- 量化高级选项折叠面板 -->
            <el-form-item label="量化高级选项">
              <el-collapse v-model="quantAdvancedCollapse">
                <el-collapse-item title="展开高级选项" name="quantAdvanced">
                  <el-form-item label="dynamic" label-width="80px">
                    <el-radio-group v-model="form.quantDynamic">
                      <el-radio :label="true">true</el-radio>
                      <el-radio :label="false">false</el-radio>
                    </el-radio-group>
                  </el-form-item>
                  <el-form-item label="fp8kv" label-width="80px">
                    <el-radio-group v-model="form.quantFp8kv">
                      <el-radio :label="true">true</el-radio>
                      <el-radio :label="false">false</el-radio>
                    </el-radio-group>
                  </el-form-item>
                </el-collapse-item>
              </el-collapse>
            </el-form-item>

            <el-form-item label="模型最大长度" prop="modelMaxLen">
              <el-input-number v-model="form.modelMaxLen" />
            </el-form-item>

            <el-form-item label="设备数量" prop="deviceCount">
              <el-input-number v-model="form.deviceCount" :min="1" :max="16">
              </el-input-number>
            </el-form-item>

            <el-form-item label="vllm版本(精度评估)" prop="vllmVersion">
              <el-select v-model="form.vllmVersion">
                <el-option label="vllm-0141" value="vllm-0141" />
              </el-select>
            </el-form-item>

            <el-form-item label="机房" prop="cluster">
              <el-select v-model="form.cluster">
                <el-option label="local-ali" value="ali" />
                <el-option label="ks" value="ks" />
                <el-option label="bd" value="bd" />
                <el-option label="online" value="online" />
              </el-select>
            </el-form-item>

            <el-form-item label="是否跳过量化" prop="passQuant" required>
              <el-radio-group v-model="form.passQuant">
                  <el-radio label="true">是</el-radio>
                  <el-radio label="false">否</el-radio>
              </el-radio-group>
            </el-form-item>

            <ModelSourceInput v-model="form" :query-search="querySearchAsync" @select-repo="handleSelect" />
            <ModelPushGit v-model="form" :query-search="querySearchAsyncPushModel" @select-repo="handleSelectPushModel" />
            <Notifier v-model="form" />
          </template>

          <!-- 其他任务类型占位 -->
          <template v-if="form.taskType.startsWith('offline')">
            <!-- Worker配置部分 -->
            <!-- 是否使用自定义worker -->
            <el-form-item label="是否使用自定义worker：" required class="form-item-custom">
              <el-switch v-model="worker.use_custom_worker" :disabled="submitStore.formDisabled" />
            </el-form-item>
            <el-form-item label="启动Worker" prop="workerEnable" required>
              <div class="worker-config-container">
                <el-radio-group v-model="worker.enable" @click="handleWorkerChange">
                  <el-radio :label="true">是</el-radio>
                  <el-radio :label="false" :disabled="worker.use_custom_worker">否</el-radio>
                </el-radio-group>
                <el-button type="info" @click="handleWorkerExtraConfig" :disabled="submitStore.formDisabled"
                  class="config-btn" icon="el-icon-setting">
                  Worker额外配置
                </el-button>
              </div>
            </el-form-item>

            <!-- API配置部分 -->
            <el-form-item label="启动api" prop="apiEnable" required >
              <div class="worker-config-container">
                <el-radio-group v-model="api.enable" @click="handleApiChange">
                  <el-radio :label="true">是</el-radio>
                  <el-radio :label="false">否</el-radio>
                </el-radio-group>
                <el-button type="info" @click="handleApiExtraConfig" :disabled="!api.enable"
                class="config-btn" icon="el-icon-setting">
                  api启动环境
                </el-button>
              </div>
            </el-form-item>

            <!-- 任务参数配置按钮 -->
            <el-form-item label="任务参数" class="config-param-item" prop="taskParamsConfigured" required>
              <el-button type="info" @click="handleTaskChange" :disabled="submitStore.formDisabled" class="config-btn"
                icon="el-icon-setting">
                配置任务参数
              </el-button>
            </el-form-item>

            <!-- Worker配置弹窗 -->
            <el-dialog v-model="showWorkerDialog" :title="worker.enable ? 'Worker配置' : '远端Pod配置'">
              <DynamicForm v-if="showWorkerDialog" :schema="getTaskWorkerSchema()" 
                :schemaId="worker.enable ? 'worker' : 'remoteWorker'"
                :model-value="worker.enable ? worker.config : worker.remote" :allow-add="worker.enable ? true : false"
                @update:model-value="val => worker.enable ? worker.config = val : worker.remote = val"
                @cancel="showWorkerDialog = false" @submit="handleWorkerSubmit" @delete="handleGlobalDelete"
                @add-field="handleAddChildField" :disabled="submitStore.formDisabled" ref="workerRef"
                @add-child-field="handleAddChildField"
                config-type="worker"/>
            </el-dialog>

            <!-- api配置弹窗 -->
            <el-dialog v-model="showApiDialog" :title="api.enable ? 'Api配置(非必填)' : '远端Pod配置(非必填)'">
              <DynamicForm v-if="showApiDialog" :schema="api.enable ? apiSchema : apiRemoteSchema"
                :schemaId="api.enable ? 'api' : 'remoteApi'"
                :model-value="api.enable ? api.config : api.remote" :allow-add="false"
                @update:model-value="val => api.enable ? api.config = val : api.remote = val"
                @cancel="showApiDialog = false" @submit="handleApiSubmit" @delete="handleGlobalDelete"
                @add-field="handleAddChildField" :disabled="submitStore.formDisabled" ref="apiRef"
                @add-child-field="handleAddChildField"
                config-type="api"/>
            </el-dialog>

            <!-- Worker额外配置弹窗 -->
            <el-dialog v-model="showWorkerExtraDialog" title="额外参数配置">
              <DynamicForm v-if="showWorkerExtraDialog" :schema=workerExtraSchema :model-value="worker.extra_config"
                @update:model-value="val => worker.extra_config = val" @cancel="showWorkerExtraDialog = false"
                @submit="handleWorkerExtraSubmit" :disabled="submitStore.formDisabled" :allow-add="false"
                ref="workerExtraRef"
                config-type="worker_extra"/>
            </el-dialog>

            <!-- API环境弹窗 -->
            <el-dialog v-model="showApiExtraDialog" title="api环境配置">
              <DynamicForm v-if="showApiExtraDialog" :schema=apiExtraSchema :model-value="api.extra_config"
                @update:model-value="val => api.extra_config = val" @cancel="showApiExtraDialog = false"
                @submit="handleApiExtraSubmit" :disabled="submitStore.formDisabled" :allow-add="false"
                config-type="api" />
            </el-dialog>

            <!-- 任务参数弹窗 -->
            <el-dialog v-model="showTaskParamDialog" title="任务参数配置">
              <DynamicForm :schema="form.taskType === 'offline_evaluation' ? taskParamSchema : (form.taskType === 'offline_benchmark' ? benchmarkSchema : multiBenchmarkSchema)"
                :model-value="form.taskType === 'offline_evaluation' ? taskParams.config : (form.taskType === 'offline_benchmark' ? taskParams.benchmark_config : taskParams.multi_benchmark_config)"
                :schemaId="form.taskType === 'offline_evaluation' ? 'task' : (form.taskType === 'offline_benchmark' ? 'benchmark-task' : 'multi-benchmark-task')"
                @update:model-value="val => form.taskType === 'offline_evaluation' ? taskParams.config = val : (form.taskType === 'offline_benchmark' ? taskParams.benchmark_config = val : taskParams.multi_benchmark_config = val)"
                @cancel="showTaskParamDialog = false" @submit="handleTaskSubmit" @add-field="handleAddChildField"
                @delete="handleGlobalDelete" :disabled="submitStore.formDisabled" ref="taskRef"
                @add-child-field="handleAddChildField" 
                config-type="task"/>
            </el-dialog>
            <Notifier v-model="form" />
          </template>

          <el-form-item class="action-buttons">
            <div class="button-group">
              <el-button type="primary" :loading="submitStore.isSubmitting" :disabled="submitStore.formDisabled"
                @click="submitForm" class="submit-btn">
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
import { ref, watch, onBeforeUnmount, onMounted } from 'vue'
import { useSubmitStore } from '@/stores/submitStore'
import DynamicForm from '@/components/DynamicForm.vue'
import ModelSourceInput from '@/components/ModelSourceInput.vue'
import ModelPushGit from '@/components/ModelPushGit.vue'
import Notifier from '@/components/Notifier.vue'
import { ElMessageBox } from 'element-plus'
import { submit_job } from '@/api/task'
import { worker, api, workerSchema, customWorkerSchema,apiSchema, remotePodSchema, apiRemoteSchema, workerExtraSchema, apiExtraSchema } from '@/utils/workerConfig.js'
import { taskParams, taskParamSchema, benchmarkSchema, multiBenchmarkSchema  } from '@/utils/evalTask.js'
import { transformWorkerResources, transformConfig, transformApiEnv} from '@/utils/transform.js'
import { handleGlobalDelete, handleAddChildField } from '@/utils/updateHandler.js'
import { useComparisonStore } from '@/stores/comparison'
import { useRouter } from 'vue-router'
import { form, dynamicRules } from '@/utils/rule.js'
import { userTag, submitted, serviceApiEnvSchema, service } from '@/utils/service.js'
import { showTaskParamDialog, showWorkerDialog, showApiDialog, showWorkerExtraDialog, showApiExtraDialog, workerRef, apiRef, workerExtraRef, taskRef, handleWorkerChange, handleApiChange, handleWorkerExtraConfig, handleApiExtraConfig, handleTaskChange, handleWorkerSubmit, handleApiSubmit, handleWorkerExtraSubmit, handleApiExtraSubmit, handleTaskSubmit, resetForm, querySearchAsync, querySearchAsyncPushModel, handleSelect, handleSelectPushModel, handleSubmit } from '@/utils/handleForm/handleTaskForm.js'
const taskForm = ref(null)
const submitting = ref(false)
const quantAdvancedCollapse = ref([])

// 根据量化类型动态更新设备数量和机房默认值
watch(() => form.quantizationType, (type) => {
  if (type === 'full') {
    form.deviceCount = 2
    form.cluster = 'ks'
  } else if (type === 'nvfp4') {
    form.deviceCount = 1
    form.cluster = 'bd'
  } else if (type === 'fp8') {
    form.deviceCount = 2
    form.cluster = 'ks'
  }
})

// 路由跳转相关
const comparisonStore = useComparisonStore()
const router = useRouter()


const submitStore = useSubmitStore()

// 根据是否使用自定义worker返回不同的schema
const getTaskWorkerSchema = () => {
  if (!worker.enable) {
    return remotePodSchema;
  }
  return worker.use_custom_worker ? customWorkerSchema.value : workerSchema.value;
}

// 页面离开保护
onBeforeUnmount(() => {
  submitStore.finishSubmit()
})

// 页面加载时恢复缓存
onMounted(() => {
  const savedTag = sessionStorage.getItem('serviceUserTag')
  if (savedTag) {
    userTag.value = savedTag
    submitted.value = true
  }
})

const submitForm = async () => {
  try {
    // 1. 表单验证
    // 主表单验证
    await taskForm.value.validate()
    // 离线任务需要验证子表单
    if (!form.taskType === 'preproduct') {
      // 验证Worker配置
      if (worker.enable) {
        await workerRef.value.validate()
      }
      // 验证任务参数
      await taskRef.value.validate()
    }
    // 2. 构造提交数据（根据任务类型组织payload）
    const payload = {
      "job-type": form.taskType,
      // timestamp: new Date().toISOString(),
      ...(() => {

        switch (form.taskType) {
          case 'preproduct':
            // 量化任务数据结构
            return {
              "recipe": form.quantizationType,
              "use_dynamic": form.quantDynamic,
              "use_fp8kv": form.quantFp8kv,
              "max-model-len": form.modelMaxLen,
              "num-gpus": form.deviceCount,
              "vllm-version": form.vllmVersion,
              "cluster": form.cluster,
              "user-tag": userTag.value,
              "pass-quant": form.passQuant === 'true' ? true : false,
              "model": {
                ...(form.modelSource === 'local' ? {  // 本地worker配置
                  "model-source": 'local',
                  "local-model-path": form.localModelPath
                } : (form.modelSource === 'git' ? {  // 远端pod配置
                  "model-source": 'git',
                  "git-repo-url": form.gitRepoUrl,
                  "git-branch": form.gitBranch,
                  "target-path": form.targetPath,
                } : {
                  "model-source": 'oss',
                  "oss-source": form.ossSource,
                })),
                ...(form.pushToGit === 'false' ? {
                  "push-model": false,
                } : {  // 远端pod配置
                  "push-model": true,
                  "git-push-repo-url": form.gitPushModelRepoUrl,
                  "git-push-branch": form.gitPushModelBranch,
                }),
              },
              "notify-env": {
                ...(form.isSendNotify === 'notify' ? {  // 本地worker配置
                  "notify-type": form.notifyType,
                  "robot-name": form.robotName,
                  "user-mobile": form.phoneNumber
                } : {}),
              }
            }
          case 'offline_evaluation':
            return {
              "service-params": {
                "use-custom-worker": worker.use_custom_worker,
                ...(worker.enable ? {  // 本地worker配置
                  "start-worker": true,
                  "vllm-worker": transformConfig(JSON.parse(JSON.stringify(worker.config)))
                } : {  // 远端pod配置
                  "start-worker": false,
                  "worker-host": worker.remote.host,
                  "worker-port": worker.remote.port,
                  "api-host": api.remote.host,
                  "api-port": api.remote.port
                }),
                ...(api.enable ? {  // 本地api配置
                  "start-api": true,
                  "vllm-api": transformConfig(JSON.parse(JSON.stringify(api.config)))
                } : {  // 远端pod配置
                  "start-api": false,
                  "api-host": api.remote.host,
                  "api-port": api.remote.port
                }),
                "api-env": transformApiEnv(JSON.parse(JSON.stringify(api.extra_config))),
                "worker-resources": transformWorkerResources(JSON.parse(JSON.stringify(worker.extra_config)))
              },
              "tasks": [
                {
                  "task-params": transformConfig(JSON.parse(JSON.stringify(taskParams.config)))
                }
              ],
              "user-tag": userTag.value,
              "notify-env": {
                ...(form.isSendNotify === 'notify' ? {  // 本地worker配置
                  "notify-type": form.notifyType,
                  "robot-name": form.robotName,
                  "user-mobile": form.phoneNumber
                } : {}),
              }
            }

          case 'offline_benchmark':
            return {
              "service-params": {
                "use-custom-worker": worker.use_custom_worker,
                ...(worker.enable ? {  // 本地worker配置
                  "start-worker": true,
                  "vllm-worker": transformConfig(JSON.parse(JSON.stringify(worker.config)))
                } : {  // 远端pod配置
                  "start-worker": false,
                  "worker-host": worker.remote.host,
                  "worker-port": worker.remote.port,
                  "api-host": api.remote.host,
                  "api-port": api.remote.port
                }),
                ...(api.enable ? {  // 本地api配置
                  "start-api": true,
                  "vllm-api": transformConfig(JSON.parse(JSON.stringify(api.config)))
                } : {  // 远端pod配置
                  "start-api": false,
                  "api-host": api.remote.host,
                  "api-port": api.remote.port
                }),
                "api-env": transformApiEnv(JSON.parse(JSON.stringify(api.extra_config))),
                "worker-resources": transformWorkerResources(JSON.parse(JSON.stringify(worker.extra_config)))
              },
              "tasks": [
                {
                  "task-params": transformConfig(JSON.parse(JSON.stringify(taskParams.benchmark_config)))
                }
              ],
              "user-tag": userTag.value,
              "notify-env": {
                ...(form.isSendNotify === 'notify' ? {  // 本地worker配置
                  "notify-type": form.notifyType,
                  "robot-name": form.robotName,
                  "user-mobile": form.phoneNumber
                } : {}),
              }
            }
          case "offline_multi_turn_benchmark":
            return { 
              "service-params": {
                "use-custom-worker": worker.use_custom_worker,
                ...(worker.enable ? {  // 本地worker配置
                  "start-worker": true,
                  "vllm-worker": transformConfig(JSON.parse(JSON.stringify(worker.config)))
                } : {  // 远端pod配置
                  "start-worker": false,
                  "worker-host": worker.remote.host,
                  "worker-port": worker.remote.port,
                  "api-host": api.remote.host,
                  "api-port": api.remote.port
                }),
                ...(api.enable ? {  // 本地api配置
                  "start-api": true,
                  "vllm-api": transformConfig(JSON.parse(JSON.stringify(api.config)))
                } : {  // 远端pod配置
                  "start-api": false,
                  "api-host": api.remote.host,
                  "api-port": api.remote.port
                }),
                "api-env": transformApiEnv(JSON.parse(JSON.stringify(api.extra_config))),
                "worker-resources": transformWorkerResources(JSON.parse(JSON.stringify(worker.extra_config)))
              },
              "tasks": [
                {
                  "task-params": transformConfig(JSON.parse(JSON.stringify(taskParams.multi_benchmark_config)))
                }
              ],
              "user-tag": userTag.value,
              "notify-env": {
                ...(form.isSendNotify === 'notify' ? {  // 本地worker配置
                  "notify-type": form.notifyType,
                  "robot-name": form.robotName,
                  "user-mobile": form.phoneNumber
                } : {}),
              }
            }
          default:
            return {}
        }


      })()

    }
    console.log(payload)
    // 3. 显示加载状态
    submitting.value = true
    submitStore.startSubmit()

    // 4. 调用API并在后台等待结果
    submit_job(payload, true).then(res => {
      if (res.data['status'] === 'success') {
        if(form.taskType != 'preproduct'){
          // comparisonStore.setJobResult(res.data['result'])
        }
      }
    }).catch(error => {
      // 在后台处理错误，显示错误信息
      const errorMsg = error.response?.data?.message || error.message
      ElMessageBox.alert(
        `<div style="line-height: 1.6;">${errorMsg}</div>`,
        '执行失败，请检查参数配置',
        {
          confirmButtonText: '确定',
          type: 'error',
          dangerouslyUseHTMLString: true,
          customClass: 'error-dialog'
        }
      )
    })
    // 1秒后跳转到Job状态页面
    setTimeout(() => {
      router.push('/deployment/jobs')
    }, 200)

  } catch (error) {
    // 6. 错误处理（包含验证失败和接口错误）
    const errorMsg = error.response?.data?.message
      || error.message

    ElMessageBox.alert(
      `<div style="line-height: 1.6;">${errorMsg}</div>`,
      '执行失败，请检查参数配置',
      {
        confirmButtonText: '确定',
        type: 'error',
        dangerouslyUseHTMLString: true,
        customClass: 'error-dialog' // 自定义样式类
      }
    )

    // ElMessage.error(`提交失败：${errorMsg}`)
  } finally {
    submitStore.finishSubmit()
    submitting.value = false
  }
}
</script>

<style lang="scss" scoped>
/* 通过@import引入外部文件 */
@import "@/styles/ExcuteTask.scss";
</style>