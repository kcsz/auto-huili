<script setup lang="ts">
import { computed } from "vue";
import type { TaskDetailResponse, TaskItem, TaskStep } from "../types";

const TASK_TYPE_LABELS: Record<string, string> = {
  collect: "采集任务",
  ipo_subscribe: "IPO 申购",
  ipo_cancel: "IPO 撤单",
  ipo_preview: "IPO 最大可申购预演",
  ipo_cancel_preview: "IPO 撤单预演",
  ipo_test_chain: "IPO 链路预演",
};

const TASK_STATUS_LABELS: Record<string, string> = {
  queued: "排队中",
  assigned: "已分配",
  running: "执行中",
  saving_result: "回写结果",
  success: "已成功",
  done: "已完成",
  failed: "已失败",
  error: "异常",
  cancelled: "已取消",
  active: "进行中",
  warning: "告警",
};

const props = defineProps<{
  visible: boolean;
  task: TaskItem | null;
  steps: TaskStep[];
  summary: TaskDetailResponse["summary"] | null;
  issue: TaskDetailResponse["issue"] | null;
  diagnostics?: TaskDetailResponse["diagnostics"] | null;
  deviceLabel: (deviceId: number | null) => string;
}>();

defineEmits<{
  close: [];
  command: [command: "start" | "saving_result" | "finish_success" | "finish_failed", task: TaskItem];
  retry: [task: TaskItem];
  recoverDevice: [task: TaskItem];
  openPanel: [panel: "launcher" | "accounts" | "devices" | "tasks"];
}>();

function parseMaybeJson(value: unknown) {
  if (!value) return {};
  if (typeof value === "object") return value;
  if (typeof value === "string") {
    try {
      return JSON.parse(value);
    } catch {
      return { raw: value };
    }
  }
  return { raw: value };
}

function formatTaskType(taskType: string) {
  return TASK_TYPE_LABELS[taskType] || taskType || "未知任务";
}

function formatTaskStatus(status: string) {
  return TASK_STATUS_LABELS[status] || status || "未知状态";
}

function statusTagType(status: string) {
  if (["success", "done"].includes(status)) return "success";
  if (["failed", "error", "cancelled", "danger"].includes(status)) return "danger";
  if (["running", "saving_result", "assigned", "active", "warning"].includes(status)) return "warning";
  return "info";
}

function formatSeconds(value: number | null | undefined) {
  if (value === null || value === undefined) return "-";
  if (value < 60) return `${value}s`;
  const minutes = Math.floor(value / 60);
  const seconds = value % 60;
  return seconds ? `${minutes}m ${seconds}s` : `${minutes}m`;
}

function accountLabel(task: TaskItem) {
  if (task.real_name) return `${task.username || "-"} / ${task.real_name}`;
  return task.username || "-";
}

const normalizedTaskContext = computed(() => parseMaybeJson(props.task?.context_json));
const normalizedTaskResult = computed(() => parseMaybeJson(props.task?.result_json));
const normalizedSteps = computed(() =>
  props.steps.map((step) => ({
    ...step,
    payload: parseMaybeJson(step.payload_json),
  })),
);

const evidence = computed(() => props.task?.evidence ?? null);
const latestStep = computed(() => normalizedSteps.value[normalizedSteps.value.length - 1] ?? null);

const previewRows = computed(() => {
  const result = normalizedTaskResult.value as Record<string, unknown>;
  const rawRows = Array.isArray(result.results) ? result.results : [];
  return rawRows.map((item) => {
    const row = item as Record<string, unknown>;
    const preview = (row.preview || row.result || {}) as Record<string, unknown>;
    return {
      stockCode: String(preview.stock_code || row.stock_code || "-"),
      stockName: String(preview.stock_name || "-"),
      targetQty: String(preview.target_qty_limit || row.target_qty || "-"),
      calculatedQty: String(preview.calculated_qty || "-"),
      maxByCash: String(preview.max_by_cash || "-"),
      price: String(preview.price || "-"),
      cash: String(preview.cash || result.cash || "-"),
      message: String(preview.message || "-"),
      ok: Boolean(preview.ok),
    };
  });
});

