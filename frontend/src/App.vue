<script setup lang="ts">
import { computed, nextTick, onMounted, proxyRefs, ref, watch } from "vue";
import AccountEditor from "./components/AccountEditor.vue";
import AccountTable from "./components/AccountTable.vue";
import DeviceEditor from "./components/DeviceEditor.vue";
import DeviceTable from "./components/DeviceTable.vue";
import BatchTaskCreator from "./components/BatchTaskCreator.vue";
import LauncherPanel from "./components/LauncherPanel.vue";
import TaskCenter from "./components/TaskCenter.vue";
import TaskCreator from "./components/TaskCreator.vue";
import TaskDetailPanel from "./components/TaskDetailPanel.vue";
import TemplateEditor from "./components/TemplateEditor.vue";
import TemplateTable from "./components/TemplateTable.vue";
import { useAdminConsole } from "./composables/useAdminConsole";

const admin = proxyRefs(useAdminConsole());
type WorkspacePanel = "launcher" | "tasks" | "accounts" | "devices" | "templates";
type AlertSeverity = "success" | "warning" | "danger" | "info";
type HomepageAlertItem = {
  key: string;
  title: string;
  detail: string;
  type: AlertSeverity;
  tag: string;
  primaryLabel: string;
  primaryAction: () => void;
  secondaryLabel?: string;
  secondaryAction?: () => void;
};

const activePanel = ref<WorkspacePanel>("launcher");
const workspacePanelRef = ref<HTMLElement | null>(null);
const APP_PANEL_STORAGE_KEY = "auto_huili_active_panel";
const TASK_CENTER_STORAGE_KEY = "auto_huili_task_center_preferences";
const APP_THEME_STORAGE_KEY = "auto_huili_admin_theme";

const panelOptions = [
  { label: "启动台", value: "launcher" },
  { label: "任务", value: "tasks" },
  { label: "账号", value: "accounts" },
  { label: "设备", value: "devices" },
  { label: "模板", value: "templates" },
];

const panelMeta: Record<WorkspacePanel, { title: string; description: string }> = {
  launcher: {
    title: "启动台",
    description: "先确认环境、设备和 Worker 状态，再决定是准备设备还是直接下发任务。",
  },
  tasks: {
    title: "任务",
    description: "这里集中创建任务、观察执行进度、处理异常和做批量操作。",
  },
  accounts: {
    title: "账号",
    description: "维护账号、密码和默认设备绑定，确保任务创建时可以自动带出配置。",
  },
  devices: {
    title: "设备",
    description: "查看设备健康度、修复建议和占用状态，适合先排掉设备侧问题。",
  },
  templates: {
    title: "模板",
    description: "统一维护采集模板和 IPO 参数，让日常执行尽量不再依赖 Excel。",
  },
};

const themeOptions = [
  { label: "夜航蓝", value: "midnight", swatch: "linear-gradient(135deg, #4361ee 0%, #0b1020 100%)" },
  { label: "松针绿", value: "forest", swatch: "linear-gradient(135deg, #22c55e 0%, #081512 100%)" },
  { label: "琥珀金", value: "amber", swatch: "linear-gradient(135deg, #f59e0b 0%, #16100a 100%)" },
  { label: "雾岩灰", value: "slate", swatch: "linear-gradient(135deg, #94a3b8 0%, #10151d 100%)" },
  { label: "柔和护眼", value: "soft", swatch: "linear-gradient(135deg, #60a5fa 0%, #0d1118 100%)" },
  { label: "高对比护眼", value: "contrast", swatch: "linear-gradient(135deg, #f5fbff 0%, #06090f 100%)" },
];
const currentTheme = ref("midnight");

const EXECUTION_SEGMENT_FILTER_MAP: Record<string, string> = {
  "启动 App": "segment:bootstrap",
  登录: "segment:login",
  页面识别: "segment:ui",
  结果回写: "segment:report",
  排队调度: "segment:queue",
  完成收口: "segment:finish",
  未知环节: "segment:unknown",
};
const HOMEPAGE_ACTIVE_TASK_STATUSES = new Set(["queued", "assigned", "running", "saving_result", "active", "warning"]);

function isHomepageActiveTask(task: (typeof admin.tasks)[number]) {
  return HOMEPAGE_ACTIVE_TASK_STATUSES.has(task.status);
}

const quickFlow = [
  "1. 先在环境向导里确认 .env、ADB 和 MuMu 路径。",
  "2. 在后台录入账号、设备和任务模板。",
  "3. 通过一键启动完成设备准备和服务启动。",
  "4. 到任务中心创建任务并观察执行状态。",
];

const readinessText = computed(() => (admin.preflight?.ready ? "已就绪" : "待完善"));
const todayFailedTasks = computed(() => {
  const todayKey = admin.todayExecutionSummary.dateLabel;
  return (admin.tasks || [])
    .filter((item) => {
      const timeText = item.finished_at || item.updated_at || item.created_at || "";
      return String(timeText).slice(0, 10) === todayKey && ["failed", "error"].includes(item.status);
    })
    .slice(0, 5);
});
const todayDispatchSummary = computed(() => {
  const todayKey = admin.todayExecutionSummary.dateLabel;
  const todayTasks = (admin.tasks || []).filter((item) => {
    const timeText = item.finished_at || item.updated_at || item.created_at || "";
    return String(timeText).slice(0, 10) === todayKey;
  });
  const activeTodayTasks = todayTasks.filter(isHomepageActiveTask);

  return {
    waitingWorker: activeTodayTasks.filter((item) => item.allowed_actions?.assign && item.device_id).length,
    needDevice: activeTodayTasks.filter((item) => item.allowed_actions?.assign && !item.device_id).length,
    actionableNow: activeTodayTasks.filter(
      (item) => item.allowed_actions?.start || item.allowed_actions?.saving_result || item.allowed_actions?.finish_success,
    ).length,
    manualAttention: activeTodayTasks.filter(
      (item) =>
        (item.allowed_actions?.finish_failed && ["queued", "assigned", "running", "saving_result"].includes(item.status)) ||
        item.diagnostics?.overall_severity === "danger",
    ).length,
    retryable: todayTasks.filter((item) => ["failed", "error", "cancelled"].includes(item.status) && item.allowed_actions?.retry).length,
  };
});
const homepageDispatchFocus = computed(() => {
  const summary = todayDispatchSummary.value;
  const options = [
    {
      label: "待人工处理",
      count: summary.manualAttention,
      detail: "优先处理已卡住、可人工接管或需要立刻判断的任务。",
      type: "danger",
      panel: "tasks",
    },
    {
      label: "可立即推进",
      count: summary.actionableNow,
      detail: "这些任务已经到了可开始执行、可回写结果或可确认成功的阶段。",
      type: "warning",
      panel: "tasks",
    },
    {
      label: "等待 Worker",
      count: summary.waitingWorker,
      detail: "任务和设备已就绪，主要看 Worker 是否在持续消费。",
      type: "info",
      panel: "launcher",
    },
    {
      label: "待分配设备",
      count: summary.needDevice,
      detail: "这类任务还没绑定设备，先处理设备归属。",
      type: "warning",
      panel: "devices",
    },
    {
      label: "可重试",
      count: summary.retryable,
      detail: "这类任务已失败或取消，可重新入队恢复执行。",
      type: "success",
      panel: "tasks",
    },
  ];
  const top = options.sort((a, b) => b.count - a.count)[0];
  if (!top || top.count === 0) {
    return {
      label: "当前无明显堵点",
      count: 0,
      detail: "今天还没有出现需要立刻处理的任务阻塞，保持观察即可。",
      type: "success",
      panel: "tasks",
    };
  }
  return top;
});

