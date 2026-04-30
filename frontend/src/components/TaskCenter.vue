<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { adminApi } from "../api/admin";
import type { Account, Device, TaskBatch, TaskItem } from "../types";

const TASK_CENTER_STORAGE_KEY = "auto_huili_task_center_preferences";

const TASK_TYPE_LABELS: Record<string, string> = {
  collect: "采集任务",
  ipo_subscribe: "IPO 申购",
  ipo_cancel: "IPO 撤单",
  ipo_preview: "IPO 最大申购预演",
  coupon_collect: "采集优惠券",
};

const TASK_STATUS_LABELS: Record<string, string> = {
  queued: "排队中",
  assigned: "已指派",
  running: "执行中",
  saving_result: "结果回写",
  success: "已成功",
  done: "已完成",
  failed: "已失败",
  error: "异常",
  cancelled: "已取消",
  active: "活动中",
  warning: "告警",
};
const TERMINAL_SUCCESS_STATUSES = new Set(["success", "done"]);
const CURRENT_RISK_STATUSES = new Set(["queued", "assigned", "running", "saving_result", "active", "warning", "failed", "error", "cancelled"]);

const props = defineProps<{
  accounts: Account[];
  batches: TaskBatch[];
  tasks: TaskItem[];
  devices: Device[];
  highlightedTaskId?: number | null;
}>();

const emit = defineEmits<{
  assign: [task: TaskItem];
  detail: [task: TaskItem];
  retry: [task: TaskItem];
  cancel: [task: TaskItem];
  command: [command: "start" | "saving_result" | "finish_success" | "finish_failed", task: TaskItem];
  batchCommand: [command: "start" | "saving_result" | "finish_success" | "finish_failed", tasks: TaskItem[]];
  batchAssign: [payload: { tasks: TaskItem[]; deviceId: number | null }];
  batchRetry: [tasks: TaskItem[]];
  batchCancel: [tasks: TaskItem[]];
  jumpPanel: [panel: "launcher" | "devices" | "tasks"];
  refresh: [];
}>();

const riskFilter = ref("all");
const sortMode = ref("attention");
const batchDeviceId = ref<number | null>(null);
const selectedRows = ref<TaskItem[]>([]);
const selectedBatchId = ref<number | null>(null);
const batchDetailLoading = ref(false);
const selectedBatchDetail = ref<TaskBatch | null>(null);
const selectedBatchTasks = ref<TaskItem[]>([]);

function loadPreferences() {
  try {
    const raw = window.localStorage.getItem(TASK_CENTER_STORAGE_KEY);
    if (!raw) return;
    const parsed = JSON.parse(raw) as { riskFilter?: string; sortMode?: string };
    if (parsed.riskFilter) riskFilter.value = parsed.riskFilter;
    if (parsed.sortMode) sortMode.value = parsed.sortMode;
  } catch {
    // ignore invalid local preferences
  }
}

function savePreferences() {
  window.localStorage.setItem(
    TASK_CENTER_STORAGE_KEY,
    JSON.stringify({
      riskFilter: riskFilter.value,
      sortMode: sortMode.value,
    }),
  );
}

function formatTaskType(taskType: string) {
  return TASK_TYPE_LABELS[taskType] || taskType || "未知任务";
}

function formatTaskStatus(status: string) {
  return TASK_STATUS_LABELS[status] || status || "未知状态";
}

function tagType(status: string) {
  if (["success", "done"].includes(status)) return "success";
  if (["failed", "error", "cancelled"].includes(status)) return "danger";
  if (["running", "saving_result", "assigned", "active", "warning"].includes(status)) return "warning";
  return "info";
}

function isTerminalSuccessTask(task: TaskItem) {
  return TERMINAL_SUCCESS_STATUSES.has(task.status);
}

function isCurrentRiskTask(task: TaskItem) {
  return CURRENT_RISK_STATUSES.has(task.status) && !isTerminalSuccessTask(task);
}

function riskLevel(task: TaskItem) {
  if (isTerminalSuccessTask(task)) return "success";
  return task.diagnostics?.overall_severity || "info";
}

function riskLabel(task: TaskItem) {
  const severity = riskLevel(task);
  if (severity === "danger") return "高风险";
  if (severity === "warning") return "需关注";
  if (severity === "success") return "正常";
  return "待判断";
}

