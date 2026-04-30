<script setup lang="ts">
import { computed } from "vue";
import type { Account, TaskForm, TaskTemplate } from "../types";

const props = defineProps<{
  form: TaskForm;
  accounts: Account[];
  templates: TaskTemplate[];
  selectedAccount: Account | null;
  status: {
    level: string;
    message: string;
  };
  precheckItems: Array<{
    key: string;
    label: string;
    passed: boolean;
    level: string;
    detail: string;
  }>;
}>();

defineEmits<{
  submit: [];
  submitAndRun: [];
}>();

const selectedTemplate = computed(() => props.templates.find((item) => item.id === props.form.template_id) ?? null);
const accountOptions = computed(() =>
  props.accounts.map((account) => ({
    id: account.id,
    label: account.real_name ? `${account.username} / ${account.real_name}` : account.username,
    ready: Boolean(account.device_id),
    detail: account.device_id ? `默认设备 #${account.device_id}` : "未绑定默认设备",
  })),
);

const templateHint = computed(() => {
  if (!props.form.account_id) {
    return "先选账号，再自动带出可用模板。";
  }
  if (!props.templates.length) {
    return "当前账号还没有模板，请先到模板管理创建。";
  }
  if (selectedTemplate.value) {
    return `当前模板：${selectedTemplate.value.name}`;
  }
  return "当前账号已有模板，但还没有选中。";
});

const currentFlowSummary = computed(() => {
  if (!props.selectedAccount) {
    return "先选择一个账号开始。";
  }
  const accountText = props.selectedAccount.real_name
    ? `${props.selectedAccount.username} / ${props.selectedAccount.real_name}`
    : props.selectedAccount.username;
  const deviceText = props.selectedAccount.device_id ? `设备 #${props.selectedAccount.device_id}` : "未绑定设备";
  const templateText = selectedTemplate.value?.name || "未选择模板";
  return `账号：${accountText}，模板：${templateText}，执行设备：${deviceText}`;
});

function statusType(level: string) {
  if (level === "success") return "success";
  if (level === "warning") return "warning";
  return "error";
}
</script>

<template>
  <section class="panel">
    <div class="section-head">
      <div>
        <h2>创建任务</h2>
        <span class="muted">个人使用建议优先走安全预演，再决定是否真实执行。</span>
      </div>
    </div>

    <div class="section-body">
      <div class="compact-insight-grid">
        <div class="launcher-shortcut-card">
          <div class="stage-title-row">
            <strong>推荐流程</strong>
            <el-tag type="success">更省事</el-tag>
          </div>
          <div class="meta-line">1. 先选账号</div>
          <div class="meta-line">2. 自动带出模板和默认设备</div>
          <div class="meta-line">3. 直接创建任务或预演任务</div>
        </div>

        <div class="launcher-shortcut-card">
          <div class="stage-title-row">
            <strong>当前选择</strong>
            <el-tag :type="statusType(status.level)">{{ status.level === "success" ? "可创建" : "待处理" }}</el-tag>
          </div>
          <div class="meta-line">{{ currentFlowSummary }}</div>
          <div class="meta-line">{{ templateHint }}</div>
        </div>
      </div>

      <el-form label-position="top">
        <div class="launcher-shortcut-card" style="margin-bottom: 16px">
          <div class="stage-title-row">
            <strong>执行前预检</strong>
            <el-tag :type="props.precheckItems.every((item) => item.level !== 'error') ? 'success' : 'danger'">
              {{ props.precheckItems.some((item) => item.level === "error") ? "存在阻塞项" : "可继续" }}
            </el-tag>
          </div>
          <div class="warning-list">
            <div v-for="item in props.precheckItems" :key="item.key" class="suggestion-item">
              <strong>[{{ item.level === "error" ? "未通过" : item.level === "warning" ? "提醒" : "正常" }}]</strong>
              {{ item.label }}：{{ item.detail }}
            </div>
          </div>
        </div>

        <el-form-item label="任务账号">
          <el-select v-model="form.account_id" filterable style="width: 100%" placeholder="请选择账号">
            <el-option
              v-for="account in accountOptions"
              :key="account.id"
              :label="account.label"
              :value="account.id"
            >
              <div class="readiness-cell">
                <span>{{ account.label }}</span>
                <span class="meta-line">{{ account.detail }}</span>
              </div>
            </el-option>
          </el-select>
        </el-form-item>

        <el-form-item label="任务模板">
          <el-select
            v-model="form.template_id"
            clearable
            style="width: 100%"
            :disabled="!form.account_id"
            placeholder="当前账号可用模板"
          >
            <el-option
              v-for="template in templates"
              :key="template.id"
              :label="template.name"
              :value="template.id"
            />
          </el-select>
        </el-form-item>

        <el-form-item label="执行设备">
          <el-input
            :model-value="selectedAccount?.device_id ? `#${selectedAccount.device_id}` : '当前账号还没有绑定默认设备'"
            readonly
          />
        </el-form-item>

        <el-collapse>
          <el-collapse-item name="advanced">
            <template #title>
              <span>高级选项</span>
            </template>
            <el-row :gutter="12">
              <el-col :span="12">
                <el-form-item label="任务类型">
                  <el-select v-model="form.task_type" style="width: 100%">
                    <el-option label="采集任务" value="collect" />
                    <el-option label="IPO 申购" value="ipo_subscribe" />
                    <el-option label="IPO 撤单" value="ipo_cancel" />
                    <el-option label="IPO 撤单预演（只检查不撤单）" value="ipo_cancel_preview" />
                    <el-option label="IPO 最大申购预演（只计算不提交）" value="ipo_preview" />
                    <el-option label="IPO 链路预演（取消 -> 最大申购 -> 再次取消）" value="ipo_test_chain" />
                  </el-select>
                </el-form-item>
              </el-col>
              <el-col :span="12">
                <el-form-item label="优先级">
                  <el-input-number v-model="form.priority" :min="1" style="width: 100%" />
                </el-form-item>
              </el-col>
            </el-row>
          </el-collapse-item>
        </el-collapse>

        <el-alert :type="statusType(status.level)" :closable="false" :title="status.message" show-icon />
      </el-form>

      <div class="form-actions">
        <el-button type="primary" @click="$emit('submit')">创建任务</el-button>
        <el-button type="success" @click="$emit('submitAndRun')">创建并立即执行</el-button>
      </div>
    </div>
  </section>
</template>