const currentPanelMeta = computed(() => panelMeta[activePanel.value]);

function getTodayDispatchTasks(mode: "waitingWorker" | "needDevice" | "actionableNow" | "manualAttention" | "retryable") {
  const todayKey = admin.todayExecutionSummary.dateLabel;
  const todayTasks = (admin.tasks || []).filter((item) => {
    const timeText = item.finished_at || item.updated_at || item.created_at || "";
    return String(timeText).slice(0, 10) === todayKey;
  });

  if (mode === "waitingWorker") {
    return todayTasks.filter((item) => isHomepageActiveTask(item) && item.allowed_actions?.assign && item.device_id);
  }
  if (mode === "needDevice") {
    return todayTasks.filter((item) => isHomepageActiveTask(item) && item.allowed_actions?.assign && !item.device_id);
  }
  if (mode === "actionableNow") {
    return todayTasks.filter(
      (item) =>
        isHomepageActiveTask(item) &&
        (item.allowed_actions?.start || item.allowed_actions?.saving_result || item.allowed_actions?.finish_success),
    );
  }
  if (mode === "manualAttention") {
    return todayTasks.filter(
      (item) =>
        isHomepageActiveTask(item) &&
        item.allowed_actions?.finish_failed &&
        (["queued", "assigned", "running", "saving_result"].includes(item.status) ||
          item.diagnostics?.overall_severity === "danger"),
    );
  }
  return todayTasks.filter((item) => ["failed", "error", "cancelled"].includes(item.status) && item.allowed_actions?.retry);
}

