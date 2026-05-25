<template>
  <el-form :rules="formRules" :model="formData" label-width="160px" @validate="onValidate" ref="formRef">
    <template v-for="(config, key) in schema" :key="key">
      <!-- 处理分组 -->
      <template v-if="config.component === 'group'">
        <div class="form-group">
          <div class="group-header">
            <h4>{{ config.label }}</h4>
            <!-- 添加专用按钮 -->
            <el-button v-if="config.allowAdd" size="small" @click="showAddDialog(key)" class="add-env-btn">
              添加模型环境配置
            </el-button>
          </div>
          <DynamicForm :schema="config.children" v-model="formData[key]" :depth="depth + 1" :parent-path="currentPath"
            @add-child-field="handleNestedAdd" />
        </div>
      </template>

      <!-- 处理普通字段 -->
      <el-form-item v-else :label="config.label" :prop="fullPath(key)" :rules="getFieldRules(config)">
        <component 
          :is="getComponentType(config)" 
          v-model="formData[key]" 
          v-bind="config.props || {}"
          :fetch-suggestions="getFetchSuggestions(config)"
          :placeholder="config.placeholder || `请输入${config.label}`">
          <!-- 处理下拉选项 -->
          <template v-if="config.options && getComponentType(config) === 'el-select'">
            <el-option v-for="opt in config.options" :key="opt" :label="opt" :value="opt" />
          </template>
        </component>
        <el-icon class="delete-icon" v-if="!config.required" @click="handleDelete(key)">
          <Close />
        </el-icon>
      </el-form-item>
    </template>

    <div class="dialog-footer" v-if="depth === 0">
      <!-- 添加条件判断 -->
      <el-button v-if="showAdvancedButton" @click="$emit('open-advanced')">高级选项</el-button>
      <el-button @click="showAddDialog" :disabled="!allowAdd" :class="{ 'disabled-btn': !allowAdd }">新增配置</el-button>
      <el-button @click="handleCancel">取消</el-button>
      <el-button type="primary" @click="handleSubmit">确认</el-button>
    </div>
  </el-form>


  <!-- 新增配置弹窗 -->
  <el-dialog v-model="dialogVisible" :title="activeGroup ? '添加环境配置' : '新增字段配置'" width="500px">
    <el-form :model="newFieldForm" label-width="100px">
      <el-form-item label="配置项" prop="key" :rules="[
        { required: true, message: '必填项' },
        { pattern: /^[a-zA-Z_]\w*$/, message: '字母/下划线开头，支持数字' }
      ]">
        <!-- <el-input v-model="newFieldForm.key" placeholder="请输入配置名称" /> -->
        <el-autocomplete
          v-model="newFieldForm.key"
          :fetch-suggestions="queryNewSearch"
          placeholder="请输入内容"
          @select="handleNewSelect"
        />
      </el-form-item>

      <el-form-item label="配置项数值">
        <el-input v-model="newFieldForm.val" placeholder="请输入">
        </el-input>
      </el-form-item>
    </el-form>

    <template #footer>
      <el-button @click="dialogVisible = false">取消</el-button>
      <el-button type="primary" @click="confirmAddField">确认添加</el-button>
    </template>
  </el-dialog>
</template>

<script setup>
import { computed, ref, inject } from 'vue'
import { Close } from '@element-plus/icons-vue'
import { ElMessage, ElMessageBox } from 'element-plus'

const formRef = ref(null)
const activeGroup = ref(null)
const validate = () => {
  return formRef.value.validate()
}
defineExpose({ validate })

const props = defineProps({
  schema: Object,
  schemaId: String,
  modelValue: Object,
  depth: {
    type: Number,
    default: 0
  },
  parentKey: String,
  allowAdd: {
    type: Boolean,
    default: true
  },
  showAdvancedButton: {
    type: Boolean,
    default: false
  },
  configType: {  // 新增 prop 用于标识配置类型
    type: String,
    default: 'default'
  }
})

const emit = defineEmits(['update:modelValue', 'submit', 'cancel', 'add-field', 'delete'])

const formData = computed({
  get: () => props.modelValue,
  set: (val) => emit('update:modelValue', val)
})

// 删除表单字段
const handleDelete = async (key) => {
  try {
    await ElMessageBox.confirm('确定要删除该配置项吗？', '删除确认', {
      confirmButtonText: '确定',
      cancelButtonText: '取消',
      type: 'warning',
      center: true
    })

    // 生成完整路径（兼容截图中的多层结构）
    const fullPath = props.parentKey
      ? `${props.parentKey}.children.${key}`
      : key

    // 同时清除schema和formData
    emit('delete', {
      schemaPath: fullPath,
      dataPath: fullPath.replace('.children', '')
    })

    // 立即更新本地视图
    delete props.schema[key]
    const newData = { ...props.modelValue }
    delete newData[key]
    emit('update:modelValue', newData)

    ElMessage.success('删除成功')


  } catch (error) {
    ElMessage.info('已取消删除')
  }

}