function deviceName(task: TaskItem) {
  const device = props.devices.find((item) => item.id === task.device_id);
  if (!task.device_id) return "未绑定设备";
  return device?.name || `设备 #${task.device_id}`;
}

function accountLabel(task: TaskItem) {
  if (task.real_name) return `${task.username || "-"} / ${task.real_name}`;
  return task.username || "-";
}

function accountNameById(accountId: number) {
  const account = props.accounts.find((item) => item.id === accountId);
  if (!account) return `账号 #${accountId}`;
  return account.real_name || account.username;
}

function canRetry(task: TaskItem) {
  if (task.allowed_actions) return task.allowed_actions.retry;
  return ["failed", "cancelled", "error"].includes(task.status);
}

function canAssign(task: TaskItem) {
  if (task.allowed_actions) return task.allowed_actions.assign;
  return ["queued", "assigned"].includes(task.status);
}

function canCancel(task: TaskItem) {
  if (task.allowed_actions) return task.allowed_actions.cancel;
  return ["queued", "assigned", "running"].includes(task.status);
}

function canStart(task: TaskItem) {
  return Boolean(task.allowed_actions?.start);
}

function canSavingResult(task: TaskItem) {
  return Boolean(task.allowed_actions?.saving_result);
}

function canFinishSuccess(task: TaskItem) {
  return Boolean(task.allowed_actions?.finish_success);
}

function canFinishFailed(task: TaskItem) {
  return Boolean(task.allowed_actions?.finish_failed);
}

function nextActionLabel(task: TaskItem) {
  if (task.issue?.category === "capacity") return "等待设备";
  if (canStart(task)) return "可开始";
  if (canSavingResult(task)) return "回写结果";
  if (canFinishSuccess(task)) return "确认成功";
  if (canFinishFailed(task) && ["queued", "assigned", "running", "saving_result"].includes(task.status)) return "人工处理";
  if (canAssign(task)) return task.device_id ? "等 Worker 领取" : "先绑设备";
  if (canRetry(task)) return "可重试";
  if (["success", "done"].includes(task.status)) return "已完成";
  if (task.status === "cancelled") return "已取消";
  return "观察中";
}

function nextActionDetail(task: TaskItem) {
  if (task.issue?.suggestion) return task.issue.suggestion;
  if (task.issue?.category === "capacity") return "当前没有空闲设备，任务会先排队等待。";
  if (canStart(task)) return "设备和任务均已就绪，可以直接开始执行。";
  if (canSavingResult(task)) return "核心动作已完成，进入结果回写阶段。";
  if (canFinishSuccess(task)) return "结果已稳定，可以做成功收口。";
  if (canFinishFailed(task)) return "任务卡住或失败时，可人工记录原因后收口。";
  if (canAssign(task)) return task.device_id ? "等待 Worker 自动消费。" : "先去设备页或账号页补齐设备绑定。";
  if (canRetry(task)) return "支持重新入队，适合快速恢复。";
  return task.summary?.latest_step_label || task.summary?.latest_step_name || "-";
}

function executionSegmentLabel(task: TaskItem) {
  return task.summary?.execution_segment_label || task.summary?.current_stage_label || "-";
}

function diagnosticSummary(task: TaskItem) {
  if (isTerminalSuccessTask(task)) return "任务已成功，历史诊断仅供追溯。";
  return task.summary?.latest_error || task.error_message || "暂无明显异常";
}

function issueLabel(task: TaskItem) {
  if (isTerminalSuccessTask(task)) return "无当前异常";
  return task.issue?.label || "无";
}

function firstEvidenceLine(task: TaskItem) {
  return task.evidence?.log_excerpt?.[0] || "暂无最近证据";
}

function filteredEvidenceLines(task: TaskItem) {
  return (task.evidence?.log_excerpt || []).slice(0, 5);
}

function evidenceSummary(task: TaskItem) {
  const shots = task.evidence?.screenshots?.length || 0;
  const logs = task.evidence?.log_excerpt?.length || 0;
  if (!shots && !logs) return "暂无证据";
  return `截图 ${shots} / 日志 ${logs}`;
}

function evidenceTagType(task: TaskItem) {
  if (task.evidence?.screenshots?.length || task.error_message) return "danger";
  if (task.evidence?.log_excerpt?.length) return "warning";
  return "info";
}