const criticalWarnings = computed(() => (admin.preflight?.warnings || []).slice(0, 4));
const recentFailureReasons = computed(() => {
  const counter = new Map<string, { label: string; count: number }>();
  for (const task of admin.tasks || []) {
    if (!["failed", "error"].includes(task.status)) continue;
    const segment = task.issue?.execution_segment_label || task.summary?.execution_segment_label || "未知环节";
    const reason = task.issue?.label || task.issue?.message || task.error_message || "未知原因";
    const label = `${segment} / ${reason}`;
    const current = counter.get(label);
    if (current) {
      current.count += 1;
    } else {
      counter.set(label, { label, count: 1 });
    }
  }
  return [...counter.values()].sort((a, b) => b.count - a.count).slice(0, 4);
});
const deviceAlertSummary = computed(() =>
  (admin.devices || [])
    .filter((device) => ["offline", "error", "busy"].includes(device.status))
    .slice(0, 4)
    .map((device) => ({
      id: device.id,
      name: device.name,
      status: device.status || "unknown",
      current_task_id: device.current_task_id ?? null,
    })),
);
const failedAccountRanking = computed(() => {
  const counter = new Map<string, { label: string; count: number }>();
  for (const task of admin.tasks || []) {
    if (!["failed", "error"].includes(task.status)) continue;
    const label = task.real_name ? `${task.username || "-"} / ${task.real_name}` : task.username || "未知账号";
    const current = counter.get(label);
    if (current) {
      current.count += 1;
    } else {
      counter.set(label, { label, count: 1 });
    }
  }
  return [...counter.values()].sort((a, b) => b.count - a.count).slice(0, 5);
});
const failedStageRanking = computed(() => {
  const counter = new Map<string, { label: string; count: number }>();
  for (const task of admin.tasks || []) {
    if (!["failed", "error"].includes(task.status)) continue;
    const label = task.summary?.execution_segment_label || task.issue?.execution_segment_label || "未知环节";
    const current = counter.get(label);
    if (current) {
      current.count += 1;
    } else {
      counter.set(label, { label, count: 1 });
    }
  }
  return [...counter.values()].sort((a, b) => b.count - a.count).slice(0, 5);
});
const todayFailureGroups = computed(() => {
  const todayKey = admin.todayExecutionSummary.dateLabel;
  const groups = {
    autoRetry: [] as typeof admin.tasks,
    waitingDevice: [] as typeof admin.tasks,
    manual: [] as typeof admin.tasks,
  };

  for (const task of admin.tasks || []) {
    const timeText = task.finished_at || task.updated_at || task.created_at || "";
    if (String(timeText).slice(0, 10) !== todayKey) continue;

    const category = task.issue?.category || "";
    if (category === "auto_retry") {
      groups.autoRetry.push(task);
      continue;
    }
    if (category === "capacity") {
      groups.waitingDevice.push(task);
      continue;
    }
    if (
      ["failed", "error"].includes(task.status) ||
      category.startsWith("login") ||
      category === "environment" ||
      category === "device" ||
      task.diagnostics?.overall_severity === "danger"
    ) {
      groups.manual.push(task);
    }
  }

  return groups;
});
const hasTodayFailureGroupSignals = computed(
  () =>
    todayFailureGroups.value.autoRetry.length > 0 ||
    todayFailureGroups.value.waitingDevice.length > 0 ||
    todayFailureGroups.value.manual.length > 0,
);
const actionBlockers = computed(() => {
  const items: Array<{
    key: string;
    title: string;
    detail: string;
    panel: string;
    type: "danger" | "warning" | "info";
    actionLabel?: string;
    actionKey?: string;
  }> = [];
  const preflight = admin.preflight;
  if (!preflight) return items;

  if ((preflight.counts.accounts_total || 0) === 0) {
    items.push({
      key: "accounts-empty",
      title: "先录入账号",
      detail: "当前还没有账号，任务无法创建和下发。",
      panel: "accounts",
      type: "danger",
    });
  } else if ((preflight.counts.accounts_ready || 0) === 0) {
    items.push({
      key: "accounts-not-ready",
      title: "补全账号默认设备或密码",
      detail: "账号存在，但还没有可直接执行的账号。",
      panel: "accounts",
      type: "warning",
    });
  }

  if ((preflight.counts.devices_total || 0) === 0) {
    items.push({
      key: "devices-empty",
      title: "先录入设备",
      detail: "当前还没有设备，自动化执行链路还没建立。",
      panel: "devices",
      type: "danger",
    });
  } else if ((preflight.counts.devices_idle || 0) === 0) {
    items.push({
      key: "devices-not-ready",
      title: "准备可用设备",
      detail: "设备存在，但没有可立即接单的空闲设备。",
      panel: "devices",
      type: "warning",
      actionLabel: "一键准备设备",
      actionKey: "prepare-devices",
    });
  }

  if ((preflight.counts.templates_total || 0) === 0) {
    items.push({
      key: "templates-empty",
      title: "先创建模板",
      detail: "当前还没有模板，采集类任务无法直接创建。",
      panel: "templates",
      type: "warning",
      actionLabel: "创建默认模板",
      actionKey: "create-default-template",
    });
  } else if ((preflight.counts.templates_ready || 0) === 0) {
    items.push({
      key: "templates-not-ready",
      title: "补全模板动作",
      detail: "模板存在，但还没有可直接执行的模板。",
      panel: "templates",
      type: "warning",
    });
  }

  if (preflight.env.adb_ready === false || preflight.env.uiautomator2_ready === false || preflight.env.mumu_path_exists === false) {
    items.push({
      key: "launcher-env",
      title: "检查运行环境",
      detail: "ADB、uiautomator2 或 MuMu 路径存在未就绪项。",
      panel: "launcher",
      type: "danger",
    });
  }

  if (
    (preflight.counts.accounts_ready || 0) > 0 &&
    (preflight.counts.devices_idle || 0) > 0 &&
    (preflight.counts.templates_ready || 0) > 0 &&
    (preflight.counts.queued_tasks || 0) === 0
  ) {
    items.push({
      key: "create-sample-task",
      title: "可以直接创建任务",
      detail: "当前账号、设备和模板都已就绪，可以直接生成一条示例任务。",
      panel: "tasks",
      type: "info",
      actionLabel: "创建示例任务",
      actionKey: "create-sample-task",
    });
  }

  return items.slice(0, 4);
});
const operationalActionBlockers = computed(() => actionBlockers.value.filter((item) => item.key !== "create-sample-task"));
const homepageHealthMetrics = computed(() => [
  { label: "今日任务", value: admin.todayExecutionSummary.totalCount },
  { label: "今日成功", value: admin.todayExecutionSummary.successCount },
  { label: "今日失败", value: admin.todayExecutionSummary.failedCount },
  { label: "空闲设备", value: admin.preflight ? `${admin.preflight.counts.devices_idle}/${admin.preflight.counts.devices_total}` : "-" },
  { label: "Worker", value: admin.launcherStatus?.worker.running ? "运行中" : "未运行" },
]);
const homepageAlertItems = computed<HomepageAlertItem[]>(() => {
  const items: HomepageAlertItem[] = [];

  for (const item of operationalActionBlockers.value) {
    const panel = item.panel as WorkspacePanel;
    items.push({
      key: `blocker-${item.key}`,
      title: item.title,
      detail: item.detail,
      type: item.type,
      tag: item.type === "danger" ? "阻塞" : "建议",
      primaryLabel: item.actionLabel || "打开处理",
      primaryAction: item.actionKey ? () => runHomepageAction(item.actionKey as string) : () => openPanel(panel),
      secondaryLabel: item.actionKey ? "打开页面" : undefined,
      secondaryAction: item.actionKey ? () => openPanel(panel) : undefined,
    });
  }

  if (criticalWarnings.value.length && !items.some((item) => item.key === "blocker-launcher-env")) {
    items.push({
      key: "preflight-warnings",
      title: "预检存在警告",
      detail: criticalWarnings.value.join("；"),
      type: "warning",
      tag: "预检",
      primaryLabel: "去启动台",
      primaryAction: () => openPanel("launcher"),
    });
  }

  if (deviceAlertSummary.value.length) {
    const deviceNames = deviceAlertSummary.value.map((device) => `${device.name}(${device.status})`).join("、");
    items.push({
      key: "device-alerts",
      title: `异常设备 ${deviceAlertSummary.value.length} 台`,
      detail: `${deviceNames} 当前不稳定，建议先做运行态恢复，再继续执行任务。`,
      type: "danger",
      tag: "设备",
      primaryLabel: "批量恢复",
      primaryAction: recoverAllAlertDevices,
      secondaryLabel: "打开设备页",
      secondaryAction: () => openPanel("devices"),
    });
  }

  if (todayFailedTasks.value.length) {
    items.push({
      key: "today-failed-tasks",
      title: `今日失败任务 ${todayFailedTasks.value.length} 条`,
      detail: "可先看详情定位账号、环境或设备问题；允许重试的任务可以直接批量重试。",
      type: "danger",
      tag: "任务",
      primaryLabel: "批量重试",
      primaryAction: retryAllTodayFailedTasks,
      secondaryLabel: "去任务中心",
      secondaryAction: () => openPanel("tasks"),
    });
  } else if (recentFailureReasons.value.length) {
    const topReason = recentFailureReasons.value[0];
    items.push({
      key: "recent-failure-reasons",
      title: "最近存在失败原因记录",
      detail: topReason ? `${topReason.count} 次：${topReason.label}` : "历史失败任务仍可在任务中心继续排查。",
      type: "warning",
      tag: "历史",
      primaryLabel: "看失败任务",
      primaryAction: () => openPanel("tasks"),
    });
  }

  if (homepageDispatchFocus.value.count) {
    const severity: AlertSeverity = homepageDispatchFocus.value.type === "success" ? "warning" : (homepageDispatchFocus.value.type as AlertSeverity);
    items.push({
      key: "dispatch-focus",
      title: `今天主要堵点：${homepageDispatchFocus.value.label}`,
      detail: homepageDispatchFocus.value.detail,
      type: severity,
      tag: "调度",
      primaryLabel: "立即处理",
      primaryAction: runHomepageDispatchFocusAction,
      secondaryLabel: "打开任务中心",
      secondaryAction: () => openPanel("tasks"),
    });
  }

  if (!todayFailedTasks.value.length && (admin.taskRiskSummary.danger > 0 || admin.taskRiskSummary.warning > 0)) {
    items.push({
      key: "task-risk",
      title: "存在延迟或疑似卡住任务",
      detail: `疑似卡住 ${admin.taskRiskSummary.danger} 条，延迟 ${admin.taskRiskSummary.warning} 条。`,
      type: admin.taskRiskSummary.danger > 0 ? "danger" : "warning",
      tag: "风险",
      primaryLabel: "排查任务",
      primaryAction: () => openPanel("tasks"),
    });
  }

  return items.slice(0, 6);
});
const homepageAlertState = computed(() => {
  const count = homepageAlertItems.value.length;
  const hasDanger = homepageAlertItems.value.some((item) => item.type === "danger");
  return {
    count,
    tagType: count ? (hasDanger ? "danger" : "warning") : "success",
    title: count ? `需要处理 ${count} 项` : "当前无异常",
    description: count
      ? "异常提醒区已展开，优先处理红色项；处理完成后这里会自动收起。"
      : "系统正常：当前没有失败任务、异常设备或明显堵点。",
  };
});
const showSecondaryInsights = computed(
  () =>
    actionBlockers.value.length > 0 ||
    recentFailureReasons.value.length > 0 ||
    failedStageRanking.value.length > 0 ||
    hasTodayFailureGroupSignals.value ||
    failedAccountRanking.value.length > 0 ||
    deviceAlertSummary.value.length > 0,
);