const cues = {
  default: [  // 默认配置项
    
  ],
  worker_env: [  // worker环境变量,"添加模型环境配置"按钮触发
    { "value": "VLLM_USE_V1"},
    { "value": "VLLM_ENABLE_V1_MULTIPROCESSING"},
    { "value": "VLLM_WORKER_MULTIPROC_METHOD"},
    { "value": "TOKENIZER_ENABLE_CHAT_TEMPLATE"},
    { "value": "TOKENIZER_ADD_GENERATION_PROMPT"},
    { "value": "PYTHONPATH"},
    { "value": "DOCKERFILE_PATH"},
  ],
  worker: [  // Worker 配置项
    { "value": "enable-prefix-caching"},
    { "value": "quantization"},
    { "value": "enable-chunked-prefill"},
    { "value": "max-num-batched-tokens"},
    { "value": "enable-lora"},
    { "value": "max-loras"},
    { "value": "max-lora-rank"},
    { "value": "adapter-names"},
    { "value": "lora-paths"},
    { "value": "enable-reasoning"},
    { "value": "reasoning-parser"},
    { "value": "enable-control-vector"},
    { "value": "max-control-vectors"},
    { "value": "normalize-control-vector"},
    { "value": "control-vector-config-path"},
  ],
  api: [  
    
  ],
  task:[

  ]
};

const createFilter = (queryString) => {
  return (restaurant) => {
    return restaurant.value.toLowerCase().indexOf(queryString.toLowerCase()) === 0;
  };
}

const queryNewSearch = (queryString, cb) => {
  let currentCues;
  // 如果是通过"添加模型环境配置"按钮触发的，则使用envConfigCues
  // if (activeGroup.value && props.schema[activeGroup.value]?.allowAdd) {
  if (activeGroup.value == 'model-env') {
    currentCues = cues['worker_env'];
  } else {
    // 根据 configType 选择对应的 cues 列表
    currentCues = cues[props.configType] || cues.default;
  }
  const results = queryString
    ? currentCues.filter(createFilter(queryString))
    : currentCues;
  cb(results);
}

const handleNewSelect = (item) => {
    console.log('选择了:', item);
}


// 获取组件类型
const getComponentType = (config) => {
  const typeMap = {
    'el-input-number': 'el-input-number',
    'el-select': 'el-select',
    'el-autocomplete': 'el-autocomplete',
    'el-slider': 'el-slider',
    'el-switch': 'el-switch',
    'group': 'div',
  }
  return typeMap[config.component] ||
    config.component ||
    typeMap[typeof config.default] ||
    'el-input'
}

// 为el-autocomplete组件提供获取建议的方法
const getFetchSuggestions = (config) => {
  if (config.component === 'el-autocomplete' && config.options && Array.isArray(config.options)) {
    return (queryString, cb) => {
      const results = queryString 
        ? config.options.filter(option => {
            if (typeof option === 'string') {
              return option.toLowerCase().includes(queryString.toLowerCase())
            }
            return false
          })
        : config.options
      cb(results.map(option => ({ value: option })))
    }
  }
  return undefined
}

const handleCancel = () => {
  // 触发父组件关闭事件
  emit('cancel')
}
const handleSubmit = () => {
  // 这里可以添加验证逻辑
  emit('submit')
}

const dialogVisible = ref(false)
const newFieldForm = ref({
  key: '',
  label: '',
  val: ''
})

// 打开配置弹窗
const showAddDialog = (groupKey) => {
  newFieldForm.value = {  // 重置表单
    key: '',
    label: '',
    val: ''
  }
  activeGroup.value = groupKey
  dialogVisible.value = true
}

// 确认添加字段
const confirmAddField = () => {
  console.log('确认添加字段:', activeGroup.value);
  if (!newFieldForm.value.key) return

  const newConfig = {
    label: newFieldForm.value.key,
    placeholder: `请输入${newFieldForm.value.key}`,
    required: false,
    default: newFieldForm.value.val
  }

  // 分两种情况提交
  if (activeGroup.value) {
    emit('add-child-field', {
      schemaId: props.schemaId,
      parentKey: activeGroup.value,
      key: newFieldForm.value.key,
      config: newConfig
    })
  } else {
    emit('add-field', {
      key: newFieldForm.value.key,
      config: newConfig
    })
  }
  dialogVisible.value = false
  activeGroup.value = null
}

// 处理嵌套添加
const handleNestedAdd = ({ parentKey, key, config }) => {
  // 更新本地schema
  if (props.schema[parentKey]?.children) {
    props.schema[parentKey].children[key] = config
  }

  // 初始化表单数据
  if (formData.value[parentKey]) {
    formData.value[parentKey][key] = ''
  }
}

// 生成完整字段路径
const currentPath = computed(() => {
  return props.parentPath ? `${props.parentPath}.` : ''
})

// 获取字段完整路径
const fullPath = (key) => {
  return props.parentPath ? `${props.parentPath}.${key}` : key
}

// 动态生成字段验证规则
const getFieldRules = (config) => {
  const rules = []

  // 必填规则
  if (config.required) {
    rules.push({
      required: true,
      message: config.message || `${config.label}不能为空`,
      trigger: config.trigger || ['blur', 'change']
    })
  }
  // 递归处理子字段（关键修改点）
  if (config.children) {
    Object.entries(config.children).forEach(([childKey, childConfig]) => {
      rules.push(...getFieldRules(childConfig))
    })
  }

  return rules.length ? rules : null
}

// 全局表单规则（处理嵌套验证）
const formRules = computed(() => {
  return Object.entries(props.schema).reduce((rules, [key, config]) => {
    if (config.component !== 'group') {
      rules[fullPath(key)] = getFieldRules(config)
    }
    return rules
  }, {})
})

</script>

<style lang="scss" scoped>
/* 通过@import引入外部文件 */
@import "@/styles/DynamicForm.scss";
</style>