function rowClassName({ row }: { row: TaskItem }) {
  return row.id === props.highlightedTaskId ? "latest-task-row" : "";
}

function onSelectionChange(rows: TaskItem[]) {
  selectedRows.value = rows;
}

const summaryCards = computed(() => ({
  total: props.tasks.length,
  queued: props.tasks.filter((item) => item.status === "queued").length,
  running: props.tasks.filter((item) => ["assigned", "running", "saving_result"].includes(item.status)).length,
  success: props.tasks.filter((item) => ["success", "done"].includes(item.status)).length,
  failed: props.tasks.filter((item) => ["failed", "error", "cancelled"].includes(item.status)).length,
  danger: props.tasks.filter((item) => isCurrentRiskTask(item) && riskLevel(item) === "danger").length,
  warning: props.tasks.filter((item) => isCurrentRiskTask(item) && riskLevel(item) === "warning").length,
}));

const recentBatches = computed(() => props.batches.slice(0, 6));
const selectedBatch = computed(() =>
  selectedBatchDetail.value ||
  (selectedBatchId.value === null ? null : props.batches.find((item) => item.id === selectedBatchId.value) ?? null),
);

const filteredTasks = computed(() => {
  const items = props.tasks.filter((task) => {
    if (selectedBatchId.value !== null && task.batch_id !== selectedBatchId.value) {
      return false;
    }
    if (riskFilter.value === "all") return true;
    if (riskFilter.value === "manual") return Boolean(canFinishFailed(task));
    if (riskFilter.value === "capacity") return task.issue?.category === "capacity";
    if (riskFilter.value === "auto_retry") return task.issue?.category === "auto_retry";
    if (riskFilter.value.startsWith("segment:")) {
      return task.summary?.execution_segment_key === riskFilter.value.slice("segment:".length);
    }
    return isCurrentRiskTask(task) && riskLevel(task) === riskFilter.value;
  });

  const sorted = [...items];
  if (sortMode.value === "priority") {
    sorted.sort((a, b) => a.priority - b.priority || b.id - a.id);
  } else if (sortMode.value === "recent") {
    sorted.sort((a, b) => b.id - a.id);
  } else {
    const weight: Record<string, number> = { danger: 3, warning: 2, success: 1, info: 0 };
    sorted.sort((a, b) => {
      const diff = (weight[riskLevel(b)] || 0) - (weight[riskLevel(a)] || 0);
      if (diff !== 0) return diff;
      return b.id - a.id;
    });
  }
  return sorted;
});

const executionSegmentFilterOptions = computed(() => {
  const seen = new Map<string, string>();
  props.tasks.forEach((task) => {
    const key = task.summary?.execution_segment_key;
    const label = task.summary?.execution_segment_label;
    if (key && label && !seen.has(key)) {
      seen.set(key, label);
    }
  });
  return Array.from(seen.entries()).map(([key, label]) => ({
    key,
    label,
    value: `segment:${key}`,
  }));
});

const batchAssignableTasks = computed(() => selectedRows.value.filter((task) => canAssign(task)));
const batchRetryableTasks = computed(() => selectedRows.value.filter((task) => canRetry(task)));
const batchCancelableTasks = computed(() => selectedRows.value.filter((task) => canCancel(task)));
const batchStartTasks = computed(() => selectedRows.value.filter((task) => canStart(task)));
const batchSavingTasks = computed(() => selectedRows.value.filter((task) => canSavingResult(task)));
const batchFinishSuccessTasks = computed(() => selectedRows.value.filter((task) => canFinishSuccess(task)));
const batchFinishFailedTasks = computed(() => selectedRows.value.filter((task) => canFinishFailed(task)));

const batchCoverageText = computed(() => {
  const batch = selectedBatch.value;
  if (!batch) return "-";
  const requested = batch.summary?.requested_total || batch.task_count || 0;
  const created = batch.summary?.created || batch.task_count || 0;
  const skipped = batch.summary?.skipped || 0;
  return `请求 ${requested} / 已展开 ${created} / 跳过 ${skipped}`;
});

const batchSkippedLabels = computed(() => {
  const accountIds = selectedBatch.value?.summary?.skipped_account_ids || [];
  return accountIds.map((id) => accountNameById(id));
});