function scrollToWorkspacePanel() {
  window.requestAnimationFrame(() => {
    if (!workspacePanelRef.value) return;
    const top = workspacePanelRef.value.getBoundingClientRect().top + window.scrollY - 20;
    window.scrollTo({
      top: Math.max(top, 0),
      behavior: "auto",
    });
  });
}

function setActivePanel(panel: WorkspacePanel, options?: { scrollToWorkspace?: boolean }) {
  activePanel.value = panel;
  if (options?.scrollToWorkspace) {
    nextTick(() => {
      scrollToWorkspacePanel();
    });
  }
}

function openTodayFailedTask(task: (typeof admin.tasks)[number]) {
  setActivePanel("tasks", { scrollToWorkspace: true });
  admin.openTaskDetail(task);
}

function retryTodayFailedTask(task: (typeof admin.tasks)[number]) {
  setActivePanel("tasks", { scrollToWorkspace: true });
  admin.runTaskAction("retry", task);
}

function recoverTodayFailedTaskDevice(task: (typeof admin.tasks)[number]) {
  if (!task.device_id) {
    setActivePanel("devices", { scrollToWorkspace: true });
    return;
  }
  const device = (admin.devices || []).find((item) => item.id === task.device_id);
  if (!device) {
    setActivePanel("devices", { scrollToWorkspace: true });
    return;
  }
  setActivePanel("devices", { scrollToWorkspace: true });
  admin.resetDeviceIdle(device);
}

function getFailedTaskRecovery(task: (typeof admin.tasks)[number]) {
  const category = task.issue?.category || "unknown";
  if (category === "device") {
    return {
      label: "先恢复设备",
      detail: "这类失败通常先处理设备 busy/offline/error，再重试更稳。",
      action: () => recoverTodayFailedTaskDevice(task),
      type: "danger",
    };
  }
  if (category === "environment") {
    return {
      label: "先检查环境",
      detail: "这类失败更像 ADB、MuMu 路径或运行环境未就绪。",
      action: () => openPanel("launcher"),
      type: "warning",
    };
  }
  if (category.startsWith("login")) {
    return {
      label: "先检查账号",
      detail: "这类失败更像密码、登录态或账号本身问题。",
      action: () => openPanel("accounts"),
      type: "warning",
    };
  }
  if (category === "ui") {
    return {
      label: "先看任务详情",
      detail: "这类失败通常需要先看页面识别步骤和最近截图。",
      action: () => openTodayFailedTask(task),
      type: "warning",
    };
  }
  return {
    label: "直接重试",
    detail: "没有明显前置修复动作时，优先直接重试这条任务。",
    action: () => retryTodayFailedTask(task),
    type: "success",
  };
}

function retryAllTodayFailedTasks() {
  const retryableTasks = (admin.tasks || []).filter((item) => {
    const timeText = item.finished_at || item.updated_at || item.created_at || "";
    return (
      String(timeText).slice(0, 10) === admin.todayExecutionSummary.dateLabel &&
      Boolean(item.allowed_actions?.retry)
    );
  });
  setActivePanel("tasks", { scrollToWorkspace: true });
  admin.runTaskBatchActionDetailed("retry", retryableTasks);
}

function resetAlertDevice(deviceId: number) {
  const device = (admin.devices || []).find((item) => item.id === deviceId);
  if (!device) return;
  setActivePanel("devices", { scrollToWorkspace: true });
  admin.resetDeviceIdle(device);
}

function recoverAllAlertDevices() {
  const devices = (admin.devices || []).filter((item) => ["offline", "error", "busy"].includes(item.status));
  if (!devices.length) {
    setActivePanel("devices", { scrollToWorkspace: true });
    return;
  }
  setActivePanel("devices", { scrollToWorkspace: true });
  admin.resetDevicesIdle(devices);
}

function openPanel(panel: WorkspacePanel, options?: { scrollToWorkspace?: boolean }) {
  setActivePanel(panel, { scrollToWorkspace: options?.scrollToWorkspace ?? true });
}

function openTaskCenterWithFilter(riskFilter: string, sortMode = "attention") {
  window.localStorage.setItem(
    TASK_CENTER_STORAGE_KEY,
    JSON.stringify({
      riskFilter,
      sortMode,
    }),
  );
  setActivePanel("tasks", { scrollToWorkspace: true });
}

function executionSegmentFilterValue(label: string) {
  return EXECUTION_SEGMENT_FILTER_MAP[label] || "all";
}

function runHomepageAction(action: string) {
  if (action === "prepare-devices") {
    setActivePanel("launcher", { scrollToWorkspace: true });
    admin.prepareLauncherDevices();
    return;
  }
  if (action === "create-default-template") {
    setActivePanel("launcher", { scrollToWorkspace: true });
    admin.createDefaultTemplateQuick();
    return;
  }
  if (action === "create-sample-task") {
    setActivePanel("launcher", { scrollToWorkspace: true });
    admin.createSampleTaskQuick();
    return;
  }
  if (action === "guided-launch") {
    setActivePanel("launcher", { scrollToWorkspace: true });
    admin.runGuidedLaunch();
    return;
  }
  if (action === "start-worker") {
    setActivePanel("launcher", { scrollToWorkspace: true });
    admin.startWorker();
    return;
  }
  if (action === "start-stack") {
    setActivePanel("launcher", { scrollToWorkspace: true });
    admin.startStack();
  }
}

