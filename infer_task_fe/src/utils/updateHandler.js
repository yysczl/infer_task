import { worker, api, workerSchemaDefaults, customWorkerSchemaDefaults, workerSchema, customWorkerSchema, remotePodSchema, workerExtraSchema, workerExtraSchemaDefaults } from '@/utils/workerConfig.js'
import { taskParams, taskSchemaDefaults, taskParamSchema, benchmarkSchema, benchmarkSchemaDefaults, multiBenchmarkSchema, multiBenchmarkSchemaDefaults } from '@/utils/evalTask.js'
import { serviceWorkerSchema, customServiceWorkerSchema, service } from '@/utils/service.js'
import { ref, reactive, watch } from 'vue'
import { ElMessage } from 'element-plus'

const formData = ref({})

// 使用Map管理多schema
const schemaMap = reactive({
  worker: worker.use_custom_worker ? customWorkerSchema : workerSchema,
  "service-worker": service.use_custom_worker ? customServiceWorkerSchema : serviceWorkerSchema,
  "task": taskParamSchema,
  "benchmark-task": benchmarkSchema,
  "multi-benchmark-task": multiBenchmarkSchema
})

const formDataMap = reactive({
  "worker": worker,
  "service-worker": service,
  "task": taskParams,
  "benchmark-task": taskParams,
  "multi-benchmark-task": taskParams
})

// 监听 service.use_custom_worker 的变化，动态更新 schemaMap 中的 worker schema
watch(() => service.use_custom_worker, (newValue) => {
  // 更新service-worker schema
  schemaMap["service-worker"] = newValue ? customServiceWorkerSchema : serviceWorkerSchema;
  
  // 重置service-worker配置为对应的默认值，使用深拷贝避免引用污染
  service.worker_config = newValue ? JSON.parse(JSON.stringify(customWorkerSchemaDefaults)) : JSON.parse(JSON.stringify(workerSchemaDefaults));
})

// 监听 worker.use_custom_worker 的变化，动态更新 schemaMap 中的 worker schema
watch(() => worker.use_custom_worker, (newValue) => {
  // 更新worker schema
  schemaMap.worker = newValue ? customWorkerSchema : workerSchema;
  
  // 重置worker配置为对应的默认值，使用深拷贝避免引用污染
  worker.config = newValue ? JSON.parse(JSON.stringify(customWorkerSchemaDefaults)) : JSON.parse(JSON.stringify(workerSchemaDefaults));
})

export const handleGlobalDelete = async ({ schemaPath, dataPath }) => {

}



export const handleBenchmarkDelete = async ({ schemaPath, dataPath }) => {


}

// export const handleAddField = ({ key, config }) => {
//   // 检查key是否已存在
//   if (workerSchema.value[key]) {
//     ElMessage.error('字段Key已存在')
//     return
//   }

//   // 更新schema和formData
//   workerSchema.value = { ...workerSchema.value, [key]: config }
//   worker.config = { ...worker.config, [key]: config.default }
// }


// export const handleTaskAddField = ({ key, config }) => {
//   // 检查key是否已存在
//   if (benchmarkSchema.value[key]) {
//     ElMessage.error('字段Key已存在')
//     return
//   }

//   // 更新schema和formData
//   benchmarkSchema.value = { ...benchmarkSchema.value, [key]: config }
//   taskParams.benchmark_config = { ...taskParams.benchmark_config, [key]: config.default }
// }



// export const handleAddServiceField = ({ key, config }) => {
//   // 检查key是否已存在
//   if (serviceWorkerSchema.value[key]) {
//     ElMessage.error('字段Key已存在')
//     return
//   }

//   // 更新schema和formData
//   serviceWorkerSchema.value = { ...serviceWorkerSchema.value, [key]: config }
//   service.worker_config = { ...service.worker_config, [key]: "" }
// }


// 处理新增子字段
export const handleAddChildField = ({ schemaId, parentKey, key, config }) => {
  // 安全访问
  if (!schemaMap[schemaId]) {
    schemaMap[schemaId] = {};
  }

  const schema = schemaMap[schemaId];
  const formData = formDataMap[schemaId]
  console.log(formData)

  // 确保parentKey层存在
  if (!schema[parentKey]) {
    schema[key] = config
    if(schemaId === 'worker'){
      formData.config[key] = config.default
    }else if(schemaId === 'service-worker'){
      formData.worker_config[key] = config.default
    }else if(schemaId === 'task'){
      formData.config[key] = config.default
    }else if(schemaId === 'benchmark-task'){
      formData.benchmark_config[key] = config.default
    }

    // formData[key] = config.default
    // console.log(formData)
  }

  else{
    const parentSchema = schema[parentKey];

    // 确保children对象存在
    if (!parentSchema.children) {
      parentSchema.children = {};
    }
  
    // 安全赋值
    parentSchema.children[key] = config;

    if(schemaId === 'worker'){
      formData.config[parentKey][key] = config.default
    }else if(schemaId === 'service-worker'){
      formData.worker_config[parentKey][key] = config.default
    }else if(schemaId === 'task'){
      formData.config[parentKey][key] = config.default
    }else if(schemaId === 'benchmark-task'){
      formData.benchmark_config[parentKey][key] = config.default
    }
  }
  
}