const batchParamLines = computed(() => {
  const params = selectedBatch.value?.params || {};
  const taskType = selectedBatch.value?.template_type || "";
  if (!selectedBatch.value) return [];

  if (taskType === "collect") {
    const scopeLabelMap: Record<string, string> = {
      assets_positions: "资产与持仓",
      ipo_records: "IPO 记录",
      full: "全量采集",
      coupon: "优惠券",
    };
    return [`采集范围：${scopeLabelMap[String(params.collect_scope || "")] || "默认"}`];
  }
  if (taskType === "ipo_subscribe") {
    return [
      `股票代码：${String(params.stock_code || "-")}`,
      `申购方式：${String(params.target_qty_mode || "") === "fixed" ? "固定数量" : "最大申购"}`,
      `目标数量：${String(params.target_qty || "-")}`,
    ];
  }
  if (taskType === "ipo_cancel") {
    return [`撤单代码：${String(params.stock_code || "-")}`];
  }
  if (taskType === "coupon_collect") {
    return ["业务动作：采集优惠券"];
  }
  return Object.entries(params).map(([key, value]) => `${key}：${String(value)}`);
});

async function loadBatchDetail(batchId: number) {
  batchDetailLoading.value = true;
  try {
    const response = await adminApi.getTaskBatch(batchId);
    selectedBatchDetail.value = response.item;
    selectedBatchTasks.value = response.tasks;
  } catch {
    selectedBatchDetail.value = props.batches.find((item) => item.id === batchId) ?? null;
    selectedBatchTasks.value = props.tasks.filter((item) => item.batch_id === batchId);
  } finally {
    batchDetailLoading.value = false;
  }
}

function runBatchAssign() {
  if (!batchAssignableTasks.value.length) return;
  emit("batchAssign", { tasks: batchAssignableTasks.value, deviceId: batchDeviceId.value });
}

function runBatchRetry() {
  if (!batchRetryableTasks.value.length) return;
  emit("batchRetry", batchRetryableTasks.value);
}

function runBatchCancel() {
  if (!batchCancelableTasks.value.length) return;
  emit("batchCancel", batchCancelableTasks.value);
}

function runBatchCommand(command: "start" | "saving_result" | "finish_success" | "finish_failed") {
  const mapping = {
    start: batchStartTasks.value,
    saving_result: batchSavingTasks.value,
    finish_success: batchFinishSuccessTasks.value,
    finish_failed: batchFinishFailedTasks.value,
  };
  const tasks = mapping[command];
  if (!tasks.length) return;
  emit("batchCommand", command, tasks);
}

function selectBatch(batchId: number) {
  selectedBatchId.value = selectedBatchId.value === batchId ? null : batchId;
}

function clearBatchFilter() {
  selectedBatchId.value = null;
}

watch([riskFilter, sortMode], savePreferences);
watch(selectedBatchId, async (batchId) => {
  if (batchId === null) {
    selectedBatchDetail.value = null;
    selectedBatchTasks.value = [];
    return;
  }
  await loadBatchDetail(batchId);
});

onMounted(loadPreferences);
</script>