function runHomepageDispatchFocusAction() {
  const focus = homepageDispatchFocus.value;
  if (!focus || !focus.count) {
    openPanel("tasks");
    return;
  }

  if (focus.label === "等待 Worker") {
    setActivePanel("launcher", { scrollToWorkspace: true });
    admin.startWorker();
    return;
  }
  if (focus.label === "待分配设备") {
    openPanel("devices");
    return;
  }
  if (focus.label === "可立即推进") {
    const tasks = getTodayDispatchTasks("actionableNow");
    const startTasks = tasks.filter((item) => item.allowed_actions?.start);
    const savingResultTasks = tasks.filter((item) => item.allowed_actions?.saving_result);
    const finishSuccessTasks = tasks.filter((item) => item.allowed_actions?.finish_success);
    setActivePanel("tasks", { scrollToWorkspace: true });
    if (startTasks.length) {
      admin.runTaskBatchCommandDetailed("start", startTasks);
      return;
    }
    if (savingResultTasks.length) {
      admin.runTaskBatchCommandDetailed("saving_result", savingResultTasks);
      return;
    }
    if (finishSuccessTasks.length) {
      admin.runTaskBatchCommandDetailed("finish_success", finishSuccessTasks);
      return;
    }
    return;
  }
  if (focus.label === "待人工处理") {
    setActivePanel("tasks", { scrollToWorkspace: true });
    admin.runTaskBatchCommandDetailed("finish_failed", getTodayDispatchTasks("manualAttention"));
    return;
  }
  if (focus.label === "可重试") {
    setActivePanel("tasks", { scrollToWorkspace: true });
    admin.runTaskBatchActionDetailed("retry", getTodayDispatchTasks("retryable"));
    return;
  }

  openPanel(focus.panel);
}

function applyTheme(theme: string) {
  const normalized = themeOptions.some((item) => item.value === theme) ? theme : "midnight";
  currentTheme.value = normalized;
  document.documentElement.setAttribute("data-theme", normalized);
  window.localStorage.setItem(APP_THEME_STORAGE_KEY, normalized);
}

onMounted(() => {
  const savedPanel = window.localStorage.getItem(APP_PANEL_STORAGE_KEY);
  if (savedPanel) {
    activePanel.value = savedPanel;
  }
  const savedTheme = window.localStorage.getItem(APP_THEME_STORAGE_KEY);
  applyTheme(savedTheme || "midnight");
});

watch(activePanel, (value) => {
  window.localStorage.setItem(APP_PANEL_STORAGE_KEY, value);
});

watch(currentTheme, (value) => {
  applyTheme(value);
});
</script>

