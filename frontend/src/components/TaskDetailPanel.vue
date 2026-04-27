<script setup lang="ts">
import { computed } from "vue";
import type { TaskDetailResponse, TaskItem, TaskStep } from "../types";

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

const normalizedTaskContext = computed(() => parseMaybeJson(props.task?.context_json));
const normalizedTaskResult = computed(() => parseMaybeJson(props.task?.result_json));
const queueWaitInfo = computed(() => {
  const context = normalizedTaskContext.value as Record<string, unknown>;
  return context?.queue_wait && typeof context.queue_wait === "object"
    ? (context.queue_wait as Record<string, unknown>)
    : null;
});
const manualRecoveryInfo = computed(() => {
  const context = normalizedTaskContext.value as Record<string, unknown>;
  return context?.manual_recovery && typeof context.manual_recovery === "object"
    ? (context.manual_recovery as Record<string, unknown>)
    : null;
});
const autoRetryInfo = computed(() => {
  const context = normalizedTaskContext.value as Record<string, unknown>;
  return context?.auto_retry && typeof context.auto_retry === "object"
    ? (context.auto_retry as Record<string, unknown>)
    : null;
});
const evidence = computed(() => props.task?.evidence ?? null);
const normalizedSteps = computed(() =>
  props.steps.map((step) => ({
    ...step,
    payload: parseMaybeJson(step.payload_json),
  })),
);
const latestStep = computed(() => normalizedSteps.value[normalizedSteps.value.length - 1] ?? null);

function statusTagType(status: string) {
  if (["success", "done"].includes(status)) return "success";
  if (["failed", "error", "cancelled", "danger"].includes(status)) return "danger";
  if (["running", "saving_result", "assigned", "active", "warning"].includes(status)) return "warning";
  return "info";
}

