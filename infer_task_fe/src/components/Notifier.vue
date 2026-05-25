<template>
    <div class="notifier-container">
        <!-- is notify -->
        <el-form-item label="是否dingding通知" prop="isSendNotify">
            <el-radio-group v-model="modelValue.isSendNotify" @change="handleValueChange">
                <el-radio label="notify">是</el-radio>
                <el-radio label="noneNotify">否</el-radio>
            </el-radio-group>
        </el-form-item>

        <!-- notify params -->
        <template v-if="modelValue.isSendNotify === 'notify'">
            <!-- 机器人选择 -->
            <el-form-item label="通知业务组" prop="robotName">
                <el-select v-model="modelValue.robotName" placeholder="请选择业务组" @change="handleValueChange">
                    <el-option label="工程组" value="default" />
                    <!-- 可以添加更多机器人选项 -->
                    <el-option label="poly" value="poly" />
                    <el-option label="zlm" value="zlm" />
                </el-select>
            </el-form-item>

            <el-form-item label="手机号码" prop="phoneNumber">
                <el-input v-model="modelValue.phoneNumber" placeholder="请输入手机号（可不填，填写后会在对应群@指定用户）" clearable />
            </el-form-item>
        </template>
    </div>
</template>

<script setup>
import { defineProps, defineEmits } from 'vue'

const props = defineProps({
    modelValue: {
        type: Object,
        required: true,
        default: () => ({
            isSendNotify: 'notify',
            notifyType: 'dingding_webhook',
            robotName: 'default',
            phoneNumber: ''
        })
    }
})

const emit = defineEmits([
    'update:modelValue'
])

const handleValueChange = () => {
    emit('update:modelValue', { ...props.modelValue })
}

</script>

<style scoped>
.full-width-input {
    width: 100%;
}
</style>