const subscribeRows = computed(() => {
  const result = normalizedTaskResult.value as Record<string, unknown>;
  const rawRows = Array.isArray(result.results) ? result.results : [];
  return rawRows.map((item) => {
    const row = item as Record<string, unknown>;
    const rawResult = Array.isArray(row.result) ? row.result : [];
    const matchedOrder = (row.matched_order || {}) as Record<string, unknown>;
    const ok = typeof row.success === "boolean" ? row.success : Boolean(rawResult[7]);
    return {
      stockCode: String(row.stock_code || rawResult[1] || "-"),
      targetQty: String(row.target_qty || "-"),
      actualQty: String(matchedOrder["数量"] || rawResult[2] || "-"),
      amount: String(matchedOrder["总额"] || rawResult[4] || "-"),
      fee: String(matchedOrder["手续费"] || rawResult[5] || "-"),
      status: String(matchedOrder["状态"] || (ok ? "已确认" : "未确认")),
      message: String(row.message || rawResult[6] || "-"),
      ok,
      confirmedByRecord: Boolean(row.confirmed_by_record),
    };
  });
});

const cancelPreviewRows = computed(() => {
  const result = normalizedTaskResult.value as Record<string, unknown>;
  const preview = (result.preview || {}) as Record<string, unknown>;
  const rows = Array.isArray(preview.results) ? preview.results : [];
  return rows.map((item) => {
    const row = item as Record<string, unknown>;
    return {
      stockCode: String(row.stock_code || "-"),
      found: Boolean(row.found),
      cancelable: Boolean(row.cancelable),
      currentStatus: String(row.current_status || "-"),
      currentQty: String(row.current_qty || "-"),
      currentAmount: String(row.current_amount || "-"),
      message: String(row.message || "-"),
    };
  });
});

const cancelRows = computed(() => {
  const result = normalizedTaskResult.value as Record<string, unknown>;
  const rawRows = Array.isArray(result.result) ? result.result : [];
  return rawRows.map((item) => {
    const row = item as Record<string, unknown>;
    const matchedOrder = (row.matched_order || {}) as Record<string, unknown>;
    return {
      stockCode: String(row["代码"] || "-"),
      status: String(row["状态"] || "-"),
      rawStatus: String(row["原始状态"] || ""),
      ok: Boolean(row["成功"]),
      confirmedByRecord: Boolean(row.confirmed_by_record),
      noActionNeeded: Boolean(row.no_action_needed),
      matchedStatus: String(matchedOrder["状态"] || ""),
    };
  });
});

const chainPreview = computed(() => {
  const result = normalizedTaskResult.value as Record<string, unknown>;
  return (result.chain_preview || {}) as Record<string, unknown>;
});

const chainSubscribeRows = computed(() => {
  const rawRows = Array.isArray(chainPreview.value.subscribe_preview) ? chainPreview.value.subscribe_preview : [];
  return rawRows.map((item) => {
    const row = item as Record<string, unknown>;
    const preview = (row.preview || {}) as Record<string, unknown>;
    return {
      stockCode: String(row.stock_code || preview.stock_code || "-"),
      targetQty: String(row.target_qty || preview.target_qty_limit || "-"),
      calculatedQty: String(preview.calculated_qty || "-"),
      maxByCash: String(preview.max_by_cash || "-"),
      price: String(preview.price || "-"),
      message: String(preview.message || "-"),
      ok: Boolean(preview.ok),
    };
  });
});

const chainCancelBeforeRows = computed(() => {
  const cancelBefore = (chainPreview.value.cancel_before || {}) as Record<string, unknown>;
  const rows = Array.isArray(cancelBefore.results) ? cancelBefore.results : [];
  return rows.map((item) => item as Record<string, unknown>);
});

const chainCancelAfterRows = computed(() => {
  const cancelAfter = (chainPreview.value.cancel_after || {}) as Record<string, unknown>;
  const rows = Array.isArray(cancelAfter.results) ? cancelAfter.results : [];
  return rows.map((item) => item as Record<string, unknown>);
});
</script>

