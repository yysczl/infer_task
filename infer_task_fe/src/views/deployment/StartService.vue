<template>
  <div class="page-container">
    <!-- 修改后的用户tag输入界面 -->
    <div v-if="!submitted" class="input-container">
      <h1 class="main-title">🚀 启动服务</h1> <!-- 改为h1提升标题层级 -->
      <div class="tag-form">
        <h2 class="input-title">输入用户tag</h2> <!-- 添加独立标题 -->
        <el-input v-model="userTag" placeholder="请输入用户tag" class="large-input" @keyup.enter="handleSubmit" />
        <el-button type="primary" :disabled="!userTag" class="submit-btn" @click="handleSubmit">
          提交
        </el-button>
      </div>
    </div>


    <!-- 主界面 -->
    <div v-else class="main-interface">
      <!-- 顶部操作区 -->
      <div class="top-section">
        <el-button type="success" @click="showParentDialog = true" :loading="submitStore.isSubmitting"
          :disabled="submitStore.formDisabled">
          启动新服务
        </el-button>
        <el-button type="primary" @click="loadServices" :icon="Refresh" circle></el-button>
        <span style="margin-left: 10px; color: #666; font-size: 14px;">启动服务后请点击左边的刷新按钮，worker一般在5min内启动完毕，api一般在30s内启动完毕</span>
      </div>

      <!-- 服务表格 -->
      <div class="table-section">
        <el-table :data="filteredServices" border stripe>
          <el-table-column prop="service_id" label="服务ID" />
          <el-table-column prop="status" label="状态">
            <template #default="{ row }">
              <span :class="statusClass(row.status)">{{ statusText(row.status) }}</span>
            </template>
          </el-table-column>
          <el-table-column label="Worker地址">
            <template #default="{ row }">
              {{ formatWorkerAddress(row.worker_ip, row.worker_port) }}
            </template>
          </el-table-column>
          <el-table-column label="API地址">
            <template #default="{ row }">
              {{ formatApiAddress(row.api_ip, row.api_port) }}
            </template>
          </el-table-column>
          <el-table-column label="公网地址">
            <template #default="{ row }">
              {{ formatPublicAddress(row.api_ip, row.api_port) }}
            </template>
          </el-table-column>
          <el-table-column prop="res_time" label="剩余时间" align="center">
            <template #default="{row}">
              <span style="color: red;">{{ formatResTime(row.res_time) }}</span>
            </template>
          </el-table-column>
          <el-table-column label="运行日志">
            <template #default="{ row }">
              <div style="display: flex; flex-direction: column; gap: 5px; width: 90px;">
                <el-button type="primary" size="small" @click="queryApiLog(row)" :loading="row.isStopping" style="width: 90px; text-align: center;">
                  api 日志
                </el-button>
                <el-button type="primary" size="small" @click="queryWorkerLog(row)" :loading="row.isStopping" style="width: 90px; text-align: center;">
                  worker日志
                </el-button>
              </div>
            </template>
          </el-table-column>
          <el-table-column label="运行失败日志">
            <template #default="{ row }">
              <el-button type="danger" size="small" @click="queryFailedLog(row)" :loading="row.isStopping" :disabled="row.status===1" style="width: 90px; text-align: center;">
                失败日志
              </el-button>
            </template>
          </el-table-column>
          <el-table-column prop="description" label="详情" />
  
          <el-table-column label="API请求">
            <template #default="{ row }">
              <el-button 
                type="primary" 
                size="small" 
                @click="openBusiSelectDialog(row)" 
                :loading="row.isRequesting"
                :disabled="!(row.status === 1 && row.api_ip && row.api_port)"
              >
                发送请求
              </el-button>
            </template>
          </el-table-column>
          <el-table-column label="操作">
            <template #default="{ row }">
              <el-button type="primary" size="small" @click="handleStopService(row)" :loading="row.isStopping">
                停止服务
              </el-button>
            </template>
          </el-table-column>
        </el-table>
      </div>


      <!-- 父表单弹窗 -->
      <el-dialog v-model="showParentDialog" title="服务配置" width="600px" :disabled="submitStore.formDisabled">
        <el-form label-width="200px">

          <!-- 是否使用自定义worker -->
          <el-form-item label="是否使用自定义worker：" required class="form-item-custom">
            <el-switch v-model="service.use_custom_worker" :disabled="submitStore.formDisabled" />
          </el-form-item>

          <!-- 是否启动worker -->
          <el-form-item label="是否启动worker：" required class="form-item-custom">
            <el-radio-group v-model="service.start_worker" @click="handleServiceChange"
              :disabled="submitStore.formDisabled">
              <el-radio :label="true">是</el-radio>
              <el-radio :label="false" :disabled="service.use_custom_worker">否</el-radio>
            </el-radio-group>
            <el-button type="info" plain class="ml-3" @click="handleAdvancedChange" :disabled="!service.start_worker">
              worker额外配置
            </el-button>
          </el-form-item>

          <!-- 是否启动api -->
          <el-form-item label="是否启动api：" required class="form-item-custom">
            <el-radio-group v-model="service.start_api" @click="handleServiceApiChange"
            :disabled="submitStore.formDisabled">
              <el-radio :label="true">是</el-radio>
              <el-radio :label="false">否</el-radio>
            </el-radio-group>
            <el-button type="info" plain class="ml-3" @click="handleApiEnvChange" :disabled="!service.start_api">
              api启动环境
            </el-button>
          </el-form-item>
          <el-form-item label="启动时长：" required class="form-item-custom">
            <el-input v-model="service.close_time" type="number" style="width: 80px; margin-right: 8px;" :min="1"
              :max="168" @input="handleDurationInput">
            </el-input>
            <span style="position: relative; top: 2px; left: 4px;">days</span>
          </el-form-item>

          <!-- 详情（新增） -->
          <el-form-item label="详情：" class="form-item-custom">
            <el-input type="textarea" v-model="service.description" :autosize="{ minRows: 3, maxRows: 6 }"
              placeholder="请输入服务详情描述" />
          </el-form-item>
        </el-form>

        <template #footer>
          <el-button @click="showParentDialog = false" :disabled="submitStore.formDisabled">取消</el-button>
          <el-button type="primary" @click="handleParentSubmit" :disabled="submitStore.formDisabled">
            立即启动
          </el-button>
        </template>
      </el-dialog>

      <!-- Worker配置弹窗 -->
      <el-dialog v-model="showDialog" :title="service.start_worker ? 'Worker配置' : '远端Pod配置'">
        <DynamicForm v-if="showDialog" :schema="getWorkerSchema()" 
          :model-value="service.start_worker ? service.worker_config : service.remote_config"
          :allow-add="service.start_worker ? true : false"
          :schemaId="service.start_worker ? 'service-worker' : 'service-remoteWorker'"
          @update:model-value="val => service.start_worker ? service.worker_config = val : service.remote_config = val"
          @cancel="showDialog = false" @submit="handleServiceSubmit" @add-field="handleAddChildField"
          @delete="handleGlobalDelete" :disabled="submitStore.formDisabled" @add-child-field="handleAddChildField"
          ref="serviceWorkerRef" 
          config-type="worker"/>
      </el-dialog>

      <!-- Api配置弹窗 -->
      <el-dialog v-model="showServiceApiDialog" :title="service.start_api ? 'Api配置(非必填)' : '远端Pod配置(非必填)'">
        <DynamicForm v-if="showServiceApiDialog" :schema="service.start_api ? serviceApiSchema : serviceApiRemotePodSchema"
          :model-value="service.start_api ? service.api_config : service.api_remote_config"
          :allow-add="false"
          :schemaId="service.start_api ? 'service-api' : 'service-remoteApi'"
          @update:model-value="val => service.start_api ? service.api_config = val : service.api_remote_config = val"
          @cancel="showServiceApiDialog = false" @submit="handleServiceApiSubmit" @add-field="handleAddChildField"
          @delete="handleGlobalDelete" :disabled="submitStore.formDisabled" @add-child-field="handleAddChildField"
          ref="serviceApiRef" 
          config-type="api"/>
      </el-dialog>


      <!-- Worker额外配置弹窗 -->
      <el-dialog v-model="showAdvancedForm" title="额外参数配置">
        <DynamicForm v-if="showAdvancedForm" :schema=serviceAdvancedSchema :model-value="service.worker_resources"
          @update:model-value="val => service.worker_resources = val" @cancel="showAdvancedForm = false"
          @submit="handleAdvancedSubmit" :disabled="submitStore.formDisabled" :allow-add="false"
          config-type="worker_extra" />
        </el-dialog>

      <!-- API环境弹窗 -->
      <el-dialog v-model="showApiEnvForm" title="api环境配置">
        <DynamicForm v-if="showApiEnvForm" :schema=serviceApiEnvSchema :model-value="service.api_env"
          @update:model-value="val => service.api_env = val" @cancel="showApiEnvForm = false"
          @submit="handleApiEnvSubmit" :disabled="submitStore.formDisabled" :allow-add="true"
          config-type="api" />
      </el-dialog>

      <el-dialog title="最近100条日志" v-model="showLogContent" width="80%">
        <pre style="white-space: pre-wrap; max-height: 500px; overflow-y: auto; word-wrap: break-word; word-break: break-all;">{{ logContent }}</pre>
      </el-dialog>

      <el-dialog title="请求结果" v-model="showApiRequestResult" width="80%">
        <pre style="white-space: pre-wrap; max-height: 500px; overflow-y: auto; word-wrap: break-word; word-break: break-all;">{{ apiRequestResult }}</pre>
        <template #footer>
          <el-button @click="showApiRequestResult = false">关闭</el-button>
        </template>
      </el-dialog>

      <!-- 业务方选择弹窗 -->
      <el-dialog title="选择业务方" v-model="showBusiSelectDialog" width="900px">
        <div style="display: flex; gap: 20px; height: 510px;">
          <!-- 左侧业务方列表 -->
          <div style="width: 200px; border-right: 1px solid #eee; padding-right: 15px; display: flex; flex-direction: column;">
            <div style="margin-bottom: 10px; flex-shrink: 0;">
              <el-button type="primary" size="small" @click="startAddNewBusi" style="width: 100%;">
                + 新增业务方
              </el-button>
            </div>
            <div style="font-weight: bold; margin-bottom: 10px; flex-shrink: 0;">业务方列表</div>
            <div v-if="apiBusiCache.length === 0" style="color: #999; font-size: 12px;">
              暂无业务方数据
            </div>
            <div v-else style="flex: 1; overflow-y: auto;">
              <div 
                v-for="busi in apiBusiCache" 
                :key="busi.id"
                @click="selectBusiness(busi)"
                :style="{
                  padding: '8px 12px',
                  marginBottom: '5px',
                  cursor: 'pointer',
                  borderRadius: '4px',
                  backgroundColor: selectedBusi && selectedBusi.id === busi.id ? '#ecf5ff' : '#f5f5f5',
                  border: selectedBusi && selectedBusi.id === busi.id ? '1px solid #409eff' : '1px solid transparent'
                }"
              >
                {{ busi.business }}
              </div>
            </div>
          </div>
          
          <!-- 右侧编辑区域 -->
          <div style="flex: 1; overflow-y: auto;">
            <!-- 新增业务方模式 -->
            <div v-if="isAddingNewBusi">
              <div style="margin-bottom: 15px;">
                <div style="font-weight: bold; margin-bottom: 5px;">业务方名称</div>
                <el-input v-model="newBusiName" placeholder="请输入业务方名称" />
              </div>
              <div style="margin-bottom: 15px;">
                <div style="font-weight: bold; margin-bottom: 5px;">请求头 (Header)</div>
                <el-input 
                  type="textarea" 
                  v-model="editingHeader" 
                  :rows="4"
                  placeholder="请输入JSON格式的请求头"
                />
              </div>
              <div style="margin-bottom: 15px;">
                <div style="font-weight: bold; margin-bottom: 5px;">请求体 (Body)</div>
                <el-input 
                  type="textarea" 
                  v-model="editingBody" 
                  :rows="10"
                  placeholder="请输入JSON格式的请求体"
                />
              </div>
              <div style="text-align: right;">
                <el-button @click="isAddingNewBusi = false">取消</el-button>
                <el-button type="primary" @click="saveNewBusi">保存新业务方</el-button>
              </div>
            </div>
            
            <!-- 选中业务方编辑模式 -->
            <div v-else-if="selectedBusi">
              <div style="margin-bottom: 15px;">
                <div style="font-weight: bold; margin-bottom: 5px;">当前业务方: {{ selectedBusi.business }}</div>
              </div>
              <div style="margin-bottom: 15px;">
                <div style="font-weight: bold; margin-bottom: 5px;">请求头 (Header)</div>
                <el-input 
                  type="textarea" 
                  v-model="editingHeader" 
                  :rows="6"
                  placeholder="请输入JSON格式的请求头"
                />
              </div>
              <div style="margin-bottom: 15px;">
                <div style="font-weight: bold; margin-bottom: 5px;">请求体 (Body)</div>
                <el-input 
                  type="textarea" 
                  v-model="editingBody" 
                  :rows="10"
                  placeholder="请输入JSON格式的请求体"
                />
              </div>
              <div style="display: flex; justify-content: space-between;">
                <!-- 删除业务方按钮暂时不用，后端无对应接口 -->
                <!-- <el-button type="danger" @click="deleteApiBusiData">删除业务方</el-button> -->
                <div>
                  <el-button type="success" @click="updateApiBusiData">更新配置</el-button>
                  <el-button type="primary" @click="sendApiRequestWithBusi">发送请求</el-button>
                </div>
              </div>
            </div>
            
            <!-- 未选中状态 -->
            <div v-else style="display: flex; align-items: center; justify-content: center; height: 100%; color: #999;">
              请从左侧选择一个业务方，或点击"新增业务方"创建新的配置
            </div>
          </div>
        </div>
        
        <template #footer>
          <el-button @click="showBusiSelectDialog = false">关闭</el-button>
        </template>
      </el-dialog>
    </div>
  </div>
