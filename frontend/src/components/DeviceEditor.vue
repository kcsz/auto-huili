<script setup lang="ts">
import { computed } from "vue";
import type { DeviceForm } from "../types";

const props = defineProps<{
  title: string;
  form: DeviceForm;
}>();

defineEmits<{
  submit: [];
  reset: [];
}>();

const isMumuMode = computed(() => props.form.device_type === "mumu");
</script>

<template>
  <section class="panel">
    <div class="section-head">
      <h2>{{ title }}</h2>
      <span class="muted">设备</span>
    </div>
    <div class="section-body">
      <el-form label-position="top">
        <el-form-item label="设备名称">
          <el-input v-model="form.name" placeholder="例如：MuMu-1" />
        </el-form-item>

        <el-row :gutter="12">
          <el-col :span="12">
            <el-form-item label="设备类型">
              <el-select v-model="form.device_type" style="width: 100%">
                <el-option label="mumu" value="mumu" />
                <el-option label="android" value="android" />
              </el-select>
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="连接模式">
              <el-select v-model="form.mode" style="width: 100%">
                <el-option label="local" value="local" />
                <el-option label="remote" value="remote" />
              </el-select>
            </el-form-item>
          </el-col>
        </el-row>

        <el-alert
          v-if="isMumuMode"
          type="info"
          :closable="false"
          show-icon
          title="MuMu 模式建议优先维护 emulator_index，serial 一般可以留空。"
        />
        <el-alert
          v-else
          type="warning"
          :closable="false"
          show-icon
          title="Android 真机或远程设备通常需要填写 serial。"
        />

        <el-form-item label="Serial">
          <el-input
            v-model="form.serial"
            :placeholder="isMumuMode ? 'MuMu 模式下一般可留空' : '例如：127.0.0.1:7555'"
          />
        </el-form-item>

        <el-row :gutter="12">
          <el-col :span="12">
            <el-form-item label="模拟器序号">
              <el-input-number v-model="form.emulator_index" :min="0" style="width: 100%" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="设备状态">
              <el-select v-model="form.status" style="width: 100%">
                <el-option label="idle" value="idle" />
                <el-option label="busy" value="busy" />
                <el-option label="offline" value="offline" />
                <el-option label="error" value="error" />
                <el-option label="disabled" value="disabled" />
              </el-select>
            </el-form-item>
          </el-col>
        </el-row>
      </el-form>
      <div class="form-actions">
        <el-button @click="$emit('reset')">重置</el-button>
        <el-button type="primary" @click="$emit('submit')">保存</el-button>
      </div>
    </div>
  </section>
</template>