<template>
  <el-drawer :model-value="visible" size="42%" title="任务详情" class="task-detail-drawer" @close="$emit('close')">
    <div v-if="task" class="task-detail-panel">
      <div class="launcher-shortcut-grid task-detail-summary-grid">
        <div class="launcher-shortcut-card task-detail-card">
          <div class="stage-title-row">
            <strong>任务概览</strong>
            <el-tag :type="statusTagType(task.status)">{{ formatTaskStatus(task.status) }}</el-tag>
          </div>
          <div class="meta-line">{{ formatTaskType(task.task_type) }}</div>
          <div class="meta-line">{{ accountLabel(task) }}</div>
          <div class="meta-line">{{ deviceLabel(task.device_id) }}</div>
          <div class="meta-line">优先级：{{ task.priority }}</div>
        </div>

        <div class="launcher-shortcut-card task-detail-card">
          <div class="stage-title-row">
            <strong>执行摘要</strong>
            <el-tag type="info">{{ summary?.current_stage_label || "待更新" }}</el-tag>
          </div>
          <div class="meta-line">执行环节：{{ summary?.execution_segment_label || "-" }}</div>
          <div class="meta-line">最新步骤：{{ summary?.latest_step_label || summary?.latest_step_name || "-" }}</div>
          <div class="meta-line">最近错误：{{ summary?.latest_error || task.error_message || "-" }}</div>
          <div class="meta-line">重试次数：{{ task.retry_count }}</div>
        </div>
      </div>

      <div v-if="issue && issue.category !== 'none'" class="issue-card task-detail-card" :data-severity="issue.severity">
        <div class="stage-title-row">
          <strong>异常分类</strong>
          <el-tag :type="statusTagType(issue.severity)">{{ issue.label }}</el-tag>
        </div>
        <div class="meta-line">异常环节：{{ issue.execution_segment_label || summary?.execution_segment_label || "-" }}</div>
        <div class="meta-line">{{ issue.message || "暂无详细信息" }}</div>
        <div class="meta-line" v-if="issue.suggestion">建议：{{ issue.suggestion }}</div>
      </div>

      <div v-if="task.task_type === 'ipo_preview' && previewRows.length" class="issue-card task-detail-card" data-severity="info">
        <div class="stage-title-row">
          <strong>IPO 预演结果</strong>
          <el-tag type="info">仅计算，不提交</el-tag>
        </div>
        <div v-for="row in previewRows" :key="`${row.stockCode}-${row.targetQty}`" class="suggestion-item">
          <strong>{{ row.stockCode }} {{ row.stockName }}</strong>
          目标 {{ row.targetQty }}，计算 {{ row.calculatedQty }}，现金上限 {{ row.maxByCash }}，价格 {{ row.price }}，可用资金 {{ row.cash }}。{{ row.message }}
        </div>
      </div>

      <div v-if="task.task_type === 'ipo_subscribe' && subscribeRows.length" class="issue-card task-detail-card" data-severity="info">
        <div class="stage-title-row">
          <strong>IPO 申购结果</strong>
          <el-tag :type="subscribeRows.every((row) => row.ok) ? 'success' : 'warning'">
            {{ subscribeRows.every((row) => row.ok) ? "已确认" : "有未确认" }}
          </el-tag>
        </div>
        <div v-for="row in subscribeRows" :key="`${row.stockCode}-${row.targetQty}`" class="suggestion-item">
          <strong>{{ row.stockCode }}</strong>
          目标 {{ row.targetQty }}，实际 {{ row.actualQty }}，金额 {{ row.amount }}，手续费 {{ row.fee }}，
          状态 {{ row.status }}。{{ row.confirmedByRecord ? "已通过认购记录复核。" : "未通过认购记录复核。" }}{{ row.message }}
        </div>
      </div>

      <div v-if="task.task_type === 'ipo_cancel_preview' && cancelPreviewRows.length" class="issue-card task-detail-card" data-severity="info">
        <div class="stage-title-row">
          <strong>撤单预演结果</strong>
          <el-tag type="info">只检查，不撤单</el-tag>
        </div>
        <div v-for="row in cancelPreviewRows" :key="row.stockCode" class="suggestion-item">
          <strong>{{ row.stockCode }}</strong>
          当前状态 {{ row.currentStatus }}，数量 {{ row.currentQty }}，金额 {{ row.currentAmount }}，
          {{ row.cancelable ? "可撤单" : "不可撤单" }}。{{ row.message }}
        </div>
      </div>

      <div v-if="task.task_type === 'ipo_cancel' && cancelRows.length" class="issue-card task-detail-card" data-severity="info">
        <div class="stage-title-row">
          <strong>IPO 撤销结果</strong>
          <el-tag :type="cancelRows.every((row) => row.ok) ? 'success' : 'warning'">
            {{ cancelRows.every((row) => row.ok) ? "已确认" : "有未确认" }}
          </el-tag>
        </div>
        <div v-for="row in cancelRows" :key="row.stockCode" class="suggestion-item">
          <strong>{{ row.stockCode }}</strong>
          状态 {{ row.status }}。
          {{ row.noActionNeeded ? "本来没有有效申购，无需执行撤销。" : row.confirmedByRecord ? "已通过撤销记录复核。" : "未通过撤销记录复核。" }}
          <span v-if="row.matchedStatus">记录状态：{{ row.matchedStatus }}。</span>
          <span v-if="row.rawStatus">原始返回：{{ row.rawStatus }}。</span>
        </div>
      </div>

      <div v-if="task.task_type === 'ipo_test_chain'" class="issue-card task-detail-card" data-severity="info">
        <div class="stage-title-row">
          <strong>链路预演结果</strong>
          <el-tag type="info">取消 → 最大申购 → 再次取消</el-tag>
        </div>
        <div v-if="chainCancelBeforeRows.length" class="meta-line">步骤 1：先检查当前是否存在可撤单记录</div>
        <div v-for="row in chainCancelBeforeRows" :key="`before-${String(row.stock_code || '-')}`" class="suggestion-item">
          <strong>{{ String(row.stock_code || "-") }}</strong>
          当前状态 {{ String(row.current_status || "-") }}，{{ row.cancelable ? "可撤单" : "不可撤单" }}。{{ String(row.message || "-") }}
        </div>
        <div v-if="chainSubscribeRows.length" class="meta-line" style="margin-top: 10px">步骤 2：最大申购只做金额和数量预演</div>
        <div v-for="row in chainSubscribeRows" :key="`subscribe-${row.stockCode}`" class="suggestion-item">
          <strong>{{ row.stockCode }}</strong>
          目标 {{ row.targetQty }}，计算 {{ row.calculatedQty }}，现金上限 {{ row.maxByCash }}，价格 {{ row.price }}。{{ row.message }}
        </div>
        <div v-if="chainCancelAfterRows.length" class="meta-line" style="margin-top: 10px">步骤 3：根据预演结果判断“若已申购”后是否还能撤单</div>
        <div v-for="row in chainCancelAfterRows" :key="`after-${String(row.stock_code || '-')}`" class="suggestion-item">
          <strong>{{ String(row.stock_code || "-") }}</strong>
          预测状态 {{ String(row.projected_status || "-") }}，预测数量 {{ String(row.projected_qty || "-") }}，
          {{ row.cancelable ? "可继续撤单" : "无可撤单记录" }}。{{ String(row.message || "-") }}
        </div>
      </div>

      <div v-if="task.allowed_actions" class="issue-card task-detail-card">
        <div class="stage-title-row">
          <strong>可执行操作</strong>
          <el-tag type="warning">调试 / 兜底</el-tag>
        </div>
        <el-space wrap class="launcher-actions" style="margin-top: 8px">
          <el-button v-if="task.allowed_actions.start" size="small" type="primary" @click="$emit('command', 'start', task)">开始</el-button>
          <el-button v-if="task.allowed_actions.saving_result" size="small" @click="$emit('command', 'saving_result', task)">回写</el-button>
          <el-button v-if="task.allowed_actions.finish_success" size="small" type="success" @click="$emit('command', 'finish_success', task)">成功</el-button>
          <el-button v-if="task.allowed_actions.finish_failed" size="small" type="danger" @click="$emit('command', 'finish_failed', task)">失败</el-button>
          <el-button v-if="task.allowed_actions.retry" size="small" type="warning" @click="$emit('retry', task)">重试</el-button>
        </el-space>
      </div>

      <div class="issue-card task-detail-card" v-if="diagnostics">
        <div class="stage-title-row">
          <strong>运行诊断</strong>
          <el-tag :type="statusTagType(diagnostics.overall_severity)">{{ diagnostics.overall_severity }}</el-tag>
        </div>
        <div class="meta-line">总耗时：{{ formatSeconds(diagnostics.total_runtime_seconds) }}</div>
        <div class="meta-line">当前等待：{{ formatSeconds(diagnostics.current_wait_seconds) }}</div>
        <div class="meta-line" v-if="diagnostics.slowest_step">
          最慢步骤：{{ diagnostics.slowest_step.step_label }} / {{ formatSeconds(diagnostics.slowest_step.duration_seconds) }}
        </div>
      </div>

      <el-divider />
      <h3 class="task-detail-heading">最近证据</h3>
      <div v-if="evidence && (evidence.screenshots.length || evidence.log_excerpt.length)" class="evidence-stack">
        <div v-if="evidence.screenshots.length" class="issue-card task-detail-card" data-severity="warning">
          <div class="stage-title-row">
            <strong>截图</strong>
            <span class="meta-line">{{ evidence.screenshots.length }} 个文件</span>
          </div>
          <div class="evidence-gallery">
            <a
              v-for="shot in evidence.screenshots"
              :key="shot.url"
              class="evidence-shot"
              :href="shot.url"
              target="_blank"
              rel="noreferrer"
            >
              <img :src="shot.url" :alt="shot.name" />
              <span class="meta-line">{{ shot.name }}</span>
            </a>
          </div>
        </div>

        <div v-if="evidence.log_excerpt.length" class="issue-card task-detail-card" data-severity="success">
          <div class="stage-title-row">
            <strong>最近日志</strong>
            <a v-if="evidence.log_file" class="meta-line" :href="evidence.log_file" target="_blank" rel="noreferrer">打开完整日志</a>
          </div>
          <pre class="json-box">{{ evidence.log_excerpt.join("\n") }}</pre>
        </div>
      </div>
      <el-empty v-else description="暂无最近截图或日志摘录" />

      <el-divider />
      <h3 class="task-detail-heading">最近步骤</h3>
      <div v-if="latestStep" class="task-step task-detail-card">
        <div class="task-step-head">
          <strong>{{ latestStep.step_label || latestStep.step_name }}</strong>
          <el-tag size="small" :type="statusTagType(latestStep.status)">{{ formatTaskStatus(latestStep.status) }}</el-tag>
        </div>
        <div class="meta-line">{{ latestStep.created_at || "-" }}</div>
        <div class="meta-line">错误：{{ latestStep.error_message || "-" }}</div>
        <pre class="json-box">{{ JSON.stringify(latestStep.payload || {}, null, 2) }}</pre>
      </div>
      <el-empty v-else description="暂无步骤记录" />

      <el-divider />
      <el-collapse class="task-detail-collapse">
        <el-collapse-item name="deep-debug">
          <template #title>
            <div class="stage-title-row" style="width: 100%">
              <strong>深度排障信息</strong>
              <el-tag type="info">完整步骤 / 上下文 / 结果</el-tag>
            </div>
          </template>

          <h3 class="task-detail-heading">完整步骤</h3>
          <div v-if="normalizedSteps.length">
            <div v-for="step in normalizedSteps" :key="step.id" class="task-step task-detail-card">
              <div class="task-step-head">
                <strong>{{ step.step_label || step.step_name }}</strong>
                <el-tag size="small" :type="statusTagType(step.status)">{{ formatTaskStatus(step.status) }}</el-tag>
              </div>
              <div class="meta-line">{{ step.created_at || "-" }}</div>
              <div class="meta-line">错误：{{ step.error_message || "-" }}</div>
              <pre class="json-box">{{ JSON.stringify(step.payload || {}, null, 2) }}</pre>
            </div>
          </div>
          <el-empty v-else description="暂无步骤记录" />

          <h3 class="task-detail-heading">上下文</h3>
          <pre class="json-box">{{ JSON.stringify(normalizedTaskContext, null, 2) }}</pre>

          <h3 class="task-detail-heading">结果</h3>
          <pre class="json-box">{{ JSON.stringify(normalizedTaskResult, null, 2) }}</pre>
        </el-collapse-item>
      </el-collapse>
    </div>

    <el-empty v-else description="请选择任务" />
  </el-drawer>
</template>
