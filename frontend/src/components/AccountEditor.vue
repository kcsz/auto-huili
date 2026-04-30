<script setup lang="ts">
import { computed } from "vue";
import type { AccountForm, Device } from "../types";

const props = defineProps<{
  title: string;
  form: AccountForm;
  devices: Device[];
}>();

defineEmits<{
  submit: [];
  reset: [];
}>();

const isEditing = computed(() => props.title.includes("#"));
const passwordLabel = computed(() => (isEditing.value ? "新密码" : "密码"));
const passwordTip = computed(() =>
  isEditing.value
    ? "编辑账户时不会显示原密码。留空表示保留当前密码，只有输入新密码时才会覆盖。"
    : "创建账户时必须填写登录密码，保存后系统会进行可逆编码存储。",
);
</script>

<template>
  <section class="panel">
    <div class="section-head">
      <h2>{{ title }}</h2>
      <span class="muted">账户</span>
    </div>
    <div class="section-body">
      <el-form label-position="top">
        <el-form-item label="账号">
          <el-input v-model="form.username" />
        </el-form-item>
        <el-form-item label="姓名">
          <el-input v-model="form.real_name" />
        </el-form-item>
        <el-form-item :label="passwordLabel">
          <el-input v-model="form.password" show-password type="password" />
          <div class="field-tip">{{ passwordTip }}</div>
        </el-form-item>
        <el-form-item label="绑定设备">
          <el-select v-model="form.device_id" clearable style="width: 100%">
            <el-option
              v-for="device in devices"
              :key="device.id"
              :label="`${device.name} (#${device.id})`"
              :value="device.id"
            />
          </el-select>
        </el-form-item>
      </el-form>
      <div class="form-actions">
        <el-button @click="$emit('reset')">重置</el-button>
        <el-button type="primary" @click="$emit('submit')">保存</el-button>
      </div>
    </div>
  </section>
</template>

<style scoped>
.field-tip {
  margin-top: 6px;
  font-size: 12px;
  line-height: 1.5;
  color: var(--el-text-color-secondary);
}
</style>