</template>

<script setup>
import { onMounted } from 'vue'
import { ElMessageBox } from 'element-plus'
import DynamicForm from '@/components/DynamicForm.vue'
import { service, serviceWorkerSchema, customServiceWorkerSchema, serviceApiSchema, serviceAdvancedSchema, serviceApiEnvSchema, serviceRemotePodSchema, serviceApiRemotePodSchema } from '@/utils/service.js'
import { handleGlobalDelete, handleAddChildField } from '@/utils/updateHandler.js'
import { transformWorkerResources, transformConfig, transformApiEnv } from '@/utils/transform.js'
import { start_service } from '@/api/task'
import { userTag, submitted } from '@/utils/service.js'
import { serviceWorkerRef, serviceApiRef, showParentDialog, showDialog, showServiceApiDialog, showAdvancedForm, submitStore, handleServiceChange, handleServiceApiChange, handleAdvancedChange, handleAdvancedSubmit, handleServiceSubmit, handleServiceApiSubmit, handleSubmit, loadServices, filteredServices, statusText, statusClass, formatWorkerAddress, formatApiAddress, formatPublicAddress, handleStopService, handleDurationInput, formatResTime,
  handleApiEnvChange, handleApiEnvSubmit, showApiEnvForm, queryApiLog, queryWorkerLog, queryFailedLog, showLogContent, logContent,
  handleApiRequest, showApiRequestResult, apiRequestResult,
  apiBusiCache, showBusiSelectDialog, selectedBusi, editingHeader, editingBody, isAddingNewBusi, newBusiName,
  initApiBusiData, openBusiSelectDialog, selectBusiness, startAddNewBusi, saveNewBusi, updateApiBusiData, deleteApiBusiData, sendApiRequestWithBusi
  } from '@/utils/handleForm/handleServiceForm'
