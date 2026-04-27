<script setup lang="ts">
import type { AccountForm, Device } from "../types";

defineProps<{
  title: string;
  form: AccountForm;
  devices: Device[];
}>();

defineEmits<{
  submit: [];
  reset: [];
}>();
</script>

<template>
  <section class="panel">
    <div class="section-head">
      <h2>{{ title }}</h2>
      <span class="muted">账号</span>
    </div>
    <div class="section-body">
      <el-form label-position="top">
        <el-form-item label="账号">
          <el-input v-model="form.username" />
        </el-form-item>
        <el-form-item label="姓名">
          <el-input v-model="form.real_name" />
        </el-form-item>
        <el-form-item :label="title.includes('编辑') ? '新密码（留空则不修改）' : '密码'">
          <el-input v-model="form.password" show-password type="password" />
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