function diagnosticTagType(status: string) {
  if (status === "danger") return "danger";
  if (status === "warning") return "warning";
  if (status === "success") return "success";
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

function stepDuration(stepName: string, createdAt?: string) {
  const matched = props.task?.diagnostics?.steps?.find(
    (item) => item.step_name === stepName && item.created_at === createdAt,
  );
  return formatSeconds(matched?.duration_seconds);
}

const diagnosticSummaryLines = computed(() => {
  if (!props.task) return [];

  const lines: string[] = [];
  const currentStage = props.summary?.current_stage_label || "未知阶段";
  const currentSegment = props.summary?.execution_segment_label || "未知环节";
  const latestError = props.summary?.latest_error || props.task.error_message || "";

  lines.push(`当前任务位于“${currentSegment}”环节，阶段为“${currentStage}”，状态为“${formatTaskStatus(props.task.status)}”。`);

  if (props.issue && props.issue.category !== "none") {
    lines.push(
      `系统判断本次问题更接近“${props.issue.label}”${props.issue.execution_segment_label ? `，主要卡在“${props.issue.execution_segment_label}”环节。` : "。"}`
    );
  }

  if (latestError) {
    lines.push(`最近一次错误是：${latestError}`);
  }

  if (queueWaitInfo.value) {
    lines.push(
      `任务正在等待可用设备，已记录 ${queueWaitInfo.value.defer_count || 0} 次排队，最近一次时间是 ${queueWaitInfo.value.last_deferred_at || "-" }。`,
    );
  }

  if (autoRetryInfo.value) {
    lines.push(
      `系统正在自动重试，失败类别是“${autoRetryInfo.value.category || "-"}”，当前进度 ${autoRetryInfo.value.count || 0} / ${autoRetryInfo.value.limit || 0}。`,
    );
  }

  if (manualRecoveryInfo.value) {
    lines.push(
      `这个任务已经做过一次人工恢复，来源状态是“${manualRecoveryInfo.value.from_status || "-"}”，恢复时间是 ${manualRecoveryInfo.value.requeued_at || "-" }。`,
    );
  }

  if (props.diagnostics?.slowest_step) {
    lines.push(
      `当前最慢的步骤是“${props.diagnostics.slowest_step.step_label}”，耗时 ${formatSeconds(props.diagnostics.slowest_step.duration_seconds)}。`,
    );
  } else if (props.diagnostics?.current_wait_seconds !== null && props.diagnostics?.current_wait_seconds !== undefined) {
    lines.push(`当前步骤已经等待 ${formatSeconds(props.diagnostics.current_wait_seconds)}。`);
  }

  if (props.issue?.suggestion) {
    lines.push(`建议优先执行：${props.issue.suggestion}`);
  } else if (recoveryAction.value?.detail) {
    lines.push(`建议下一步：${recoveryAction.value.detail}`);
  }

  return lines;
});

const recoveryAction = computed(() => {
  if (!props.task || !props.issue) return null;
  const category = props.issue.category || "unknown";
  if (category === "capacity") {
    return {
      label: "去设备页处理",
      detail: "当前没有空闲设备，优先检查设备页里的异常设备或等待已有任务执行完成。",
      action: "openDevices" as const,
      type: "warning",
    };
  }
  if (category === "device" && props.task.device_id) {
    return {
      label: "恢复设备",
      detail: "先把当前设备恢复为空闲，再决定是否重试。",
      action: "recoverDevice" as const,
      type: "danger",
    };
  }
  if (category === "environment") {
    return {
      label: "检查环境",
      detail: "优先检查 ADB、MuMu 路径和启动台状态。",
      action: "openLauncher" as const,
      type: "warning",
    };
  }
  if (category.startsWith("login")) {
    return {
      label: "检查账号",
      detail: "优先检查账号密码、登录态或默认设备绑定。",
      action: "openAccounts" as const,
      type: "warning",
    };
  }
  if (props.task.allowed_actions?.retry) {
    return {
      label: "直接重试",
      detail: "当前任务允许重试，可以重新入队验证是否偶发失败。",
      action: "retry" as const,
      type: "success",
    };
  }
  return null;
});
</script>

<template>
  <el-drawer :model-value="visible" size="42%" title="任务详情" @close="$emit('close')">
    <div v-if="task">
      <div class="launcher-shortcut-grid">
        <div class="launcher-shortcut-card">
          <div class="stage-title-row">
            <strong>任务概览</strong>
            <el-tag :type="statusTagType(task.status)">{{ formatTaskStatus(task.status) }}</el-tag>
          </div>
          <div class="meta-line">{{ formatTaskType(task.task_type) }} ({{ task.task_type }})</div>
          <div class="meta-line">{{ accountLabel(task) }}</div>
          <div class="meta-line">{{ deviceLabel(task.device_id) }}</div>
        </div>

        <div class="launcher-shortcut-card">
          <div class="stage-title-row">
            <strong>执行摘要</strong>
            <el-tag type="info">优先级 {{ task.priority }}</el-tag>
          </div>
          <div class="meta-line">执行环节：{{ summary?.execution_segment_label || "-" }}</div>
          <div class="meta-line">当前阶段：{{ summary?.current_stage_label || "-" }}</div>
          <div class="meta-line">重试次数：{{ task.retry_count }}</div>
          <div class="meta-line">最近错误：{{ summary?.latest_error || task.error_message || "-" }}</div>
        </div>
      </div>

      <div class="issue-card" v-if="task.allowed_actions">
        <el-collapse>
          <el-collapse-item name="manual-actions">
            <template #title>
              <div class="stage-title-row" style="width: 100%">
                <strong>调试与兜底动作</strong>
                <el-tag type="warning">默认收起</el-tag>
              </div>
            </template>
            <div class="meta-line">
              指派 {{ task.allowed_actions.assign ? "可用" : "禁用" }} /
              取消 {{ task.allowed_actions.cancel ? "可用" : "禁用" }} /
              重试 {{ task.allowed_actions.retry ? "可用" : "禁用" }}
            </div>
            <div class="meta-line">
              这些按钮用于人工推进任务状态，适合调试、兜底和排障；日常使用优先看推荐动作和任务中心，不建议把这里当主流程入口。
            </div>
            <el-space wrap class="launcher-actions" style="margin-top: 8px">
              <el-button v-if="task.allowed_actions.start" size="small" type="primary" @click="$emit('command', 'start', task)">
                开始执行
              </el-button>
              <el-button
                v-if="task.allowed_actions.saving_result"
                size="small"
                @click="$emit('command', 'saving_result', task)"
              >
                进入结果回写
              </el-button>
              <el-button
                v-if="task.allowed_actions.finish_success"
                size="small"
                type="success"
                @click="$emit('command', 'finish_success', task)"
              >
                标记成功
              </el-button>
              <el-button
                v-if="task.allowed_actions.finish_failed"
                size="small"
                type="danger"
                @click="$emit('command', 'finish_failed', task)"
              >
                标记失败
              </el-button>
            </el-space>
          </el-collapse-item>
        </el-collapse>
      </div>

      <div class="issue-card" v-if="issue && issue.category !== 'none'" :data-severity="issue.severity">
        <div class="stage-title-row">
          <strong>异常分类</strong>
          <el-tag :type="statusTagType(issue.severity)">{{ issue.label }}</el-tag>
        </div>
        <div class="meta-line">卡住环节：{{ issue.execution_segment_label || summary?.execution_segment_label || "-" }}</div>
        <div class="meta-line">{{ issue.message || "暂无详细信息" }}</div>
        <div class="meta-line">建议重试：{{ issue.retryable ? "是" : "否" }}</div>
        <div class="meta-line" v-if="issue.suggestion">处理建议：{{ issue.suggestion }}</div>
        <div v-if="recoveryAction" class="meta-line">推荐动作：{{ recoveryAction.detail }}</div>
        <el-button
          v-if="recoveryAction && recoveryAction.action === 'recoverDevice'"
          size="small"
          :type="recoveryAction.type"
          plain
          @click="$emit('recoverDevice', task)"
        >
          {{ recoveryAction.label }}
        </el-button>
        <el-button
          v-else-if="recoveryAction && recoveryAction.action === 'openDevices'"
          size="small"
          :type="recoveryAction.type"
          plain
          @click="$emit('openPanel', 'devices')"
        >
          {{ recoveryAction.label }}
        </el-button>
        <el-button
          v-else-if="recoveryAction && recoveryAction.action === 'openLauncher'"
          size="small"
          :type="recoveryAction.type"
          plain
          @click="$emit('openPanel', 'launcher')"
        >
          {{ recoveryAction.label }}
        </el-button>
        <el-button
          v-else-if="recoveryAction && recoveryAction.action === 'openAccounts'"
          size="small"
          :type="recoveryAction.type"
          plain
          @click="$emit('openPanel', 'accounts')"
        >
          {{ recoveryAction.label }}
        </el-button>
        <el-button
          v-else-if="recoveryAction && recoveryAction.action === 'retry'"
          size="small"
          :type="recoveryAction.type"
          plain
          @click="$emit('retry', task)"
        >
          {{ recoveryAction.label }}
        </el-button>
      </div>

      <div class="progress-strip" v-if="summary">
        <div class="progress-strip-head">
          <strong>流程进度</strong>
          <span>{{ summary.progress_percent }}%</span>
        </div>
        <el-progress :percentage="summary.progress_percent" :stroke-width="10" :show-text="false" />
      </div>

      <div class="issue-card" v-if="diagnosticSummaryLines.length" data-severity="info">
        <div class="stage-title-row">
          <strong>诊断摘要</strong>
          <el-tag type="info">快速判断</el-tag>
        </div>
        <div class="warning-list">
          <div v-for="line in diagnosticSummaryLines" :key="line" class="suggestion-item">
            {{ line }}
          </div>
        </div>
      </div>

      <div class="issue-card" v-if="queueWaitInfo" data-severity="warning">
        <div class="stage-title-row">
          <strong>排队等待</strong>
          <el-tag type="warning">等待中</el-tag>
        </div>
        <div class="meta-line">等待原因：{{ queueWaitInfo.reason || "暂无" }}</div>
        <div class="meta-line">累计等待：{{ queueWaitInfo.defer_count || 0 }} 次</div>
        <div class="meta-line">最后记录：{{ queueWaitInfo.last_deferred_at || "-" }}</div>
      </div>

      <div class="issue-card" v-if="manualRecoveryInfo" data-severity="success">
        <div class="stage-title-row">
          <strong>恢复记录</strong>
          <el-tag type="success">已回队</el-tag>
        </div>
        <div class="meta-line">恢复原因：{{ manualRecoveryInfo.reason || "暂无" }}</div>
        <div class="meta-line">来源状态：{{ manualRecoveryInfo.from_status || "-" }}</div>
        <div class="meta-line">恢复时间：{{ manualRecoveryInfo.requeued_at || "-" }}</div>
      </div>

      <div class="issue-card" v-if="autoRetryInfo" data-severity="warning">
        <div class="stage-title-row">
          <strong>自动重试</strong>
          <el-tag type="warning">进行中</el-tag>
        </div>
        <div class="meta-line">失败类别：{{ autoRetryInfo.category || "-" }}</div>
        <div class="meta-line">重试进度：{{ autoRetryInfo.count || 0 }} / {{ autoRetryInfo.limit || 0 }}</div>
        <div class="meta-line">最近回队：{{ autoRetryInfo.last_requeued_at || "-" }}</div>
        <div class="meta-line">最近错误：{{ autoRetryInfo.last_error || "-" }}</div>
      </div>

      <div class="issue-card" :data-severity="diagnostics.overall_severity" v-if="diagnostics">
        <div class="stage-title-row">
          <strong>耗时诊断</strong>
          <el-tag :type="diagnosticTagType(diagnostics.overall_severity)">
            {{
              diagnostics.overall_severity === "danger"
                ? "疑似卡住"
                : diagnostics.overall_severity === "warning"
                  ? "存在延迟"
                  : "状态正常"
            }}
          </el-tag>
        </div>
        <div class="meta-line">总耗时：{{ formatSeconds(diagnostics.total_runtime_seconds) }}</div>
        <div class="meta-line" v-if="diagnostics.current_wait_seconds !== null">
          当前步骤等待：{{ formatSeconds(diagnostics.current_wait_seconds) }}
        </div>
        <div class="meta-line" v-if="diagnostics.slowest_step">
          最慢步骤：{{ diagnostics.slowest_step.step_label }} / {{ formatSeconds(diagnostics.slowest_step.duration_seconds) }}
        </div>
        <div class="meta-line" v-if="diagnostics.stage_durations.length">
          阶段耗时：
          {{
            diagnostics.stage_durations
              .map((item) => `${item.stage_key} ${formatSeconds(item.duration_seconds)}`)
              .join(" / ")
          }}
        </div>
        <div class="warning-list" v-if="diagnostics.alerts.length">
          <div v-for="alert in diagnostics.alerts" :key="`${alert.type}-${alert.message}`" class="suggestion-item">
            <strong>{{ alert.severity === "danger" ? "严重" : "提醒" }}</strong> {{ alert.message }}
          </div>
        </div>
      </div>

      <div class="stage-board" v-if="summary">
        <div v-for="stage in summary.stage_items" :key="stage.key" class="stage-card" :data-state="stage.state">
          <div class="stage-title-row">
            <strong>{{ stage.label }}</strong>
            <el-tag size="small" :type="statusTagType(stage.state)">{{ formatTaskStatus(stage.state) }}</el-tag>
          </div>
          <div class="meta-line">{{ stage.key }}</div>
        </div>
      </div>

      <el-divider />
      <h3>最近证据</h3>
      <div v-if="evidence && (evidence.screenshots.length || evidence.log_excerpt.length)" class="evidence-stack">
        <div v-if="evidence.screenshots.length" class="issue-card" data-severity="warning">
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
              <div class="meta-line">{{ shot.name }}</div>
              <div class="meta-line">{{ shot.modified_at }}</div>
            </a>
          </div>
        </div>

        <div v-if="evidence.log_excerpt.length" class="issue-card" data-severity="success">
          <div class="stage-title-row">
            <strong>最近日志</strong>
            <a v-if="evidence.log_file" class="meta-line" :href="evidence.log_file" target="_blank" rel="noreferrer">
              打开完整日志
            </a>
          </div>
          <pre class="json-box">{{ evidence.log_excerpt.join("\n") }}</pre>
        </div>
      </div>
      <el-empty v-else description="暂无最近截图或日志摘录" />

      <el-divider />
      <h3>最近步骤</h3>
      <div v-if="latestStep" class="task-step">
        <div class="task-step-head">
          <strong>{{ latestStep.step_label || latestStep.step_name }}</strong>
          <el-tag size="small" :type="statusTagType(latestStep.status)">{{ formatTaskStatus(latestStep.status) }}</el-tag>
        </div>
        <div class="meta-line">执行环节：{{ latestStep.execution_segment_label || "-" }}</div>
        <div class="meta-line">{{ latestStep.step_name }}</div>
        <div class="meta-line">{{ latestStep.created_at || "-" }}</div>
        <div class="meta-line">耗时：{{ stepDuration(latestStep.step_name, latestStep.created_at) }}</div>
        <div class="meta-line" v-if="latestStep.error_message">错误：{{ latestStep.error_message }}</div>
        <pre class="json-box">{{ JSON.stringify(latestStep.payload || {}, null, 2) }}</pre>
      </div>
      <el-empty v-else description="暂无步骤记录" />

      <el-divider />
      <el-collapse>
        <el-collapse-item name="deep-debug">
          <template #title>
            <div class="stage-title-row" style="width: 100%">
              <strong>深度排障信息</strong>
              <el-tag type="info">完整步骤 / 上下文 / 结果</el-tag>
            </div>
          </template>

          <h3>完整步骤</h3>
          <div v-if="normalizedSteps.length">
            <div v-for="step in normalizedSteps" :key="step.id" class="task-step">
              <div class="task-step-head">
                <strong>{{ step.step_label || step.step_name }}</strong>
                <el-tag size="small" :type="statusTagType(step.status)">{{ formatTaskStatus(step.status) }}</el-tag>
              </div>
              <div class="meta-line">执行环节：{{ step.execution_segment_label || "-" }}</div>
              <div class="meta-line">{{ step.step_name }}</div>
              <div class="meta-line">{{ step.created_at || "-" }}</div>
              <div class="meta-line">耗时：{{ stepDuration(step.step_name, step.created_at) }}</div>
              <div class="meta-line" v-if="step.error_message">错误：{{ step.error_message }}</div>
              <pre class="json-box">{{ JSON.stringify(step.payload || {}, null, 2) }}</pre>
            </div>
          </div>
          <el-empty v-else description="暂无步骤记录" />

          <h3>上下文</h3>
          <pre class="json-box">{{ JSON.stringify(normalizedTaskContext, null, 2) }}</pre>

          <h3>结果</h3>
          <pre class="json-box">{{ JSON.stringify(normalizedTaskResult, null, 2) }}</pre>
        </el-collapse-item>
      </el-collapse>
    </div>

    <el-empty v-else description="请选择任务" />
  </el-drawer>
</template>