<template>
  <section class="panel">
    <div class="section-head">
      <div>
        <h2>任务中心</h2>
        <span class="muted">优先看批次、风险和最近证据，再处理单条任务。</span>
      </div>
      <div class="task-toolbar-shell">
        <el-space wrap class="task-toolbar">
          <el-select v-model="riskFilter" size="small" style="width: 160px">
            <el-option label="全部任务" value="all" />
            <el-option label="高风险" value="danger" />
            <el-option label="需关注" value="warning" />
            <el-option label="状态正常" value="success" />
            <el-option label="自动重试中" value="auto_retry" />
            <el-option label="等待设备" value="capacity" />
            <el-option label="待人工处理" value="manual" />
          </el-select>
          <el-select v-model="sortMode" size="small" style="width: 140px">
            <el-option label="按关注度" value="attention" />
            <el-option label="按最新任务" value="recent" />
            <el-option label="按优先级" value="priority" />
          </el-select>
          <el-button size="small" @click="$emit('refresh')">刷新</el-button>
        </el-space>
      </div>
    </div>

    <div class="section-body">
      <div v-if="recentBatches.length" class="panel task-batch-overview-panel" style="margin-bottom: 12px">
        <div class="section-head">
          <h3>最近批次</h3>
          <div class="readiness-cell" style="align-items: flex-end">
            <span class="muted">先看“这一批”的整体情况，再看下面单条任务。</span>
            <el-button v-if="selectedBatchId !== null" size="small" text @click="clearBatchFilter">清除批次筛选</el-button>
          </div>
        </div>
        <div class="section-body">
          <div class="compact-insight-grid">
            <div
              v-for="batch in recentBatches"
              :key="batch.id"
              class="launcher-shortcut-card"
              :class="{ 'batch-card-active': selectedBatchId === batch.id }"
              style="cursor: pointer"
              @click="selectBatch(batch.id)"
            >
              <div class="stage-title-row">
                <strong>#{{ batch.id }} {{ batch.batch_name }}</strong>
                <el-tag :type="tagType(batch.status)">{{ formatTaskStatus(batch.status) }}</el-tag>
              </div>
              <div class="meta-line">类型：{{ formatTaskType(batch.template_type) }}</div>
              <div class="meta-line">
                总 {{ batch.summary?.total || batch.task_count || 0 }} / 成功 {{ batch.summary?.success || 0 }} / 失败
                {{ batch.summary?.failed || 0 }} / 跳过 {{ batch.summary?.skipped || 0 }}
              </div>
              <div class="meta-line">
                运行中 {{ batch.summary?.running || batch.running_count || 0 }}，范围：{{ batch.target_scope || "-" }}
              </div>
            </div>
          </div>
        </div>
      </div>

      <div v-if="selectedBatch" class="panel task-batch-detail-panel" style="margin-bottom: 12px">
        <div class="section-head">
          <div>
            <h3>批次详情</h3>
            <span class="muted">#{{ selectedBatch.id }} {{ selectedBatch.batch_name }}</span>
          </div>
          <el-space wrap>
            <el-tag :type="tagType(selectedBatch.status)">{{ formatTaskStatus(selectedBatch.status) }}</el-tag>
            <el-button size="small" plain :loading="batchDetailLoading" @click="loadBatchDetail(selectedBatch.id)">刷新批次</el-button>
          </el-space>
        </div>
        <div class="section-body">
          <div class="compact-insight-grid">
            <div class="launcher-shortcut-card">
              <div class="stage-title-row">
                <strong>覆盖情况</strong>
                <el-tag type="info">{{ batchCoverageText }}</el-tag>
              </div>
              <div class="meta-line">批次类型：{{ formatTaskType(selectedBatch.template_type) }}</div>
              <div class="meta-line">创建时间：{{ selectedBatch.created_at || "-" }}</div>
              <div class="meta-line">请求来源：{{ selectedBatch.requested_by || "-" }}</div>
            </div>

            <div class="launcher-shortcut-card">
              <div class="stage-title-row">
                <strong>业务参数</strong>
                <el-tag type="warning">本次动作</el-tag>
              </div>
              <div v-for="line in batchParamLines" :key="line" class="meta-line">{{ line }}</div>
              <div v-if="!batchParamLines.length" class="meta-line">暂无额外参数</div>
            </div>
          </div>

          <el-alert
            v-if="batchSkippedLabels.length"
            type="warning"
            :closable="false"
            show-icon
            style="margin-top: 12px"
            :title="`本批次跳过 ${batchSkippedLabels.length} 个账号：${batchSkippedLabels.join('、')}`"
          />

          <div v-if="selectedBatchTasks.length" class="warning-list" style="margin-top: 12px">
            <div
              v-for="task in selectedBatchTasks.slice(0, 8)"
              :key="task.id"
              class="suggestion-item actionable-item"
            >
              <div class="stage-title-row">
                <strong>#{{ task.id }} {{ accountLabel(task) }}</strong>
                <el-tag :type="tagType(task.status)">{{ formatTaskStatus(task.status) }}</el-tag>
              </div>
              <div class="meta-line">{{ executionSegmentLabel(task) }} / {{ nextActionLabel(task) }}</div>
              <div class="meta-line">{{ diagnosticSummary(task) }}</div>
            </div>
          </div>
        </div>
      </div>

      <div class="task-summary-strip panel task-summary-panel">
        <div class="task-summary-item">
          <span class="muted">总任务</span>
          <strong>{{ summaryCards.total }}</strong>
        </div>
        <div class="task-summary-item">
          <span class="muted">执行中</span>
          <strong>{{ summaryCards.running }}</strong>
        </div>
        <div class="task-summary-item">
          <span class="muted">排队中</span>
          <strong>{{ summaryCards.queued }}</strong>
        </div>
        <div class="task-summary-item">
          <span class="muted">已完成</span>
          <strong>{{ summaryCards.success }}</strong>
        </div>
        <div class="task-summary-item">
          <span class="muted">失败/取消</span>
          <strong>{{ summaryCards.failed }}</strong>
        </div>
        <div class="task-summary-item task-summary-risk">
          <span class="muted">风险提示</span>
          <el-tag :type="summaryCards.danger ? 'danger' : summaryCards.warning ? 'warning' : 'success'">
            高风险 {{ summaryCards.danger }} / 需关注 {{ summaryCards.warning }}
          </el-tag>
        </div>
      </div>

      <el-space v-if="executionSegmentFilterOptions.length" wrap class="task-toolbar" style="margin: 12px 0">
        <span class="meta-line">执行环节：</span>
        <el-button
          v-for="segment in executionSegmentFilterOptions"
          :key="segment.value"
          size="small"
          :type="riskFilter === segment.value ? 'primary' : undefined"
          :plain="riskFilter !== segment.value"
          @click="riskFilter = segment.value"
        >
          {{ segment.label }}
        </el-button>
      </el-space>

      <div class="panel task-batch-panel" style="margin-bottom: 12px">
        <div class="section-head">
          <h3>批量操作</h3>
          <span class="muted">已选 {{ selectedRows.length }} 条</span>
        </div>
        <div class="section-body">
          <el-space wrap class="task-toolbar">
            <el-select v-model="batchDeviceId" clearable size="small" style="width: 180px" placeholder="批量指派设备">
              <el-option v-for="device in devices" :key="device.id" :label="device.name" :value="device.id" />
            </el-select>
            <el-button size="small" :disabled="!batchAssignableTasks.length" @click="runBatchAssign">批量指派</el-button>
            <el-button size="small" type="warning" :disabled="!batchRetryableTasks.length" @click="runBatchRetry">批量重试</el-button>
            <el-button size="small" type="danger" :disabled="!batchCancelableTasks.length" @click="runBatchCancel">批量取消</el-button>
            <el-button size="small" type="primary" :disabled="!batchStartTasks.length" @click="runBatchCommand('start')">批量开始</el-button>
            <el-button size="small" :disabled="!batchSavingTasks.length" @click="runBatchCommand('saving_result')">批量回写</el-button>
            <el-button size="small" type="success" :disabled="!batchFinishSuccessTasks.length" @click="runBatchCommand('finish_success')">批量成功</el-button>
            <el-button size="small" type="danger" :disabled="!batchFinishFailedTasks.length" @click="runBatchCommand('finish_failed')">批量失败</el-button>
          </el-space>
        </div>
      </div>

      <el-table
        :data="filteredTasks"
        stripe
        class="task-center-table"
        :row-class-name="rowClassName"
        @selection-change="onSelectionChange"
      >
        <el-table-column type="selection" width="48" />
        <el-table-column prop="id" label="ID" width="72" />

        <el-table-column label="任务" min-width="180">
          <template #default="{ row }">
            <div class="readiness-cell">
              <span>{{ formatTaskType(row.task_type) }}</span>
              <span class="meta-line">{{ row.task_type }}</span>
            </div>
          </template>
        </el-table-column>

        <el-table-column label="账号" min-width="180">
          <template #default="{ row }">
            <div class="readiness-cell">
              <span>{{ accountLabel(row) }}</span>
              <span class="meta-line">{{ deviceName(row) }}</span>
            </div>
          </template>
        </el-table-column>

        <el-table-column label="状态" width="120">
          <template #default="{ row }">
            <el-tag :type="tagType(row.status)">{{ formatTaskStatus(row.status) }}</el-tag>
          </template>
        </el-table-column>

        <el-table-column label="下一步" min-width="190">
          <template #default="{ row }">
            <div class="readiness-cell">
              <span>{{ nextActionLabel(row) }}</span>
              <span class="meta-line">{{ nextActionDetail(row) }}</span>
            </div>
          </template>
        </el-table-column>

        <el-table-column label="执行环节" min-width="160">
          <template #default="{ row }">
            <div class="readiness-cell">
              <span>{{ executionSegmentLabel(row) }}</span>
              <span class="meta-line">{{ row.summary?.latest_step_label || row.summary?.latest_step_name || "-" }}</span>
            </div>
          </template>
        </el-table-column>

        <el-table-column label="风险" width="110">
          <template #default="{ row }">
            <el-tag :type="tagType(riskLevel(row))">{{ riskLabel(row) }}</el-tag>
          </template>
        </el-table-column>

        <el-table-column label="进度" width="130" class-name="task-progress-column">
          <template #default="{ row }">
            <div class="readiness-cell">
              <el-progress :percentage="row.summary?.progress_percent || 0" :stroke-width="8" :show-text="false" />
              <span class="meta-line">{{ row.summary?.progress_percent || 0 }}%</span>
            </div>
          </template>
        </el-table-column>

        <el-table-column label="异常摘要" min-width="240" class-name="task-issue-column">
          <template #default="{ row }">
            <div class="readiness-cell">
              <span>{{ issueLabel(row) }}</span>
              <span class="meta-line table-clamp-line">{{ diagnosticSummary(row) }}</span>
            </div>
          </template>
        </el-table-column>

        <el-table-column label="证据" min-width="260" class-name="task-evidence-column">
          <template #default="{ row }">
            <div class="readiness-cell">
              <el-tag :type="evidenceTagType(row)">{{ evidenceSummary(row) }}</el-tag>
              <span class="meta-line table-clamp-line">{{ firstEvidenceLine(row) }}</span>
            </div>
          </template>
        </el-table-column>

        <el-table-column prop="priority" label="优先级" width="90" />

        <el-table-column label="操作" width="360" fixed="right" class-name="task-actions-column">
          <template #default="{ row }">
            <div class="readiness-cell task-actions-cell">
              <span class="meta-line">{{ row.created_at || "-" }}</span>
              <el-space wrap class="task-row-actions">
                <el-button size="small" :disabled="!canAssign(row)" @click="$emit('assign', row)">指派</el-button>
                <el-button size="small" @click="$emit('detail', row)">详情</el-button>
                <el-button size="small" type="warning" :disabled="!canRetry(row)" @click="$emit('retry', row)">重试</el-button>
                <el-button size="small" type="danger" :disabled="!canCancel(row)" @click="$emit('cancel', row)">取消</el-button>
                <el-button v-if="canStart(row)" size="small" type="primary" @click="$emit('command', 'start', row)">开始</el-button>
                <el-button v-if="canSavingResult(row)" size="small" @click="$emit('command', 'saving_result', row)">回写</el-button>
                <el-button v-if="canFinishSuccess(row)" size="small" type="success" @click="$emit('command', 'finish_success', row)">成功</el-button>
                <el-button v-if="canFinishFailed(row)" size="small" type="danger" @click="$emit('command', 'finish_failed', row)">失败</el-button>
              </el-space>
            </div>
          </template>
        </el-table-column>
      </el-table>

      <el-empty v-if="!filteredTasks.length" description="当前筛选条件下暂无任务" />

      <div v-if="selectedRows.length" class="panel task-evidence-panel" style="margin-top: 12px">
        <div class="section-head">
          <h3>已选任务证据预览</h3>
          <span class="muted">最多展示前 3 条</span>
        </div>
        <div class="section-body">
          <div v-for="task in selectedRows.slice(0, 3)" :key="task.id" class="suggestion-item">
            <strong>#{{ task.id }} {{ accountLabel(task) }}</strong>
            {{ filteredEvidenceLines(task).join(" / ") || "暂无最近日志摘要" }}
          </div>
        </div>
      </div>
    </div>
  </section>
</template>

<style scoped>
:deep(.latest-task-row) {
  --el-table-tr-bg-color: #fff6dd;
}

:deep(.latest-task-row td) {
  box-shadow: inset 0 1px 0 #f2d680, inset 0 -1px 0 #f2d680;
}

.batch-card-active {
  outline: 2px solid rgba(67, 97, 238, 0.28);
  box-shadow: 0 10px 26px rgba(67, 97, 238, 0.12);
}
</style>