import { Refresh } from '@element-plus/icons-vue'

// 根据是否使用自定义worker返回不同的schema
const getWorkerSchema = () => {
  if (!service.start_worker) {
    return serviceRemotePodSchema;
  }
  return service.use_custom_worker ? customServiceWorkerSchema.value : serviceWorkerSchema.value;
}

const handleParentSubmit = async () => {
  try {
    // 1. 表单验证
    // await taskForm.value.validate()
    // 2. 构造提交数据（根据任务类型组织payload）
    const payload = {
      "use-custom-worker": service.use_custom_worker,
      ...(service.start_worker ? {  // 本地worker配置
        "start-worker": true,
        "vllm-worker": transformConfig(JSON.parse(JSON.stringify(service.worker_config)))
      } : {  // 远端pod配置
        "start-worker": false,
        "worker-host": service.remote_config.host,
        "worker-port": service.remote_config.port
      }),
      ...(service.start_api ? {  // 本地api配置
        "start-api": true,
        "vllm-api": transformConfig(JSON.parse(JSON.stringify(service.api_config)))
      } : {  // 远端pod配置
        "start-api": false,
        "api-host": service.api_remote_config.host,
        "api-port": service.api_remote_config.port
      }),
      "start-api": service.start_api,
      "worker-resources": transformWorkerResources(JSON.parse(JSON.stringify(service.worker_resources))),
      "user-tag": userTag.value,
      "api-env": transformApiEnv(JSON.parse(JSON.stringify(service.api_env))),

      // 条件性地添加 close_time 字段
      "close_time": service.close_time != null ? parseInt(service.close_time)*24 : 24,
      "description": service.description != null? service.description : '无'
    }
    console.log(payload)
    // 3. 显示加载状态
    submitStore.startSubmit()

    //4. 调用API并在后台等待结果
    start_service(payload).then(res => {
      if (res.data.status === 'success') {
        // ElMessageBox.alert('服务提交成功', '操作成功', {
        //   confirmButtonText: '确定',
        //   type: 'success',
        //   center: true // 文字居中
        // }).catch(error => {
        //   // 在后台处理错误，显示错误信息
        //   const errorMsg = error.response?.data?.message || error.message
        //   ElMessageBox.alert(
        //     `<div style="line-height: 1.6;">${errorMsg}</div>`,
        //     '执行失败，请检查参数配置',
        //     {
        //       confirmButtonText: '确定',
        //       type: 'error',
        //       dangerouslyUseHTMLString: true,
        //       customClass: 'error-dialog'
        //     }
        //   )
        // })
      } else {
        showLogContent.value = true
        logContent.value = `
          ${res.data.result.message} \n \n
          ${res.data.result.log}
        `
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
          customClass: 'error-dialog' // 自定义样式类
        }
      )
    })
    // 立即关闭对话框并跳转到服务状态页面
    showParentDialog.value = false
    setTimeout(() => {
      loadServices()
    }, 200)

  } catch (error) {
    // 6. 错误处理（包含验证失败和接口错误）
    const errorMsg = error.response?.data?.message
      || error.message
      || '未知错误'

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
  }
}

// 页面加载时恢复缓存
onMounted(() => {
  // 初始化业务方数据缓存
  initApiBusiData()

  const savedTag = sessionStorage.getItem('serviceUserTag')
  if (savedTag) {
    userTag.value = savedTag
    submitted.value = true
    loadServices()
  }
})

</script>

<style lang="scss" scoped>
/* 通过@import引入外部文件 */
@import "@/styles/StartService.scss";
</style>