<template>
  <div class="page-shell">
    <div class="page-hero">
      <div>
        <h1 class="page-title">慧利自动化后台</h1>
        <p class="page-subtitle">
          把环境检查、设备准备、任务下发、状态跟踪和故障定位收敛到一个控制台里，尽量减少脚本感和 Excel 依赖。
        </p>
        <div class="warning-list">
          <div v-for="item in quickFlow" :key="item">{{ item }}</div>
        </div>
      </div>
      <div class="hero-actions">
        <div class="theme-switcher">
          <span class="theme-switcher-label">风格</span>
          <button
            v-for="item in themeOptions"
            :key="item.value"
            type="button"
            class="theme-chip"
            :class="{ 'is-active': currentTheme === item.value }"
            :title="item.label"
            @click="applyTheme(item.value)"
          >
            <span class="theme-chip-swatch" :style="{ background: item.swatch }"></span>
            <span>{{ item.label }}</span>
          </button>
        </div>
        <el-button type="primary" :loading="admin.loading" @click="admin.refreshAll">刷新全局状态</el-button>
        <el-button plain tag="a" href="/">打开旧版首页</el-button>
      </div>
    </div>

    <div class="panel home-alert-panel" :data-state="homepageAlertState.count ? 'alert' : 'healthy'">
      <div class="home-alert-topline">
        <div>
          <div class="eyebrow">异常提醒区</div>
          <h2>{{ homepageAlertState.title }}</h2>
          <p>{{ homepageAlertState.description }}</p>
        </div>
        <el-tag :type="homepageAlertState.tagType" size="large">
          {{ homepageAlertState.count ? `${homepageAlertState.count} 项待处理` : "健康" }}
        </el-tag>
      </div>

      <div class="home-health-strip">
        <div v-for="metric in homepageHealthMetrics" :key="metric.label" class="home-health-item">
          <span>{{ metric.label }}</span>
          <strong>{{ metric.value }}</strong>
        </div>
      </div>

      <div v-if="homepageAlertItems.length" class="home-alert-list">
        <div v-for="item in homepageAlertItems" :key="item.key" class="home-alert-item" :data-severity="item.type">
          <div class="home-alert-main">
            <el-tag :type="item.type">{{ item.tag }}</el-tag>
            <div>
              <strong>{{ item.title }}</strong>
              <p>{{ item.detail }}</p>
            </div>
          </div>
          <div class="home-alert-actions">
            <el-button size="small" type="primary" @click="item.primaryAction()">{{ item.primaryLabel }}</el-button>
            <el-button v-if="item.secondaryAction" size="small" plain @click="item.secondaryAction()">
              {{ item.secondaryLabel }}
            </el-button>
          </div>
        </div>
      </div>

    </div>

    <div v-if="false" class="stats-grid">
      <div class="panel stat-card">
        <div class="stat-label">排队中</div>
        <div class="stat-value">{{ admin.summary.queued }}</div>
      </div>
      <div class="panel stat-card">
        <div class="stat-label">执行中</div>
        <div class="stat-value">{{ admin.summary.running }}</div>
      </div>
      <div class="panel stat-card">
        <div class="stat-label">已成功</div>
        <div class="stat-value">{{ admin.summary.success_count }}</div>
      </div>
      <div class="panel stat-card">
        <div class="stat-label">已失败</div>
        <div class="stat-value">{{ admin.summary.failed_count }}</div>
      </div>
      <div class="panel stat-card stat-card-warning">
        <div class="stat-label">延迟任务</div>
        <div class="stat-value">{{ admin.taskRiskSummary.warning }}</div>
        <div class="meta-line">运行中 {{ admin.taskRiskSummary.runningWarning }}</div>
      </div>
      <div class="panel stat-card stat-card-danger">
        <div class="stat-label">疑似卡住</div>
        <div class="stat-value">{{ admin.taskRiskSummary.danger }}</div>
        <div class="meta-line">运行中 {{ admin.taskRiskSummary.runningDanger }}</div>
      </div>
    </div>

    <div v-if="false" class="dashboard-grid">
      <div class="panel dashboard-panel">
        <div class="section-head">
          <h2>今日执行结果</h2>
          <el-tag :type="admin.todayExecutionSummary.failedCount ? 'danger' : admin.todayExecutionSummary.successCount ? 'success' : 'info'">
            {{ admin.todayExecutionSummary.dateLabel }}
          </el-tag>
        </div>
        <div class="section-body preflight-body">
          <div class="dashboard-metric-row">
            <div class="preflight-item">
              <span class="muted">今日任务</span>
              <strong>{{ admin.todayExecutionSummary.totalCount }}</strong>
            </div>
            <div class="preflight-item">
              <span class="muted">成功率</span>
              <strong>{{ admin.todayExecutionSummary.successRate }}%</strong>
            </div>
            <div class="preflight-item">
              <span class="muted">失败数</span>
              <strong>{{ admin.todayExecutionSummary.failedCount }}</strong>
            </div>
          </div>

          <div class="task-summary-strip panel">
            <div class="task-summary-item">
              <span class="muted">等待 Worker</span>
              <strong>{{ todayDispatchSummary.waitingWorker }}</strong>
            </div>
            <div class="task-summary-item">
              <span class="muted">待分配设备</span>
              <strong>{{ todayDispatchSummary.needDevice }}</strong>
            </div>
            <div class="task-summary-item">
              <span class="muted">可立即推进</span>
              <strong>{{ todayDispatchSummary.actionableNow }}</strong>
            </div>
            <div class="task-summary-item task-summary-risk">
              <span class="muted">待人工处理</span>
              <el-tag :type="todayDispatchSummary.manualAttention ? 'danger' : 'success'">
                {{ todayDispatchSummary.manualAttention }}
              </el-tag>
            </div>
            <div class="task-summary-item">
              <span class="muted">可重试</span>
              <strong>{{ todayDispatchSummary.retryable }}</strong>
            </div>
          </div>

          <div class="issue-card launcher-compact-issue" :data-severity="homepageDispatchFocus.count ? homepageDispatchFocus.type : 'success'">
            <div class="stage-title-row">
              <strong>今天主要堵点：{{ homepageDispatchFocus.label }}</strong>
              <el-tag :type="homepageDispatchFocus.count ? homepageDispatchFocus.type : 'success'">
                {{ homepageDispatchFocus.count }} 项
              </el-tag>
            </div>
            <div class="meta-line">{{ homepageDispatchFocus.detail }}</div>
            <el-button size="small" type="primary" @click="runHomepageDispatchFocusAction()">立即处理</el-button>
          </div>

          <div v-if="todayFailedTasks.length" class="quick-failure-grid">
            <div class="stage-title-row" style="margin-bottom: 8px">
              <span class="meta-line">失败任务可从这里直接重试，不必先进入详情逐个处理。</span>
              <el-button size="small" type="warning" @click="retryAllTodayFailedTasks()">批量重试今日失败</el-button>
            </div>
            <div
              v-for="task in todayFailedTasks"
              :key="task.id"
              class="launcher-shortcut-card"
            >
              <div class="stage-title-row">
                <strong>失败任务 #{{ task.id }}</strong>
                <el-space wrap>
                  <el-button size="small" text @click="openTodayFailedTask(task)">打开详情</el-button>
                  <el-button size="small" type="warning" text @click="retryTodayFailedTask(task)">一键重试</el-button>
                  <el-button
                    v-if="task.device_id"
                    size="small"
                    type="danger"
                    text
                    @click="recoverTodayFailedTaskDevice(task)"
                  >
                    恢复设备
                  </el-button>
                </el-space>
              </div>
              <div class="meta-line">推荐动作：{{ getFailedTaskRecovery(task).detail }}</div>
              <el-button
                size="small"
                :type="getFailedTaskRecovery(task).type"
                plain
                @click="getFailedTaskRecovery(task).action()"
              >
                {{ getFailedTaskRecovery(task).label }}
              </el-button>
              <div class="meta-line">{{ admin.formatTaskTypeLabel(task.task_type) }} / {{ task.username || "-" }}</div>
              <div class="meta-line">{{ task.issue?.message || task.error_message || "暂无错误摘要" }}</div>
            </div>
          </div>
          <el-empty v-else description="今天还没有失败任务" />
        </div>
      </div>

      <div v-if="admin.preflight" class="panel dashboard-panel">
        <div class="section-head">
          <h2>系统就绪度</h2>
          <el-tag :type="admin.preflight.ready ? 'success' : 'warning'">
            {{ readinessText }}
          </el-tag>
        </div>
        <div class="section-body preflight-body">
          <div class="dashboard-metric-row">
            <div class="preflight-item">
              <span class="muted">账号</span>
              <strong>{{ admin.preflight.counts.accounts_ready }}/{{ admin.preflight.counts.accounts_total }}</strong>
            </div>
            <div class="preflight-item">
              <span class="muted">设备</span>
              <strong>{{ admin.preflight.counts.devices_idle }}/{{ admin.preflight.counts.devices_total }}</strong>
            </div>
            <div class="preflight-item">
              <span class="muted">模板</span>
              <strong>{{ admin.preflight.counts.templates_ready }}/{{ admin.preflight.counts.templates_total }}</strong>
            </div>
          </div>
          <div class="preflight-tags">
            <el-tag :type="admin.preflight.env.frontend_ready ? 'success' : 'danger'">前端构建</el-tag>
            <el-tag :type="admin.preflight.env.config_db_exists ? 'success' : 'warning'">配置数据库</el-tag>
            <el-tag :type="admin.preflight.env.adb_ready ? 'success' : 'danger'">ADB</el-tag>
            <el-tag :type="admin.preflight.env.uiautomator2_ready ? 'success' : 'danger'">uiautomator2</el-tag>
            <el-tag :type="admin.preflight.env.mumu_path_exists ? 'success' : 'warning'">MuMu 路径</el-tag>
          </div>
          <div v-if="criticalWarnings.length" class="warning-list compact-warning-list">
            <div v-for="warning in criticalWarnings" :key="warning" class="suggestion-item">{{ warning }}</div>
          </div>
        </div>
      </div>

    </div>

    <div v-if="false && showSecondaryInsights" class="dashboard-grid dashboard-grid-secondary">
      <div v-if="actionBlockers.length" class="panel dashboard-panel">
        <div class="section-head">
          <h2>可一键处理的阻塞项</h2>
          <el-tag type="danger">{{ `${actionBlockers.length} 项` }}</el-tag>
        </div>
        <div class="section-body">
          <div class="warning-list">
            <div v-for="item in actionBlockers" :key="item.key" class="suggestion-item actionable-item">
              <div class="stage-title-row">
                <strong>{{ item.title }}</strong>
                <el-tag :type="item.type">{{ item.type === "danger" ? "优先处理" : "建议处理" }}</el-tag>
              </div>
              <div class="meta-line">{{ item.detail }}</div>
              <div class="hero-actions">
                <el-button v-if="item.actionKey" size="small" type="primary" @click="runHomepageAction(item.actionKey)">
                  {{ item.actionLabel || "立即处理" }}
                </el-button>
                <el-button size="small" plain @click="openPanel(item.panel)">打开页面</el-button>
              </div>
            </div>
          </div>
        </div>
      </div>

      <div v-if="recentFailureReasons.length" class="panel dashboard-panel">
        <div class="section-head">
          <h2>最近失败环节与原因</h2>
          <el-tag type="warning">{{ `${recentFailureReasons.length} 项` }}</el-tag>
        </div>
        <div class="section-body">
          <div class="warning-list">
            <div v-for="item in recentFailureReasons" :key="item.label" class="suggestion-item">
              <strong>{{ item.count }} 次</strong> {{ item.label }}
              <el-button
                v-if="item.label.includes(' / ')"
                size="small"
                type="warning"
                text
                @click="openTaskCenterWithFilter(executionSegmentFilterValue(item.label.split(' / ')[0] || ''))"
              >
                看这类任务
              </el-button>
            </div>
          </div>
        </div>
      </div>

      <div v-if="failedStageRanking.length" class="panel dashboard-panel">
        <div class="section-head">
          <h2>主要卡住环节</h2>
          <el-tag type="warning">{{ `${failedStageRanking.length} 项` }}</el-tag>
        </div>
        <div class="section-body">
          <div class="warning-list">
            <div v-for="item in failedStageRanking" :key="item.label" class="suggestion-item">
              <strong>{{ item.count }} 次</strong> {{ item.label }}
              <el-button
                size="small"
                type="warning"
                text
                @click="openTaskCenterWithFilter(executionSegmentFilterValue(item.label))"
              >
                查看该环节
              </el-button>
            </div>
          </div>
        </div>
      </div>

      <div v-if="hasTodayFailureGroupSignals" class="panel dashboard-panel">
        <div class="section-head">
          <h2>今日失败任务分组</h2>
          <el-tag :type="todayFailureGroups.manual.length ? 'danger' : 'warning'">
            人工 {{ todayFailureGroups.manual.length }} / 自动 {{ todayFailureGroups.autoRetry.length }} / 等设备
            {{ todayFailureGroups.waitingDevice.length }}
          </el-tag>
        </div>
        <div class="section-body">
          <div class="warning-list">
            <div class="suggestion-item">
              <strong>自动重试中 {{ todayFailureGroups.autoRetry.length }} 条</strong>
              这类任务系统已经在自动恢复，优先观察，不必立刻人工接管。
              <el-button
                v-if="todayFailureGroups.autoRetry.length"
                size="small"
                type="warning"
                text
                @click="openTaskCenterWithFilter('auto_retry')"
              >
                查看这组任务
              </el-button>
            </div>
            <div class="suggestion-item">
              <strong>等待设备 {{ todayFailureGroups.waitingDevice.length }} 条</strong>
              这类任务主要受空闲设备数量影响，适合先去设备页恢复运行态。
              <el-button
                v-if="todayFailureGroups.waitingDevice.length"
                size="small"
                type="warning"
                text
                @click="openTaskCenterWithFilter('capacity')"
              >
                查看这组任务
              </el-button>
            </div>
            <div class="suggestion-item">
              <strong>需人工处理 {{ todayFailureGroups.manual.length }} 条</strong>
              这类任务更像登录、环境、设备异常或明显阻塞，建议优先查看任务详情。
              <el-button
                v-if="todayFailureGroups.manual.length"
                size="small"
                type="danger"
                text
                @click="openTaskCenterWithFilter('manual')"
              >
                去任务中心处理
              </el-button>
            </div>
          </div>
        </div>
      </div>

      <div v-if="failedAccountRanking.length" class="panel dashboard-panel">
        <div class="section-head">
          <h2>最近失败账号排行</h2>
          <el-tag type="warning">{{ `${failedAccountRanking.length} 个` }}</el-tag>
        </div>
        <div class="section-body">
          <div class="warning-list">
            <div v-for="item in failedAccountRanking" :key="item.label" class="suggestion-item">
              <strong>{{ item.count }} 次</strong> {{ item.label }}
            </div>
          </div>
        </div>
      </div>

      <div v-if="deviceAlertSummary.length" class="panel dashboard-panel">
        <div class="section-head">
          <h2>异常设备</h2>
          <el-tag type="danger">{{ `${deviceAlertSummary.length} 台` }}</el-tag>
        </div>
        <div class="section-body">
          <div class="warning-list">
            <div class="stage-title-row" style="margin-bottom: 8px">
              <span class="meta-line">这些设备当前不稳定，适合先做运行态恢复，再继续执行任务。</span>
              <el-button size="small" type="danger" @click="recoverAllAlertDevices()">批量重置异常设备</el-button>
            </div>
            <div v-for="device in deviceAlertSummary" :key="device.id" class="suggestion-item">
              <strong>{{ device.name }}</strong> 当前状态：{{ device.status }}
              <el-button size="small" text type="danger" @click="resetAlertDevice(device.id)">立即重置</el-button>
            </div>
          </div>
        </div>
      </div>
    </div>

    <div v-if="false" class="panel dashboard-panel">
      <div class="section-head">
        <h2>当前状态很平稳</h2>
        <el-tag type="success">无需排障</el-tag>
      </div>
      <div class="section-body">
        <div class="warning-list">
          <div class="suggestion-item">
            当前没有失败任务、异常设备或明显堵点。日常使用时，优先在“启动台”确认环境和 Worker，再去“任务中心”创建任务。
          </div>
          <div class="suggestion-item">
            如果今天是首次开机，先执行“一键预检并启动”；如果只是补录配置，直接去账号、设备或模板页即可。
          </div>
        </div>
        <div class="quick-entry-grid">
          <el-button type="primary" @click="openPanel('launcher')">去启动台</el-button>
          <el-button @click="openPanel('tasks')">去任务中心</el-button>
          <el-button @click="openPanel('devices')">去设备管理</el-button>
        </div>
      </div>
    </div>

    <div ref="workspacePanelRef" class="panel workspace-panel">
      <div class="workspace-head">
        <div class="workspace-nav-shell">
          <el-segmented v-model="activePanel" :options="panelOptions" />
          <div class="workspace-nav-meta">
            <strong>{{ currentPanelMeta.title }}</strong>
            <span>{{ currentPanelMeta.description }}</span>
          </div>
        </div>
      </div>

      <div v-if="activePanel === 'launcher'" class="workspace-grid">
        <div class="right-stack launcher-full-width">
          <LauncherPanel
            :status="admin.launcherStatus"
            :preflight="admin.preflight"
            :setup-env="admin.setupEnv"
            :guided-launch-state="admin.guidedLaunchState"
            :accounts="admin.accounts"
            :devices="admin.devices"
            :templates="admin.templates"
            :checking-device-ids="admin.checkingDeviceIds"
            :initializing-device-ids="admin.initializingDeviceIds"
            :converting-device-ids="admin.convertingDeviceIds"
            :assigning-index-device-ids="admin.assigningIndexDeviceIds"
            :loading="admin.launcherLoading || admin.setupLoading"
            @refresh="admin.refreshLauncherWorkspace"
            @guided-launch="admin.runGuidedLaunch"
            @start-stack="admin.startStack"
            @prepare-devices="admin.prepareLauncherDevices"
            @open-panel="openPanel"
            @import-excel="admin.importExcelToDbQuick"
            @create-default-template="admin.createDefaultTemplateQuick"
            @create-sample-task="admin.createSampleTaskQuick"
            @start-worker="admin.startWorker"
            @stop-worker="admin.stopWorker"
            @restart-worker="admin.restartWorker"
            @save-env="admin.saveSetupEnv"
            @check-device="admin.checkDevice"
            @init-device="admin.initDevice"
            @convert-device="admin.convertDeviceToMumu"
            @assign-index="admin.assignEmulatorIndex"
          />
        </div>
      </div>

      <div v-else-if="activePanel === 'tasks'" class="workspace-grid task-workspace">
        <div class="left-stack">
          <BatchTaskCreator
            :form="admin.batchTaskForm"
            :templates="admin.templates"
            :account-count="admin.accounts.length"
            :ready-template-count="admin.readyTemplateCount"
            @submit="admin.submitBatchTask"
            @submit-and-run="admin.submitBatchTaskAndRun"
          />
          <TaskCreator
            :form="admin.taskForm"
            :accounts="admin.accounts"
            :templates="admin.availableTaskTemplates"
            :selected-account="admin.selectedTaskAccount"
            :status="admin.taskFormStatus"
            :precheck-items="admin.taskPrecheckItems"
            @submit="admin.submitTask"
            @submit-and-run="admin.submitTaskAndRun"
          />
        </div>
        <div class="right-stack">
          <TaskCenter
            :accounts="admin.accounts"
            :batches="admin.taskBatches"
            :tasks="admin.tasks"
            :devices="admin.devices"
            :highlighted-task-id="admin.highlightedTaskId"
            @assign="admin.assignTask"
            @detail="admin.openTaskDetail"
            @retry="(task) => admin.runTaskAction('retry', task)"
            @cancel="(task) => admin.runTaskAction('cancel', task)"
            @command="admin.runTaskCommand"
            @batch-command="(command, tasks) => admin.runTaskBatchCommandDetailed(command, tasks)"
            @batch-assign="({ tasks, deviceId }) => admin.runTaskBatchAssignDetailed(tasks, deviceId)"
            @batch-retry="(tasks) => admin.runTaskBatchActionDetailed('retry', tasks)"
            @batch-cancel="(tasks) => admin.runTaskBatchActionDetailed('cancel', tasks)"
            @jump-panel="openPanel"
            @refresh="admin.refreshAll"
          />
        </div>
      </div>

      <div v-else-if="activePanel === 'accounts'" class="workspace-grid">
        <div class="left-stack">
          <AccountEditor
            :title="admin.accountTitle"
            :form="admin.accountForm"
            :devices="admin.devices"
            @submit="admin.submitAccount"
            @reset="admin.resetAccountForm"
          />
        </div>
        <div class="right-stack">
          <AccountTable
            :accounts="admin.accounts"
            :get-readiness="admin.getAccountReadiness"
            @edit="admin.startEditAccount"
            @remove="admin.removeAccount"
            @refresh="admin.refreshAll"
          />
        </div>
      </div>

      <div v-else-if="activePanel === 'devices'" class="workspace-grid">
        <div class="left-stack">
          <DeviceEditor
            :title="admin.deviceTitle"
            :form="admin.deviceForm"
            @submit="admin.submitDevice"
            @reset="admin.resetDeviceForm"
          />
        </div>
        <div class="right-stack">
          <DeviceTable
            :devices="admin.devices"
            :checking-device-ids="admin.checkingDeviceIds"
            :initializing-device-ids="admin.initializingDeviceIds"
            :converting-device-ids="admin.convertingDeviceIds"
            :assigning-index-device-ids="admin.assigningIndexDeviceIds"
            :repairing-device-ids="admin.repairingDeviceIds"
            @repair="admin.repairDevice"
            @check="admin.checkDevice"
            @init="admin.initDevice"
            @convert="admin.convertDeviceToMumu"
            @assign-index="admin.assignEmulatorIndex"
            @release="admin.releaseDevice"
            @reset-idle="admin.resetDeviceIdle"
            @edit="admin.startEditDevice"
            @remove="admin.removeDevice"
            @refresh="admin.refreshAll"
          />
        </div>
      </div>

      <div v-else class="workspace-grid">
        <div class="left-stack">
          <TemplateEditor
            :title="admin.templateTitle"
            :form="admin.templateForm"
            :accounts="admin.accounts"
            @submit="admin.submitTemplate"
            @reset="admin.resetTemplateForm"
          />
        </div>
        <div class="right-stack">
          <TemplateTable
            :templates="admin.templates"
            :get-readiness="admin.getTemplateReadiness"
            @edit="admin.startEditTemplate"
            @remove="admin.removeTemplate"
            @refresh="admin.refreshAll"
          />
        </div>
      </div>
    </div>

    <TaskDetailPanel
      :visible="admin.taskDetailVisible"
      :task="admin.selectedTask"
      :steps="admin.taskSteps"
      :summary="admin.taskSummary"
      :issue="admin.taskIssue"
      :diagnostics="admin.taskDiagnostics"
      :device-label="admin.deviceLabel"
      @close="admin.closeTaskDetail"
      @command="admin.runTaskCommand"
      @retry="(task) => admin.runTaskAction('retry', task)"
      @recover-device="recoverTodayFailedTaskDevice"
      @open-panel="openPanel"
    />
  </div>
</template>
