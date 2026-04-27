<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import type { Device, TaskItem } from "../types";

const TASK_CENTER_STORAGE_KEY = "auto_huili_task_center_preferences";
const EMPTY_LOG_HINT = "最近的 run.log 中没有匹配到该任务的专属日志。";

const TASK_TYPE_LABELS: Record<string, string> = {
  collect: "采集任务",
  ipo_subscribe: "IPO 申购",
  ipo_cancel: "IPO 撤单",
};

const TASK_STATUS_LABELS: Record<string, string> = {
  queued: "排队中",
  assigned: "已指派",
  running: "执行中",
  saving_result: "回写结果",
  success: "已成功",
  done: "已完成",
  failed: "已失败",
  error: "异常",
  cancelled: "已取消",
  active: "活动中",
  warning: "警告",
};

const props = defineProps<{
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
const selectedRows = ref<TaskItem[]>([]);
const batchDeviceId = ref<number | null>(null);

const EXECUTION_SEGMENT_FILTERS = [
  { key: "bootstrap", label: "启动 App" },
  { key: "login", label: "登录" },
  { key: "ui", label: "页面识别" },
  { key: "report", label: "结果回写" },
  { key: "queue", label: "排队调度" },
  { key: "finish", label: "完成收口" },
];

function loadPreferences() {
  try {
    const raw = window.localStorage.getItem(TASK_CENTER_STORAGE_KEY);
    if (!raw) return;
    const parsed = JSON.parse(raw) as { riskFilter?: string; sortMode?: string };
    if (parsed.riskFilter) riskFilter.value = parsed.riskFilter;
    if (parsed.sortMode) sortMode.value = parsed.sortMode;
  } catch {
    // 忽略损坏的本地配置。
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

function tagType(status: string) {
  if (["success", "done"].includes(status)) return "success";
  if (["failed", "error", "cancelled"].includes(status)) return "danger";
  if (["running", "saving_result", "assigned", "active", "warning"].includes(status)) return "warning";
  return "info";
}

function formatTaskType(taskType: string) {
  return TASK_TYPE_LABELS[taskType] || taskType || "未知任务";
}

function formatTaskStatus(status: string) {
  return TASK_STATUS_LABELS[status] || status || "未知状态";
}

function canRetry(task: TaskItem) {
  if (task.allowed_actions) return task.allowed_actions.retry;
  if (!["failed", "cancelled"].includes(task.status)) return false;
  if (task.issue && task.issue.category !== "none" && task.issue.retryable === false) return false;
  return true;
}

function canAssign(task: TaskItem) {
  return task.allowed_actions ? task.allowed_actions.assign : ["queued", "assigned"].includes(task.status);
}

function canCancel(task: TaskItem) {
  return task.allowed_actions ? task.allowed_actions.cancel : ["queued", "assigned", "running"].includes(task.status);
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

function riskLabel(task: TaskItem) {
  const severity = task.diagnostics?.overall_severity || "info";
  if (severity === "danger") return "疑似卡住";
  if (severity === "warning") return "存在延迟";
  if (severity === "success") return "状态正常";
  return "待判断";
}

function riskTagType(task: TaskItem) {
  const severity = task.diagnostics?.overall_severity || "info";
  if (severity === "danger") return "danger";
  if (severity === "warning") return "warning";
  if (severity === "success") return "success";
  return "info";
}

function waitSeconds(task: TaskItem) {
  return task.diagnostics?.current_wait_seconds ?? -1;
}

function formatSeconds(value: number | null | undefined) {
  if (value === null || value === undefined || value < 0) return "-";
  if (value < 60) return `${value}s`;
  const minutes = Math.floor(value / 60);
  const seconds = value % 60;
  return seconds ? `${minutes}m ${seconds}s` : `${minutes}m`;
}

function diagnosticSummary(task: TaskItem) {
  const issueMessage = task.issue?.message?.trim();
  if (issueMessage) return issueMessage;
  const firstAlert = task.diagnostics?.alerts?.[0]?.message?.trim();
  if (firstAlert) return firstAlert;
  return "暂无明显异常";
}

function evidenceSummary(task: TaskItem) {
  const screenshotCount = task.evidence?.screenshots?.length || 0;
  const logLineCount =
    task.evidence?.log_excerpt?.filter((line) => line && line !== EMPTY_LOG_HINT).length || 0;
  const hasError = Boolean(task.error_message?.trim() || task.issue?.message?.trim());
  if (!screenshotCount && !logLineCount && !hasError) {
    return "无";
  }

  const parts = [];
  if (screenshotCount) parts.push(`截图 ${screenshotCount}`);
  if (logLineCount) parts.push(`日志 ${logLineCount}`);
  if (hasError) parts.push("错误");
  return parts.join(" / ");
}

function evidenceTagType(task: TaskItem) {
  if (task.evidence?.screenshots?.length || task.error_message?.trim()) return "danger";
  if ((task.evidence?.log_excerpt?.length || 0) > 0) return "warning";
  return "info";
}

function attentionCategory(task: TaskItem) {
  const category = task.issue?.category || "";
  if (category === "auto_retry") return "auto_retry";
  if (category === "capacity") return "capacity";
  if (category === "recovery") return "recovery";
  if (category.startsWith("login")) return "login";
  if (category === "environment") return "environment";
  if (category === "device") return "device";
  if (canRetry(task)) return "retryable";
  if (canFinishFailed(task) && ["queued", "assigned", "running", "saving_result"].includes(task.status)) return "manual";
  return "normal";
}

function attentionLabel(task: TaskItem) {
  const category = attentionCategory(task);
  if (category === "auto_retry") return "自动重试中";
  if (category === "capacity") return "等待设备";
  if (category === "recovery") return "已恢复排队";
  if (category === "login") return "登录需人工处理";
  if (category === "environment") return "环境需处理";
  if (category === "device") return "设备需处理";
  if (category === "retryable") return "可手工重试";
  if (category === "manual") return "待人工收口";
  return "常规流转";
}

function attentionTagType(task: TaskItem) {
  const category = attentionCategory(task);
  if (["login", "environment", "device", "manual"].includes(category)) return "danger";
  if (["auto_retry", "capacity", "retryable"].includes(category)) return "warning";
  if (category === "recovery") return "success";
  return "info";
}

function attentionDetail(task: TaskItem) {
  const category = attentionCategory(task);
  if (category === "auto_retry") return task.issue?.suggestion || "系统正在自动重试，当前可先观察，不必立刻人工介入。";
  if (category === "capacity") return task.issue?.suggestion || "当前没有空闲设备，任务会继续排队等待。";
  if (category === "recovery") return task.issue?.suggestion || "设备恢复后任务已重新排队，等待 Worker 自动领取。";
  if (category === "login") return task.issue?.suggestion || "更像账号密码、验证码或登录态问题，建议人工先确认。";
  if (category === "environment") return task.issue?.suggestion || "更像本机环境未就绪，建议优先处理 ADB、MuMu 或依赖。";
  if (category === "device") return task.issue?.suggestion || "建议先恢复设备运行态，再决定是否重试。";
  if (category === "retryable") return task.issue?.suggestion || "当前任务可直接重新入队，适合快速恢复。";
  if (category === "manual") return task.issue?.suggestion || "任务已明显阻塞，适合人工接手并记录原因。";
  return "当前任务没有明显阻塞，可按正常流程继续观察。";
}

function attentionWeight(task: TaskItem) {
  const category = attentionCategory(task);
  if (["login", "environment", "device", "manual"].includes(category)) return 6;
  if (category === "auto_retry") return 5;
  if (category === "capacity") return 4;
  if (category === "recovery") return 3;
  if (category === "retryable") return 2;
  return 1;
}

function filteredEvidenceLines(task: TaskItem) {
  return (task.evidence?.log_excerpt || []).filter((item) => item && item !== EMPTY_LOG_HINT);
}

function firstEvidenceLine(task: TaskItem) {
  const screenshot = task.evidence?.screenshots?.[0];
  if (screenshot) return screenshot.name;
  const line = filteredEvidenceLines(task)[0];
  if (line) return line;
  return "暂无最近证据";
}

function accountLabel(task: TaskItem) {
  if (task.real_name) return `${task.username || "-"} / ${task.real_name}`;
  return task.username || "-";
}

function deviceName(task: TaskItem) {
  if (!task.device_id) return "未分配设备";
  const device = props.devices.find((item) => item.id === task.device_id);
  return device ? `${device.name} (#${device.id})` : `设备 #${task.device_id}`;
}

function nextActionLabel(task: TaskItem) {
  if (task.issue?.category === "capacity") return "等待空闲设备";
  if (task.allowed_actions?.start) return "等待开始执行";
  if (task.allowed_actions?.saving_result) return "等待回写结果";
  if (task.allowed_actions?.finish_success) return "等待确认成功";
  if (task.allowed_actions?.finish_failed && ["queued", "assigned", "running", "saving_result"].includes(task.status)) {
    return "可人工接管";
  }
  if (task.allowed_actions?.assign) return task.device_id ? "等待 Worker 领取" : "先分配设备";
  if (task.allowed_actions?.retry) return "可直接重试";
  if (task.status === "success" || task.status === "done") return "已完成";
  if (task.status === "cancelled") return "已取消";
  return "等待处理";
}

function nextActionDetail(task: TaskItem) {
  if (task.issue?.category === "capacity") {
    return task.issue?.suggestion || "当前没有空闲设备，任务会继续排队，待设备释放后由 Worker 自动领取。";
  }
  if (task.allowed_actions?.start) {
    return `${deviceName(task)} 已就位，当前可推进到执行中。`;
  }
  if (task.allowed_actions?.saving_result) {
    return `任务已在设备执行，当前阶段：${task.summary?.current_stage_label || "执行中"}。`;
  }
  if (task.allowed_actions?.finish_success) {
    return "核心动作已完成，建议确认结果后收尾。";
  }
  if (task.allowed_actions?.finish_failed && ["queued", "assigned", "running", "saving_result"].includes(task.status)) {
    return task.issue?.suggestion || "出现阻塞时可人工标记失败并记录原因。";
  }
  if (task.allowed_actions?.assign) {
    return task.device_id ? `已绑定 ${deviceName(task)}，等待 Worker 消费。` : "当前还没有设备，先完成设备指派。";
  }
  if (task.allowed_actions?.retry) {
    return task.issue?.suggestion || "当前状态支持重试，可重新入队执行。";
  }
  if (task.status === "success" || task.status === "done") {
    return "本次任务已闭环完成。";
  }
  if (task.status === "cancelled") {
    return "任务已取消，如需继续可重试重新入队。";
  }
  return task.summary?.latest_step_label || "等待更多状态更新。";
}

const summaryCards = computed(() => {
  const items = props.tasks;
  return {
    total: items.length,
    running: items.filter((item) => ["assigned", "running", "saving_result"].includes(item.status)).length,
    queued: items.filter((item) => item.status === "queued").length,
    danger: items.filter((item) => item.diagnostics?.overall_severity === "danger").length,
    warning: items.filter((item) => item.diagnostics?.overall_severity === "warning").length,
    waitingWorker: items.filter((item) => item.allowed_actions?.assign && Boolean(item.device_id)).length,
    needDevice: items.filter((item) => item.allowed_actions?.assign && !item.device_id).length,
    actionableNow: items.filter((item) => canStart(item) || canSavingResult(item) || canFinishSuccess(item)).length,
    manualAttention: items.filter(
      (item) =>
        (item.allowed_actions?.finish_failed && ["queued", "assigned", "running", "saving_result"].includes(item.status)) ||
        item.diagnostics?.overall_severity === "danger",
    ).length,
    autoRetry: items.filter((item) => attentionCategory(item) === "auto_retry").length,
    waitingDevice: items.filter((item) => attentionCategory(item) === "capacity").length,
    recovered: items.filter((item) => attentionCategory(item) === "recovery").length,
    retryable: items.filter((item) => canRetry(item)).length,
  };
});

const attentionFilterChips = computed(() => [
  { key: "all", label: "全部", count: summaryCards.value.total, type: "info" },
  { key: "manual", label: "人工处理", count: summaryCards.value.manualAttention, type: "danger" },
  { key: "auto_retry", label: "自动重试中", count: summaryCards.value.autoRetry, type: "warning" },
  { key: "capacity", label: "等待设备", count: summaryCards.value.waitingDevice, type: "warning" },
  { key: "recovery", label: "已恢复排队", count: summaryCards.value.recovered, type: "success" },
]);

const executionSegmentFilterOptions = computed(() =>
  EXECUTION_SEGMENT_FILTERS.map((segment) => ({
    ...segment,
    value: `segment:${segment.key}`,
    count: props.tasks.filter(
      (task) =>
        task.summary?.execution_segment_key === segment.key || task.issue?.execution_segment_key === segment.key,
    ).length,
  })).filter((segment) => segment.count > 0),
);

function executionSegmentChipType(segmentKey: string) {
  if (segmentKey === "login") return "danger";
  if (segmentKey === "bootstrap") return "warning";
  if (segmentKey === "ui") return "warning";
  if (segmentKey === "report") return "success";
  if (segmentKey === "queue") return "info";
  if (segmentKey === "finish") return "success";
  return "info";
}

const quickActionBuckets = computed(() => {
  const waitingWorkerTasks = props.tasks.filter((item) => item.allowed_actions?.assign && Boolean(item.device_id));
  const needDeviceTasks = props.tasks.filter((item) => item.allowed_actions?.assign && !item.device_id);
  const startReadyTasks = props.tasks.filter((item) => canStart(item));
  const savingResultTasks = props.tasks.filter((item) => canSavingResult(item));
  const finishSuccessTasks = props.tasks.filter((item) => canFinishSuccess(item));
  const manualAttentionTasks = props.tasks.filter(
    (item) =>
      canFinishFailed(item) &&
      (["queued", "assigned", "running", "saving_result"].includes(item.status) ||
        item.diagnostics?.overall_severity === "danger"),
  );
  const retryableTasks = props.tasks.filter((item) => canRetry(item));

  return {
    waitingWorkerTasks,
    needDeviceTasks,
    startReadyTasks,
    savingResultTasks,
    finishSuccessTasks,
    manualAttentionTasks,
    retryableTasks,
  };
});

const filteredTasks = computed(() => {
  const items = [...props.tasks].filter((task) => {
    if (riskFilter.value === "all") return true;
    if (riskFilter.value === "auto_retry") return attentionCategory(task) === "auto_retry";
    if (riskFilter.value === "capacity") return attentionCategory(task) === "capacity";
    if (riskFilter.value === "recovery") return attentionCategory(task) === "recovery";
    if (riskFilter.value === "manual") return ["login", "environment", "device", "manual"].includes(attentionCategory(task));
    if (riskFilter.value.startsWith("segment:")) {
      const segmentKey = riskFilter.value.slice("segment:".length);
      return task.summary?.execution_segment_key === segmentKey || task.issue?.execution_segment_key === segmentKey;
    }
    return (task.diagnostics?.overall_severity || "info") === riskFilter.value;
  });

  if (sortMode.value === "attention") {
    items.sort((a, b) => {
      const diff = attentionWeight(b) - attentionWeight(a);
      if (diff !== 0) return diff;
      return waitSeconds(b) - waitSeconds(a);
    });
    return items;
  }

  if (sortMode.value === "risk") {
    const weight = { danger: 3, warning: 2, success: 1, info: 0 };
    items.sort((a, b) => {
      const aWeight = weight[(a.diagnostics?.overall_severity || "info") as keyof typeof weight] || 0;
      const bWeight = weight[(b.diagnostics?.overall_severity || "info") as keyof typeof weight] || 0;
      if (bWeight !== aWeight) return bWeight - aWeight;
      return waitSeconds(b) - waitSeconds(a);
    });
    return items;
  }

  if (sortMode.value === "wait") {
    items.sort((a, b) => waitSeconds(b) - waitSeconds(a));
    return items;
  }

  return items;
});

const batchRetryEnabled = computed(() => selectedRows.value.some((task) => canRetry(task)));
const batchCancelEnabled = computed(() => selectedRows.value.some((task) => canCancel(task)));
const batchAssignEnabled = computed(
  () => batchDeviceId.value !== null && selectedRows.value.some((task) => canAssign(task)),
);
const batchStartEnabled = computed(() => selectedRows.value.some((task) => canStart(task)));
const batchSavingResultEnabled = computed(() => selectedRows.value.some((task) => canSavingResult(task)));
const batchFinishSuccessEnabled = computed(() => selectedRows.value.some((task) => canFinishSuccess(task)));
const batchFinishFailedEnabled = computed(() => selectedRows.value.some((task) => canFinishFailed(task)));

function onSelectionChange(rows: TaskItem[]) {
  selectedRows.value = rows;
}

function runBatchRetry() {
  emit("batchRetry", selectedRows.value.filter((task) => canRetry(task)));
}

function runBatchCancel() {
  emit("batchCancel", selectedRows.value.filter((task) => canCancel(task)));
}

function runBatchAssign() {
  emit("batchAssign", {
    tasks: selectedRows.value.filter((task) => canAssign(task)),
    deviceId: batchDeviceId.value,
  });
}

function runBatchCommand(command: "start" | "saving_result" | "finish_success" | "finish_failed") {
  const filters = {
    start: canStart,
    saving_result: canSavingResult,
    finish_success: canFinishSuccess,
    finish_failed: canFinishFailed,
  };
  emit("batchCommand", command, selectedRows.value.filter((task) => filters[command](task)));
}

function rowClassName({ row }: { row: TaskItem }) {
  return row.id === props.highlightedTaskId ? "latest-task-row" : "";
}

onMounted(() => {
  loadPreferences();
});

watch([riskFilter, sortMode], () => {
  savePreferences();
});
</script>

<template>
  <section class="panel">
    <div class="section-head">
      <div>
        <h2>任务中心</h2>
        <span class="muted">优先看风险、等待时长和证据，少翻日志</span>
      </div>
      <div class="task-toolbar-shell">
        <el-space wrap class="task-toolbar">
          <el-select v-model="riskFilter" size="small" style="width: 128px">
            <el-option label="全部任务" value="all" />
            <el-option label="疑似卡住" value="danger" />
            <el-option label="存在延迟" value="warning" />
            <el-option label="状态正常" value="success" />
            <el-option label="自动重试中" value="auto_retry" />
            <el-option label="等待设备" value="capacity" />
            <el-option label="已恢复排队" value="recovery" />
            <el-option label="需人工处理" value="manual" />
            <el-option
              v-for="segment in executionSegmentFilterOptions"
              :key="segment.value"
              :label="`执行环节：${segment.label}`"
              :value="segment.value"
            />
          </el-select>
          <el-select v-model="sortMode" size="small" style="width: 132px">
            <el-option label="默认排序" value="priority" />
            <el-option label="按处理优先级" value="attention" />
            <el-option label="按风险排序" value="risk" />
            <el-option label="按等待时长" value="wait" />
          </el-select>
          <el-button text @click="$emit('refresh')">刷新</el-button>
        </el-space>

        <el-space wrap class="task-toolbar">
          <el-select v-model="batchDeviceId" clearable size="small" placeholder="批量指派设备" style="width: 168px">
            <el-option
              v-for="device in devices"
              :key="device.id"
              :label="`${device.name} (#${device.id})`"
              :value="device.id"
            />
          </el-select>
          <el-button size="small" :disabled="!batchAssignEnabled" @click="runBatchAssign">批量指派</el-button>
          <el-button size="small" :disabled="!batchRetryEnabled" @click="runBatchRetry">批量重试</el-button>
          <el-button size="small" type="danger" :disabled="!batchCancelEnabled" @click="runBatchCancel">批量取消</el-button>
          <el-button size="small" type="primary" :disabled="!batchStartEnabled" @click="runBatchCommand('start')">
            批量开始执行
          </el-button>
          <el-button size="small" :disabled="!batchSavingResultEnabled" @click="runBatchCommand('saving_result')">
            批量回写结果
          </el-button>
          <el-button
            size="small"
            type="success"
            :disabled="!batchFinishSuccessEnabled"
            @click="runBatchCommand('finish_success')"
          >
            批量标记成功
          </el-button>
          <el-button
            size="small"
            type="danger"
            :disabled="!batchFinishFailedEnabled"
            @click="runBatchCommand('finish_failed')"
          >
            批量标记失败
          </el-button>
        </el-space>
      </div>
    </div>

    <div class="section-body">
      <div class="task-summary-strip panel">
        <div class="task-summary-item">
          <span class="muted">任务总数</span>
          <strong>{{ summaryCards.total }}</strong>
        </div>
        <div class="task-summary-item">
          <span class="muted">运行中</span>
          <strong>{{ summaryCards.running }}</strong>
        </div>
        <div class="task-summary-item">
          <span class="muted">排队中</span>
          <strong>{{ summaryCards.queued }}</strong>
        </div>
        <div class="task-summary-item task-summary-risk">
          <span class="muted">风险提示</span>
          <el-tag :type="summaryCards.danger ? 'danger' : summaryCards.warning ? 'warning' : 'success'">
            严重 {{ summaryCards.danger }} / 警告 {{ summaryCards.warning }}
          </el-tag>
        </div>
        <div class="task-summary-item">
          <span class="muted">等待 Worker</span>
          <strong>{{ summaryCards.waitingWorker }}</strong>
        </div>
        <div class="task-summary-item">
          <span class="muted">待分配设备</span>
          <strong>{{ summaryCards.needDevice }}</strong>
        </div>
        <div class="task-summary-item">
          <span class="muted">可立即推进</span>
          <strong>{{ summaryCards.actionableNow }}</strong>
        </div>
        <div class="task-summary-item task-summary-risk">
          <span class="muted">待人工处理</span>
          <el-tag :type="summaryCards.manualAttention ? 'danger' : 'success'">
            {{ summaryCards.manualAttention }}
          </el-tag>
        </div>
        <div class="task-summary-item">
          <span class="muted">自动重试中</span>
          <strong>{{ summaryCards.autoRetry }}</strong>
        </div>
        <div class="task-summary-item">
          <span class="muted">等待设备</span>
          <strong>{{ summaryCards.waitingDevice }}</strong>
        </div>
        <div class="task-summary-item">
          <span class="muted">已恢复排队</span>
          <strong>{{ summaryCards.recovered }}</strong>
        </div>
        <div class="task-summary-item">
          <span class="muted">可重试</span>
          <strong>{{ summaryCards.retryable }}</strong>
        </div>
      </div>

      <el-space wrap class="task-toolbar" style="margin-bottom: 12px">
        <el-button
          v-for="chip in attentionFilterChips"
          :key="chip.key"
          size="small"
          :type="riskFilter === chip.key ? chip.type : undefined"
          :plain="riskFilter !== chip.key"
          @click="riskFilter = chip.key"
        >
          {{ chip.label }} {{ chip.count }}
        </el-button>
      </el-space>

      <el-space
        v-if="executionSegmentFilterOptions.length"
        wrap
        class="task-toolbar"
        style="margin-bottom: 12px"
      >
        <span class="meta-line">执行环节：</span>
        <el-button
          v-for="segment in executionSegmentFilterOptions"
          :key="segment.value"
          size="small"
          :type="riskFilter === segment.value ? executionSegmentChipType(segment.key) : undefined"
          :plain="riskFilter !== segment.value"
          @click="riskFilter = segment.value"
        >
          {{ segment.label }} {{ segment.count }}
        </el-button>
      </el-space>
      <div v-else class="meta-line" style="margin-bottom: 12px">
        当前还没有可按执行环节筛选的异常任务。后续一旦出现启动 App、登录、页面识别或结果回写问题，这里会自动出现对应快捷筛选。
      </div>

      <div class="launcher-shortcut-grid">
        <div class="launcher-shortcut-card">
          <div class="stage-title-row">
            <strong>等待 Worker</strong>
            <el-tag :type="quickActionBuckets.waitingWorkerTasks.length ? 'warning' : 'success'">
              {{ quickActionBuckets.waitingWorkerTasks.length }}
            </el-tag>
          </div>
          <div class="meta-line">任务和设备已就绪，优先确认 Worker 是否持续消费。</div>
          <el-button size="small" type="primary" @click="$emit('jumpPanel', 'launcher')">去启动台处理</el-button>
        </div>

        <div class="launcher-shortcut-card">
          <div class="stage-title-row">
            <strong>待分配设备</strong>
            <el-tag :type="quickActionBuckets.needDeviceTasks.length ? 'danger' : 'success'">
              {{ quickActionBuckets.needDeviceTasks.length }}
            </el-tag>
          </div>
          <div class="meta-line">这类任务还没绑定设备，先去设备或任务指派处理。</div>
          <el-space wrap>
            <el-button size="small" type="primary" @click="$emit('jumpPanel', 'devices')">去设备管理</el-button>
            <el-button size="small" @click="$emit('jumpPanel', 'tasks')">留在任务中心</el-button>
          </el-space>
        </div>

        <div class="launcher-shortcut-card">
          <div class="stage-title-row">
            <strong>可立即开始</strong>
            <el-tag :type="quickActionBuckets.startReadyTasks.length ? 'warning' : 'success'">
              {{ quickActionBuckets.startReadyTasks.length }}
            </el-tag>
          </div>
          <div class="meta-line">设备已就位，可直接把任务推进到执行中。</div>
          <el-button
            size="small"
            type="primary"
            :disabled="!quickActionBuckets.startReadyTasks.length"
            @click="$emit('batchCommand', 'start', quickActionBuckets.startReadyTasks)"
          >
            批量开始执行
          </el-button>
        </div>

        <div class="launcher-shortcut-card">
          <div class="stage-title-row">
            <strong>待回写结果</strong>
            <el-tag :type="quickActionBuckets.savingResultTasks.length ? 'warning' : 'success'">
              {{ quickActionBuckets.savingResultTasks.length }}
            </el-tag>
          </div>
          <div class="meta-line">执行动作已跑到下一阶段，可统一推进到结果回写。</div>
          <el-button
            size="small"
            :disabled="!quickActionBuckets.savingResultTasks.length"
            @click="$emit('batchCommand', 'saving_result', quickActionBuckets.savingResultTasks)"
          >
            批量回写结果
          </el-button>
        </div>

        <div class="launcher-shortcut-card">
          <div class="stage-title-row">
            <strong>待确认成功</strong>
            <el-tag :type="quickActionBuckets.finishSuccessTasks.length ? 'warning' : 'success'">
              {{ quickActionBuckets.finishSuccessTasks.length }}
            </el-tag>
          </div>
          <div class="meta-line">核心流程已结束，可统一完成收尾确认。</div>
          <el-button
            size="small"
            type="success"
            :disabled="!quickActionBuckets.finishSuccessTasks.length"
            @click="$emit('batchCommand', 'finish_success', quickActionBuckets.finishSuccessTasks)"
          >
            批量标记成功
          </el-button>
        </div>

        <div class="launcher-shortcut-card">
          <div class="stage-title-row">
            <strong>待人工处理</strong>
            <el-tag :type="quickActionBuckets.manualAttentionTasks.length ? 'danger' : 'success'">
              {{ quickActionBuckets.manualAttentionTasks.length }}
            </el-tag>
          </div>
          <div class="meta-line">对明显卡住或需要人工兜底的任务，可统一记录失败原因后收口。</div>
          <el-button
            size="small"
            type="danger"
            :disabled="!quickActionBuckets.manualAttentionTasks.length"
            @click="$emit('batchCommand', 'finish_failed', quickActionBuckets.manualAttentionTasks)"
          >
            批量标记失败
          </el-button>
        </div>

        <div class="launcher-shortcut-card">
          <div class="stage-title-row">
            <strong>可直接重试</strong>
            <el-tag :type="quickActionBuckets.retryableTasks.length ? 'danger' : 'success'">
              {{ quickActionBuckets.retryableTasks.length }}
            </el-tag>
          </div>
          <div class="meta-line">失败或取消的任务可重新入队，适合快速恢复。</div>
          <el-button
            size="small"
            type="warning"
            :disabled="!quickActionBuckets.retryableTasks.length"
            @click="$emit('batchRetry', quickActionBuckets.retryableTasks)"
          >
            批量重试
          </el-button>
        </div>
      </div>

      <el-table :data="filteredTasks" stripe :row-class-name="rowClassName" @selection-change="onSelectionChange">
        <el-table-column type="selection" width="48" />
        <el-table-column prop="id" label="ID" width="72" />

        <el-table-column label="任务" min-width="170">
          <template #default="{ row }">
            <div class="readiness-cell">
              <span>{{ formatTaskType(row.task_type) }}</span>
              <span class="meta-line">{{ row.task_type }}</span>
            </div>
          </template>
        </el-table-column>

        <el-table-column label="账号" min-width="170">
          <template #default="{ row }">
            <div class="readiness-cell">
              <span>{{ accountLabel(row) }}</span>
              <span class="meta-line">设备 {{ row.device_id ? `#${row.device_id}` : "-" }}</span>
            </div>
          </template>
        </el-table-column>

        <el-table-column label="状态" width="120">
          <template #default="{ row }">
            <el-tag :type="tagType(row.status)">{{ formatTaskStatus(row.status) }}</el-tag>
          </template>
        </el-table-column>

        <el-table-column label="下一动作" min-width="220">
          <template #default="{ row }">
            <div class="readiness-cell">
              <el-tag :type="tagType(row.status)">{{ nextActionLabel(row) }}</el-tag>
              <span class="meta-line">{{ nextActionDetail(row) }}</span>
            </div>
          </template>
        </el-table-column>

        <el-table-column label="当前阶段" min-width="180">
          <template #default="{ row }">
            <div class="readiness-cell">
              <span>{{ row.summary?.execution_segment_label || row.summary?.current_stage_label || "-" }}</span>
              <span class="meta-line">
                {{ row.summary?.current_stage_label || "-" }} / {{ row.summary?.latest_step_label || row.summary?.latest_step_name || "-" }}
              </span>
            </div>
          </template>
        </el-table-column>

        <el-table-column label="风险 / 等待" min-width="180">
          <template #default="{ row }">
            <div class="readiness-cell">
              <el-tag :type="riskTagType(row)">{{ riskLabel(row) }}</el-tag>
              <span class="meta-line">
                {{
                  row.diagnostics?.current_wait_seconds !== null && row.diagnostics?.current_wait_seconds !== undefined
                    ? `等待 ${formatSeconds(row.diagnostics.current_wait_seconds)}`
                    : "暂无等待数据"
                }}
              </span>
            </div>
          </template>
        </el-table-column>

        <el-table-column label="进度" min-width="150">
          <template #default="{ row }">
            <div class="readiness-cell">
              <el-progress :percentage="row.summary?.progress_percent || 0" :stroke-width="8" :show-text="false" />
              <span class="meta-line">{{ row.summary?.progress_percent || 0 }}%</span>
            </div>
          </template>
        </el-table-column>

        <el-table-column label="异常摘要" min-width="220">
          <template #default="{ row }">
            <div class="readiness-cell">
              <el-tag :type="tagType(row.issue?.severity || 'info')">{{ row.issue?.label || "无" }}</el-tag>
              <span class="meta-line">
                {{ row.issue?.execution_segment_label ? `${row.issue.execution_segment_label} / ` : "" }}{{ diagnosticSummary(row) }}
              </span>
            </div>
          </template>
        </el-table-column>

        <el-table-column label="运行关注" min-width="220">
          <template #default="{ row }">
            <div class="readiness-cell">
              <el-tag :type="attentionTagType(row)">{{ attentionLabel(row) }}</el-tag>
              <span class="meta-line">{{ attentionDetail(row) }}</span>
            </div>
          </template>
        </el-table-column>

        <el-table-column label="证据" min-width="220">
          <template #default="{ row }">
            <div class="readiness-cell">
              <el-popover placement="left" :width="420" trigger="click">
                <template #reference>
                  <el-button text class="evidence-trigger">
                    <el-tag :type="evidenceTagType(row)">{{ evidenceSummary(row) }}</el-tag>
                  </el-button>
                </template>
                <div class="suggestion-list">
                  <div class="suggestion-item">
                    <strong>摘要：</strong> {{ evidenceSummary(row) }}
                  </div>
                  <div class="suggestion-item">
                    <strong>首要线索：</strong> {{ firstEvidenceLine(row) }}
                  </div>
                  <div v-if="row.issue?.suggestion" class="suggestion-item">
                    <strong>处理建议：</strong> {{ row.issue.suggestion }}
                  </div>
                  <div v-if="row.evidence?.screenshots?.length" class="table-evidence-gallery">
                    <a
                      v-for="shot in row.evidence?.screenshots || []"
                      :key="shot.url"
                      class="table-evidence-shot"
                      :href="shot.url"
                      target="_blank"
                      rel="noreferrer"
                    >
                      <img :src="shot.url" :alt="shot.name" />
                      <span class="meta-line">{{ shot.name }}</span>
                    </a>
                  </div>
                  <div
                    v-for="line in filteredEvidenceLines(row)"
                    :key="`${row.id}-${line}`"
                    class="suggestion-item table-evidence-log"
                  >
                    {{ line }}
                  </div>
                  <div
                    v-if="!(row.evidence?.screenshots?.length) && !filteredEvidenceLines(row).length"
                    class="suggestion-item"
                  >
                    暂无截图或匹配日志
                  </div>
                </div>
              </el-popover>
              <span class="meta-line">{{ firstEvidenceLine(row) }}</span>
            </div>
          </template>
        </el-table-column>

        <el-table-column prop="priority" label="优先级" width="100" />

        <el-table-column label="操作" width="420" fixed="right">
          <template #default="{ row }">
            <div class="readiness-cell">
              <span class="meta-line">{{ deviceName(row) }}</span>
              <el-space wrap>
              <el-button size="small" :disabled="!canAssign(row)" @click="$emit('assign', row)">指派</el-button>
              <el-button size="small" @click="$emit('detail', row)">详情</el-button>
              <el-button size="small" :disabled="!canRetry(row)" @click="$emit('retry', row)">重试</el-button>
              <el-button size="small" type="danger" :disabled="!canCancel(row)" @click="$emit('cancel', row)">取消</el-button>
              <el-button v-if="canStart(row)" size="small" type="primary" @click="$emit('command', 'start', row)">
                开始执行
              </el-button>
              <el-button v-if="canSavingResult(row)" size="small" @click="$emit('command', 'saving_result', row)">
                回写结果
              </el-button>
              <el-button
                v-if="canFinishSuccess(row)"
                size="small"
                type="success"
                @click="$emit('command', 'finish_success', row)"
              >
                标记成功
              </el-button>
              <el-button
                v-if="canFinishFailed(row)"
                size="small"
                type="danger"
                @click="$emit('command', 'finish_failed', row)"
              >
                标记失败
              </el-button>
              </el-space>
            </div>
          </template>
        </el-table-column>
      </el-table>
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
</style>
