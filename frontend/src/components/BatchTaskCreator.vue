<script setup lang="ts">
import { computed } from "vue";
import type { BatchTaskForm, TaskTemplate } from "../types";

const props = defineProps<{
  form: BatchTaskForm;
  templates: TaskTemplate[];
  accountCount: number;
  readyTemplateCount: number;
}>();

defineEmits<{
  submit: [];
  submitAndRun: [];
}>();

const taskTypeOptions = [
  { label: "批量采集", value: "collect" },
  { label: "批量 IPO 申购", value: "ipo_subscribe" },
  { label: "批量 IPO 撤单", value: "ipo_cancel" },
  { label: "批量采集优惠券", value: "coupon_collect" },
];

const collectScopeOptions = [
  { label: "资产与持仓", value: "assets_positions" },
  { label: "IPO 记录", value: "ipo_records" },
  { label: "全量采集", value: "full" },
];

function resolveTemplateType(taskType: string) {
  return taskType === "coupon_collect" || taskType.startsWith("ipo_") ? "collect" : taskType;
}

const matchedTemplateCount = computed(
  () =>
    props.templates.filter(
      (item) =>
        Boolean(item.enabled) &&
        String(item.template_type || item.task_type || "") === resolveTemplateType(props.form.task_type),
    ).length,
);

const batchTitle = computed(() => {
  if (props.form.task_type === "collect") {
    const scopeLabelMap: Record<string, string> = {
      assets_positions: "资产与持仓",
      ipo_records: "IPO 记录",
      full: "全量采集",
    };
    return `全账户批量采集 - ${scopeLabelMap[props.form.collect_scope] || "资产与持仓"}`;
  }
  if (props.form.task_type === "ipo_subscribe") {
    if (!props.form.stock_code) return "全账户批量申购";
    if (props.form.target_qty_mode === "fixed" && props.form.target_qty) {
      return `全账户批量申购 - ${props.form.stock_code} - ${props.form.target_qty}`;
    }
    return `全账户批量申购 - ${props.form.stock_code} - 最大申购`;
  }
  if (props.form.task_type === "ipo_cancel") {
    return props.form.stock_code ? `全账户批量撤单 - ${props.form.stock_code}` : "全账户批量撤单";
  }
  return "全账户批量采集优惠券";
});

const taskHint = computed(() => {
  if (props.form.task_type === "collect") {
    return "适合统一采集全部账号的资产、持仓或 IPO 记录。";
  }
  if (props.form.task_type === "ipo_subscribe") {
    return "对所有已配置申购模板的账号发起同一只新股申购。";
  }
  if (props.form.task_type === "ipo_cancel") {
    return "对所有已配置撤单模板的账号发起同一只新股撤单。";
  }
  return "对所有已配置模板的账号采集优惠券信息。";
});
</script>

<template>
  <section class="panel">
    <div class="section-head">
      <div>
        <h2>批量任务</h2>
        <span class="muted">面向“所有账户一次操作”的业务入口，优先覆盖你的日常高频场景。</span>
      </div>
    </div>

    <div class="section-body">
      <div class="compact-insight-grid">
        <div class="launcher-shortcut-card">
          <div class="stage-title-row">
            <strong>执行范围</strong>
            <el-tag type="warning">全部账户</el-tag>
          </div>
          <div class="meta-line">启用账号：{{ accountCount }}</div>
          <div class="meta-line">匹配模板：{{ matchedTemplateCount }}</div>
          <div class="meta-line">模板总就绪：{{ readyTemplateCount }}</div>
        </div>

        <div class="launcher-shortcut-card">
          <div class="stage-title-row">
            <strong>本次动作</strong>
            <el-tag type="info">业务视角</el-tag>
          </div>
          <div class="meta-line">{{ batchTitle }}</div>
          <div class="meta-line">{{ taskHint }}</div>
          <div class="meta-line">系统会按账号自己的同类模板展开任务。</div>
        </div>
      </div>

      <el-form label-position="top">
        <el-form-item label="批量任务类型">
          <el-select v-model="form.task_type" style="width: 100%">
            <el-option
              v-for="option in taskTypeOptions"
              :key="option.value"
              :label="option.label"
              :value="option.value"
            />
          </el-select>
        </el-form-item>

        <el-form-item v-if="form.task_type === 'collect'" label="采集范围">
          <el-segmented v-model="form.collect_scope" :options="collectScopeOptions" block />
        </el-form-item>

        <template v-if="form.task_type === 'ipo_subscribe'">
          <el-form-item label="新股代码">
            <el-input v-model="form.stock_code" placeholder="例如 1609" />
          </el-form-item>
          <el-form-item label="申购方式">
            <el-radio-group v-model="form.target_qty_mode">
              <el-radio-button label="max">最大申购</el-radio-button>
              <el-radio-button label="fixed">固定数量</el-radio-button>
            </el-radio-group>
          </el-form-item>
          <el-form-item v-if="form.target_qty_mode === 'fixed'" label="固定申购数量">
            <el-input-number v-model="form.target_qty" :min="1" style="width: 100%" />
          </el-form-item>
        </template>

        <el-form-item v-if="form.task_type === 'ipo_cancel'" label="撤单代码">
          <el-input v-model="form.stock_code" placeholder="例如 1609" />
        </el-form-item>

        <el-form-item label="优先级">
          <el-input-number v-model="form.priority" :min="1" style="width: 100%" />
        </el-form-item>

        <el-alert
          type="info"
          :closable="false"
          show-icon
          :title="taskHint"
        />
      </el-form>

      <div class="form-actions">
        <el-button type="primary" @click="$emit('submit')">创建批次</el-button>
        <el-button type="success" @click="$emit('submitAndRun')">创建并立即执行</el-button>
      </div>
    </div>
  </section>
</template>
