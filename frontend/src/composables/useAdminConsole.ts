import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from "vue";
import { ElMessage, ElMessageBox } from "element-plus";
import { adminApi } from "../api/admin";
import type {
  Account,
  AccountForm,
  BatchTaskForm,
  Device,
  DeviceForm,
  LauncherStatus,
  PreflightSummary,
  SetupEnvSummary,
  TaskBatch,
  TaskDetailResponse,
  TaskForm,
  TaskItem,
  TaskStep,
  TaskSummary,
  TaskTemplate,
  TemplateForm,
} from "../types";

interface ReadinessState {
  ready: boolean;
  label: string;
  type: "success" | "warning" | "danger";
  detail: string;
}

interface GuidedLaunchStep {
  key: string;
  label: string;
  status: "pending" | "running" | "success" | "error";
  detail: string;
}

interface GuidedLaunchDeviceResult {
  device_id: number;
  device_name: string;
  status: "pending" | "running" | "success" | "error";
  stage: "convert" | "assign_index" | "check" | "init" | "done";
  detail: string;
  suggestion: string;
}

const TASK_TYPE_LABELS: Record<string, string> = {
  ipo_preview: "IPO 最大申购预演",
  ipo_cancel_preview: "IPO 撤单预演",
  ipo_test_chain: "IPO 链路预演",
  collect: "采集任务",
  ipo_subscribe: "IPO 申购",
  ipo_cancel: "IPO 撤单",
};

function taskTypeRequiresTemplate(taskType: string) {
  return taskType === "collect" || taskType.startsWith("ipo_");
}

function parseIpoTasks(text: string) {
  return text
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter(Boolean)
    .map((line, index) => {
      const [stock_code, target_qty = "max"] = line.split(",").map((part) => part.trim());
      return {
        stock_code,
        target_qty,
        sort_order: index,
      };
    })
    .filter((item) => item.stock_code);
}

function canConvertLauncherDevice(device: Device) {
  return device.device_type !== "mumu" || device.mode !== "local";
}

function needsLauncherEmulatorIndex(device: Device) {
  return device.device_type === "mumu" && (device.emulator_index === null || device.emulator_index === undefined);
}

function getErrorMessage(error: unknown) {
  if (error instanceof Error && error.message) {
    return error.message;
  }
  return "操作失败，请稍后重试";
}

function isMessageBoxCancel(error: unknown) {
  return error === "cancel" || error === "close";
}

export function useAdminConsole() {
  const loading = ref(false);
  const taskDetailVisible = ref(false);
  const preflight = ref<PreflightSummary | null>(null);
  const checkingDeviceIds = ref<number[]>([]);
  const initializingDeviceIds = ref<number[]>([]);
  const convertingDeviceIds = ref<number[]>([]);
  const assigningIndexDeviceIds = ref<number[]>([]);
  const repairingDeviceIds = ref<number[]>([]);
  const launcherLoading = ref(false);
  const launcherStatus = ref<LauncherStatus | null>(null);
  const setupLoading = ref(false);
  const setupEnv = ref<SetupEnvSummary | null>(null);
  const guidedLaunchState = reactive<{
    running: boolean;
    current_step: string;
    message: string;
    error: string;
    steps: GuidedLaunchStep[];
    device_results: GuidedLaunchDeviceResult[];
  }>({
    running: false,
    current_step: "",
    message: "",
    error: "",
    steps: [],
    device_results: [],
  });
  let refreshTimer: number | null = null;

  const summary = reactive<TaskSummary>({
    success: true,
    queued: 0,
    running: 0,
    success_count: 0,
    failed_count: 0,
    cancelled_count: 0,
  });

  const accounts = ref<Account[]>([]);
  const devices = ref<Device[]>([]);
  const templates = ref<TaskTemplate[]>([]);
  const taskBatches = ref<TaskBatch[]>([]);
  const tasks = ref<TaskItem[]>([]);
  const taskSteps = ref<TaskStep[]>([]);
  const taskSummary = ref<TaskDetailResponse["summary"] | null>(null);
  const taskIssue = ref<TaskDetailResponse["issue"] | null>(null);
  const taskDiagnostics = ref<TaskDetailResponse["diagnostics"] | null>(null);
  const selectedTask = ref<TaskItem | null>(null);
  const highlightedTaskId = ref<number | null>(null);

  const editingAccountId = ref<number | null>(null);
  const editingDeviceId = ref<number | null>(null);
  const editingTemplateId = ref<number | null>(null);

  const accountForm = reactive<AccountForm>({
    username: "",
    real_name: "",
    password: "",
    device_id: null,
  });

  const deviceForm = reactive<DeviceForm>({
    name: "",
    device_type: "mumu",
    mode: "local",
    serial: "",
    emulator_index: null,
    status: "idle",
  });

  const templateForm = reactive<TemplateForm>({
    name: "",
    account_id: null,
    fetch_coupon: false,
    get_position: true,
    fetch_ipo: false,
    subscribe_ipo: false,
    cancel_ipo_codes: "",
    ipo_tasks_text: "",
    wait_seconds: 0,
  });

  const taskForm = reactive<TaskForm>({
    task_type: "collect",
    account_id: null,
    template_id: null,
    device_id: null,
    priority: 100,
  });

  const batchTaskForm = reactive<BatchTaskForm>({
    task_type: "collect",
    priority: 100,
    stock_code: "",
    target_qty_mode: "max",
    target_qty: null,
    collect_scope: "assets_positions",
  });

  const accountTitle = computed(() =>
    editingAccountId.value ? `编辑账号 #${editingAccountId.value}` : "创建账号",
  );
  const deviceTitle = computed(() =>
    editingDeviceId.value ? `编辑设备 #${editingDeviceId.value}` : "创建设备",
  );
  const templateTitle = computed(() =>
    editingTemplateId.value ? `编辑模板 #${editingTemplateId.value}` : "创建模板",
  );

  const availableTaskTemplates = computed(() =>
    templates.value.filter((item) => item.account_id === taskForm.account_id),
  );
  const selectedTaskAccount = computed(() =>
    accounts.value.find((item) => item.id === taskForm.account_id) ?? null,
  );
  const selectedTaskTemplate = computed(() =>
    templates.value.find((item) => item.id === taskForm.template_id) ?? null,
  );
  const readyTemplateCount = computed(() =>
    templates.value.filter((item) => {
      const hasActions = Boolean(
        item.fetch_coupon ||
          item.get_position ||
          item.fetch_ipo ||
          item.subscribe_ipo ||
          item.cancel_ipo_codes ||
          (item.ipo_tasks ?? []).length,
      );
      return Boolean(item.enabled) && hasActions;
    }).length,
  );
  const taskRiskSummary = computed(() => {
    const items = tasks.value;
    const activeStatuses = new Set(["queued", "assigned", "running", "saving_result", "active", "warning"]);
    const runningItems = items.filter((item) => activeStatuses.has(item.status));
    return {
      danger: runningItems.filter((item) => item.diagnostics?.overall_severity === "danger").length,
      warning: runningItems.filter((item) => item.diagnostics?.overall_severity === "warning").length,
      runningDanger: runningItems.filter((item) => item.diagnostics?.overall_severity === "danger").length,
      runningWarning: runningItems.filter((item) => item.diagnostics?.overall_severity === "warning").length,
    };
  });

  const todayExecutionSummary = computed(() => {
    const todayKey = new Date().toISOString().slice(0, 10);
    const todayTasks = tasks.value.filter((item) => {
      const timeText = item.finished_at || item.updated_at || item.created_at || "";
      return String(timeText).slice(0, 10) === todayKey;
    });

    const successCount = todayTasks.filter((item) => ["success", "done"].includes(item.status)).length;
    const failedCount = todayTasks.filter((item) => ["failed", "error"].includes(item.status)).length;
    const cancelledCount = todayTasks.filter((item) => item.status === "cancelled").length;
    const runningCount = todayTasks.filter((item) =>
      ["queued", "assigned", "running", "saving_result", "active", "warning"].includes(item.status),
    ).length;
    const finishedCount = successCount + failedCount + cancelledCount;
    const successRate = finishedCount ? Math.round((successCount / finishedCount) * 100) : 0;

    return {
      dateLabel: todayKey,
      totalCount: todayTasks.length,
      successCount,
      failedCount,
      cancelledCount,
      runningCount,
      finishedCount,
      successRate,
    };
  });

  const taskFormStatus = computed(() => {
    if (!taskForm.account_id) {
      return { level: "warning", message: "请先选择任务账号。" };
    }
    if (!taskForm.device_id) {
      return {
        level: "error",
        message: "当前账号还没有默认设备，请先在账号设置里绑定设备。",
      };
    }
    if (taskTypeRequiresTemplate(taskForm.task_type) && !taskForm.template_id) {
      return {
        level: "error",
        message: "当前任务必须绑定模板，请先为当前账号创建模板。",
      };
    }

    const templateText = selectedTaskTemplate.value ? `，模板：${selectedTaskTemplate.value.name}` : "";
    return {
      level: "success",
      message: `将由 ${deviceLabel(taskForm.device_id)} 执行${templateText}。`,
    };
  });
  const taskPrecheckItems = computed(() => {
    const selectedDevice = devices.value.find((item) => item.id === taskForm.device_id) ?? null;
    const items = [
      {
        key: "account",
        label: "账号已选择",
        passed: Boolean(taskForm.account_id),
        level: taskForm.account_id ? "success" : "error",
        detail: taskForm.account_id ? "当前任务账号已确定。" : "请先选择任务账号。",
      },
      {
        key: "device",
        label: "默认设备可用",
        passed: Boolean(taskForm.device_id),
        level: taskForm.device_id ? "success" : "error",
        detail: taskForm.device_id ? `当前设备：${deviceLabel(taskForm.device_id)}` : "当前账号还没有默认设备。",
      },
      {
        key: "template",
        label: "模板已配置",
        passed: !taskTypeRequiresTemplate(taskForm.task_type) || Boolean(taskForm.template_id),
        level: !taskTypeRequiresTemplate(taskForm.task_type) || taskForm.template_id ? "success" : "error",
        detail:
          !taskTypeRequiresTemplate(taskForm.task_type)
            ? "当前任务类型不依赖采集模板。"
            : selectedTaskTemplate.value
              ? `当前模板：${selectedTaskTemplate.value.name}`
              : "当前任务必须先绑定模板。",
      },
      {
        key: "adb",
        label: "ADB 环境",
        passed: preflight.value?.env.adb_ready !== false,
        level: preflight.value?.env.adb_ready === false ? "error" : "success",
        detail: preflight.value?.env.adb_ready === false ? "ADB 未就绪，执行链路无法正常启动。" : "ADB 已就绪。",
      },
      {
        key: "mumu",
        label: "MuMu 路径",
        passed: preflight.value?.env.mumu_path_exists !== false,
        level: preflight.value?.env.mumu_path_exists === false ? "error" : "success",
        detail:
          preflight.value?.env.mumu_path_exists === false ? "MUMU_PATH 当前不可用。" : "MuMu 路径检查通过。",
      },
      {
        key: "device_status",
        label: "设备运行状态",
        passed: !selectedDevice || selectedDevice.status === "idle",
        level: !selectedDevice ? "warning" : selectedDevice.status === "idle" ? "success" : "warning",
        detail: !selectedDevice
          ? "待选择设备后再判断。"
          : selectedDevice.status === "idle"
            ? "设备当前空闲，可直接接单。"
            : `设备当前状态为 ${selectedDevice.status}，可能需要先恢复。`,
      },
      {
        key: "worker",
        label: "Worker 状态",
        passed: Boolean(launcherStatus.value?.worker.running),
        level: launcherStatus.value?.worker.running ? "success" : "warning",
        detail: launcherStatus.value?.worker.running ? "Worker 正在运行。" : "Worker 当前未运行，创建并执行时会尝试拉起。",
      },
    ];
    return items;
  });

  function formatTaskTypeLabel(taskType: string) {
    return TASK_TYPE_LABELS[taskType] || taskType || "未知任务";
  }

  function resolveBatchTemplateType(taskType: string) {
    return taskType === "coupon_collect" || taskType.startsWith("ipo_") ? "collect" : taskType;
  }

  function buildBatchTaskPayload() {
    const taskType = String(batchTaskForm.task_type || "collect").trim() || "collect";
    const templateType = resolveBatchTemplateType(taskType);
    const params: Record<string, unknown> = {};
    let batchName = `批量任务 - ${formatTaskTypeLabel(taskType)}`;

    if (taskType === "collect") {
      const collectScopeLabelMap: Record<string, string> = {
        assets_positions: "资产与持仓",
        ipo_records: "IPO 记录",
        full: "全量采集",
      };
      params.collect_scope = batchTaskForm.collect_scope;
      batchName = `批量采集 - ${collectScopeLabelMap[batchTaskForm.collect_scope] || "资产与持仓"}`;
    } else if (taskType === "ipo_subscribe") {
      const stockCode = String(batchTaskForm.stock_code || "").trim();
      if (!stockCode) {
        throw new Error("请先填写 IPO 代码");
      }
      params.stock_code = stockCode;
      params.target_qty_mode = batchTaskForm.target_qty_mode;
      if (batchTaskForm.target_qty_mode === "fixed") {
        const targetQty = Number(batchTaskForm.target_qty || 0);
        if (!Number.isFinite(targetQty) || targetQty <= 0) {
          throw new Error("固定申购数量必须大于 0");
        }
        params.target_qty = targetQty;
        batchName = `批量申购 - ${stockCode} - ${targetQty}`;
      } else {
        params.target_qty = "max";
        batchName = `批量申购 - ${stockCode} - 最大申购`;
      }
    } else if (taskType === "ipo_cancel") {
      const stockCode = String(batchTaskForm.stock_code || "").trim();
      if (!stockCode) {
        throw new Error("请先填写撤单代码");
      }
      params.stock_code = stockCode;
      batchName = `批量撤单 - ${stockCode}`;
    } else if (taskType === "coupon_collect") {
      params.collect_scope = "coupon";
      batchName = "批量采集优惠券";
    }

    return {
      task_type: taskType,
      template_type: templateType,
      target_scope: "all_accounts",
      priority: batchTaskForm.priority,
      batch_name: batchName,
      params,
    };
  }

  function formatTaskTypeText(taskType: string) {
    const label = formatTaskTypeLabel(taskType);
    return label === taskType ? label : `${label} (${taskType})`;
  }

  function deviceLabel(deviceId: number | null) {
    if (!deviceId) {
      return "未分配";
    }
    const device = devices.value.find((item) => item.id === deviceId);
    return device ? `${device.name} (#${device.id})` : `设备 #${deviceId}`;
  }

  function getAccountReadiness(account: Account): ReadinessState {
    const templateCount = templates.value.filter((item) => item.account_id === account.id).length;
    const hasPassword = Boolean(account.has_password);
    const hasDevice = Boolean(account.device_id);

    if (hasPassword && hasDevice && templateCount > 0) {
      return {
        ready: true,
        label: "可执行",
        type: "success",
        detail: `已绑定设备，模板 ${templateCount} 个`,
      };
    }

    if (hasPassword || hasDevice || templateCount > 0) {
      const missing = [
        hasPassword ? null : "密码",
        hasDevice ? null : "设备",
        templateCount > 0 ? null : "模板",
      ].filter(Boolean);
      return {
        ready: false,
        label: "待补全",
        type: "warning",
        detail: `缺少 ${missing.join(" / ")}`,
      };
    }

    return {
      ready: false,
      label: "未配置",
      type: "danger",
      detail: "还没有完成任何可执行配置",
    };
  }

  function getTemplateReadiness(template: TaskTemplate): ReadinessState {
    const account = accounts.value.find((item) => item.id === template.account_id) ?? null;
    const hasDevice = Boolean(account?.device_id);
    const hasActions =
      Boolean(template.fetch_coupon) ||
      Boolean(template.get_position) ||
      Boolean(template.fetch_ipo) ||
      Boolean(template.subscribe_ipo) ||
      Boolean(template.cancel_ipo_codes) ||
      (template.ipo_tasks?.length ?? 0) > 0;

    if (account && hasDevice && hasActions) {
      return {
        ready: true,
        label: "可执行",
        type: "success",
        detail: `账号 ${account.username} 已绑定设备`,
      };
    }

    const missing = [
      account ? null : "账号",
      hasDevice ? null : "账号设备",
      hasActions ? null : "执行动作",
    ].filter(Boolean);

    return {
      ready: false,
      label: missing.length > 1 ? "待补全" : "待检查",
      type: missing.length > 1 ? "warning" : "danger",
      detail: `缺少 ${missing.join(" / ")}`,
    };
  }

  function resetAccountForm() {
    editingAccountId.value = null;
    accountForm.username = "";
    accountForm.real_name = "";
    accountForm.password = "";
    accountForm.device_id = null;
  }

  function resetDeviceForm() {
    editingDeviceId.value = null;
    deviceForm.name = "";
    deviceForm.device_type = "mumu";
    deviceForm.mode = "local";
    deviceForm.serial = "";
    deviceForm.emulator_index = null;
    deviceForm.status = "idle";
  }

  function resetTemplateForm() {
    editingTemplateId.value = null;
    templateForm.name = "";
    templateForm.account_id = accounts.value[0]?.id ?? null;
    templateForm.fetch_coupon = false;
    templateForm.get_position = true;
    templateForm.fetch_ipo = false;
    templateForm.subscribe_ipo = false;
    templateForm.cancel_ipo_codes = "";
    templateForm.ipo_tasks_text = "";
    templateForm.wait_seconds = 0;
  }

  function setGuidedLaunchSteps() {
    guidedLaunchState.steps = [
      { key: "refresh", label: "刷新当前状态", status: "pending", detail: "读取预检、设备和运行时信息" },
      { key: "prepare", label: "准备设备", status: "pending", detail: "补序号、检查设备、初始化运行环境" },
      { key: "stack", label: "启动服务栈", status: "pending", detail: "拉起后台服务和任务消费链路" },
      { key: "finish", label: "完成校验", status: "pending", detail: "刷新状态并确认系统是否可继续使用" },
    ];
    guidedLaunchState.device_results = [];
  }

  function updateGuidedLaunchStep(
    key: string,
    status: GuidedLaunchStep["status"],
    detail?: string,
  ) {
    const item = guidedLaunchState.steps.find((step) => step.key === key);
    if (!item) {
      return;
    }
    item.status = status;
    if (detail) {
      item.detail = detail;
    }
    guidedLaunchState.current_step = key;
  }

  function getGuidedLaunchSuggestion(stage: GuidedLaunchDeviceResult["stage"], status: GuidedLaunchDeviceResult["status"]) {
    if (status === "success") {
      return "设备已通过当前阶段，可继续自动执行。";
    }
    if (stage === "convert") {
      return "建议检查设备类型和运行模式，确认是否应切换为 MuMu 本地设备。";
    }
    if (stage === "assign_index") {
      return "建议确认 MuMu 多开序号是否可分配，必要时手动补序号。";
    }
    if (stage === "check") {
      return "建议先看 ADB、MuMu 路径和模拟器是否真正启动。";
    }
    if (stage === "init") {
      return "建议重试初始化，并重点检查 uiautomator2 安装和设备连接。";
    }
    return "建议先检查设备基础环境后再重试。";
  }

  function ensureGuidedLaunchDeviceResult(device: Device) {
    let item = guidedLaunchState.device_results.find((result) => result.device_id === device.id);
    if (!item) {
      item = {
        device_id: device.id,
        device_name: device.name,
        status: "pending",
        stage: "check",
        detail: "等待处理",
        suggestion: "等待一键启动执行到设备准备阶段。",
      };
      guidedLaunchState.device_results.push(item);
    }
    return item;
  }

  function updateGuidedLaunchDeviceResult(
    device: Device,
    stage: GuidedLaunchDeviceResult["stage"],
    status: GuidedLaunchDeviceResult["status"],
    detail: string,
  ) {
    const item = ensureGuidedLaunchDeviceResult(device);
    item.stage = stage;
    item.status = status;
    item.detail = detail;
    item.suggestion = getGuidedLaunchSuggestion(stage, status);
  }

  function getGuidedLaunchResultSummary() {
    const totalCount = guidedLaunchState.device_results.length;
    const preparedCount = guidedLaunchState.device_results.filter((item) => item.status === "success").length;
    const failedCount = guidedLaunchState.device_results.filter((item) => item.status === "error").length;
    return {
      totalCount,
      preparedCount,
      failedCount,
    };
  }

  async function prepareDevicesForGuidedLaunch() {
    const deviceIds = devices.value.map((item) => item.id);
    let preparedCount = 0;
    let failedCount = 0;

    for (const deviceId of deviceIds) {
      let current = devices.value.find((item) => item.id === deviceId);
      if (!current) {
        continue;
      }

      try {
        updateGuidedLaunchStep("prepare", "running", `正在处理设备 ${current.name} (#${current.id})`);
        updateGuidedLaunchDeviceResult(current, "check", "running", "开始准备该设备");

        if (canConvertLauncherDevice(current)) {
          updateGuidedLaunchDeviceResult(current, "convert", "running", "正在切换为 MuMu 本地设备");
          const response = await adminApi.convertDeviceToMumu(current.id);
          if (!response.result?.ok) {
            throw new Error(`切换失败：${response.error || "未知错误"}`);
          }
          current = {
            ...current,
            device_type: "mumu",
            mode: "local",
            emulator_index: response.result.emulator_index,
          };
          updateGuidedLaunchDeviceResult(current, "convert", "success", `已切换，序号 #${response.result.emulator_index}`);
        }

        if (needsLauncherEmulatorIndex(current)) {
          updateGuidedLaunchDeviceResult(current, "assign_index", "running", "正在分配 MuMu 序号");
          const response = await adminApi.assignEmulatorIndex(current.id);
          if (!response.result?.ok) {
            throw new Error(`分配失败：${response.error || "未知错误"}`);
          }
          current = {
            ...current,
            emulator_index: response.result.emulator_index,
          };
          updateGuidedLaunchDeviceResult(current, "assign_index", "success", `已分配序号 #${response.result.emulator_index}`);
        }

        updateGuidedLaunchDeviceResult(current, "check", "running", "正在检查设备连通性");
        const checkResponse = await adminApi.checkDevice(current.id);
        if (!checkResponse.result?.ok) {
          throw new Error(`检查失败：${checkResponse.result?.message || checkResponse.error || "未知错误"}`);
        }
        updateGuidedLaunchDeviceResult(current, "check", "success", "设备检查通过");

        updateGuidedLaunchDeviceResult(current, "init", "running", "正在初始化运行环境");
        const initResponse = await adminApi.initDevice(current.id);
        if (!initResponse.result?.ok) {
          throw new Error(`初始化失败：${initResponse.result?.message || initResponse.error || "未知错误"}`);
        }

        updateGuidedLaunchDeviceResult(current, "done", "success", "设备准备完成");
        preparedCount += 1;
      } catch (error) {
        failedCount += 1;
        const message = getErrorMessage(error);
        const latest = ensureGuidedLaunchDeviceResult(current);
        updateGuidedLaunchDeviceResult(current, latest.stage, "error", message);
      }
    }

    return {
      preparedCount,
      failedCount,
      totalCount: deviceIds.length,
    };
  }

  async function refreshAll() {
    loading.value = true;
    try {
      const [preflightRes, summaryRes, accountsRes, devicesRes, templatesRes, batchesRes, tasksRes, launcherRes, setupEnvRes] =
        await Promise.all([
          adminApi.getPreflight(),
          adminApi.getSummary(),
          adminApi.getAccounts(),
          adminApi.getDevices(),
          adminApi.getTemplates(),
          adminApi.getTaskBatches(),
          adminApi.getTasks(),
          adminApi.getLauncherStatus(),
          adminApi.getSetupEnv(),
        ]);

      preflight.value = preflightRes;
      summary.queued = summaryRes.queued;
      summary.running = summaryRes.running;
      summary.success_count = summaryRes.success_count;
      summary.failed_count = summaryRes.failed_count;
      summary.cancelled_count = summaryRes.cancelled_count;
      accounts.value = accountsRes.items;
      devices.value = devicesRes.items;
      templates.value = templatesRes.items;
      taskBatches.value = batchesRes.items;
      tasks.value = tasksRes.items;
      launcherStatus.value = launcherRes.item;
      setupEnv.value = setupEnvRes.item;

      if (!taskForm.account_id && accounts.value[0]) {
        taskForm.account_id = accounts.value[0].id;
      }

      if (taskForm.account_id) {
        const account = accounts.value.find((item) => item.id === taskForm.account_id) ?? null;
        taskForm.device_id = account?.device_id ?? null;
        if (!availableTaskTemplates.value.some((item) => item.id === taskForm.template_id)) {
          taskForm.template_id = availableTaskTemplates.value[0]?.id ?? null;
        }
      }

      if (!templateForm.account_id && accounts.value[0]) {
        templateForm.account_id = accounts.value[0].id;
      }
    } finally {
      loading.value = false;
    }
  }

  async function refreshLauncherStatus() {
    launcherLoading.value = true;
    try {
      const response = await adminApi.getLauncherStatus();
      launcherStatus.value = response.item;
    } catch (error) {
      ElMessage.error(getErrorMessage(error));
    } finally {
      launcherLoading.value = false;
    }
  }

  async function refreshSetupEnv() {
    setupLoading.value = true;
    try {
      const response = await adminApi.getSetupEnv();
      setupEnv.value = response.item;
    } catch (error) {
      ElMessage.error(getErrorMessage(error));
    } finally {
      setupLoading.value = false;
    }
  }

  async function refreshLauncherWorkspace() {
    await Promise.all([refreshLauncherStatus(), refreshSetupEnv(), refreshAll()]);
  }

  async function saveSetupEnv(items: Record<string, string>) {
    setupLoading.value = true;
    try {
      const response = await adminApi.saveSetupEnv(items);
      setupEnv.value = response.item;
      ElMessage.success(".env 配置已保存");
      await Promise.all([refreshLauncherStatus(), refreshAll()]);
    } catch (error) {
      ElMessage.error(getErrorMessage(error));
    } finally {
      setupLoading.value = false;
    }
  }

  async function startWorker() {
    launcherLoading.value = true;
    try {
      await adminApi.startWorker();
      ElMessage.success("Worker 已启动");
      await refreshLauncherStatus();
    } catch (error) {
      ElMessage.error(getErrorMessage(error));
    } finally {
      launcherLoading.value = false;
    }
  }

  async function stopWorker() {
    launcherLoading.value = true;
    try {
      await adminApi.stopWorker();
      ElMessage.success("Worker 已停止");
      await refreshLauncherStatus();
    } catch (error) {
      ElMessage.error(getErrorMessage(error));
    } finally {
      launcherLoading.value = false;
    }
  }

  async function restartWorker() {
    launcherLoading.value = true;
    try {
      await adminApi.restartWorker();
      ElMessage.success("Worker 已重启");
      await refreshLauncherStatus();
    } catch (error) {
      ElMessage.error(getErrorMessage(error));
    } finally {
      launcherLoading.value = false;
    }
  }

  async function startStack() {
    launcherLoading.value = true;
    try {
      const response = await adminApi.startStack();
      launcherStatus.value = response.item.status;
      ElMessage.success("服务栈已就绪");
      await refreshAll();
    } catch (error) {
      ElMessage.error(getErrorMessage(error));
    } finally {
      launcherLoading.value = false;
    }
  }

  async function runGuidedLaunch() {
    if (guidedLaunchState.running || launcherLoading.value) {
      return;
    }
    launcherLoading.value = true;
    guidedLaunchState.running = true;
    guidedLaunchState.error = "";
    guidedLaunchState.message = "准备启动";
    setGuidedLaunchSteps();
    try {
      updateGuidedLaunchStep("refresh", "running");
      await refreshAll();
      updateGuidedLaunchStep("refresh", "success", "当前状态已刷新");

      updateGuidedLaunchStep("prepare", "running");
      const prepareSummary = await prepareDevicesForGuidedLaunch();
      const prepareDetail = `共处理 ${prepareSummary.totalCount} 台，成功 ${prepareSummary.preparedCount} 台，失败 ${prepareSummary.failedCount} 台`;
      updateGuidedLaunchStep(
        "prepare",
        prepareSummary.failedCount > 0 ? "error" : "success",
        prepareDetail,
      );

      if (prepareSummary.failedCount > 0) {
        throw new Error(`设备准备未全部完成。${prepareDetail}`);
      }

      updateGuidedLaunchStep("stack", "running");
      const response = await adminApi.startStack();
      launcherStatus.value = response.item.status;
      updateGuidedLaunchStep("stack", "success", "服务栈已拉起");

      updateGuidedLaunchStep("finish", "running");
      await refreshAll();
      updateGuidedLaunchStep("finish", "success", "最新状态已同步");
      guidedLaunchState.message = "一键启动完成：设备已准备，服务栈已就绪";
      ElMessage.success(guidedLaunchState.message);
    } catch (error) {
      const currentStep = guidedLaunchState.current_step || "refresh";
      updateGuidedLaunchStep(currentStep, "error", getErrorMessage(error));
      guidedLaunchState.error = getErrorMessage(error);
      guidedLaunchState.message = "一键启动失败";
      ElMessage.error(guidedLaunchState.error);
    } finally {
      guidedLaunchState.running = false;
      launcherLoading.value = false;
    }
  }

  async function prepareLauncherDevices() {
    launcherLoading.value = true;
    guidedLaunchState.running = true;
    guidedLaunchState.error = "";
    guidedLaunchState.message = "准备设备";
    setGuidedLaunchSteps();
    try {
      updateGuidedLaunchStep("refresh", "running");
      await refreshAll();
      updateGuidedLaunchStep("refresh", "success", "当前状态已刷新");

      updateGuidedLaunchStep("prepare", "running");
      const prepareSummary = await prepareDevicesForGuidedLaunch();
      const prepareDetail = `共处理 ${prepareSummary.totalCount} 台，成功 ${prepareSummary.preparedCount} 台，失败 ${prepareSummary.failedCount} 台`;
      updateGuidedLaunchStep(
        "prepare",
        prepareSummary.failedCount > 0 ? "error" : "success",
        prepareDetail,
      );

      updateGuidedLaunchStep("stack", "success", "本次仅执行设备准备，未启动服务栈");
      updateGuidedLaunchStep("finish", "running");
      await refreshLauncherWorkspace();
      updateGuidedLaunchStep("finish", "success", "设备状态已刷新");

      const summary = getGuidedLaunchResultSummary();
      if (summary.failedCount > 0) {
        guidedLaunchState.message = `设备准备完成，但有 ${summary.failedCount} 台失败`;
        ElMessage.warning(guidedLaunchState.message);
      } else {
        guidedLaunchState.message = `设备准备完成：${summary.preparedCount} 台全部成功`;
        ElMessage.success(guidedLaunchState.message);
      }
    } catch (error) {
      const currentStep = guidedLaunchState.current_step || "prepare";
      updateGuidedLaunchStep(currentStep, "error", getErrorMessage(error));
      guidedLaunchState.error = getErrorMessage(error);
      guidedLaunchState.message = "设备准备失败";
      ElMessage.error(getErrorMessage(error));
    } finally {
      guidedLaunchState.running = false;
      launcherLoading.value = false;
    }
  }

  async function createDefaultTemplateQuick() {
    const account = accounts.value.find((item) => item.device_id) ?? accounts.value[0];
    if (!account) {
      ElMessage.warning("还没有可用账号，请先创建账号。");
      return;
    }

    const existing = templates.value.find((item) => item.account_id === account.id);
    if (existing) {
      ElMessage.warning("该账号已经有模板了。");
      return;
    }

    try {
      await adminApi.createTemplate({
        name: `${account.username}-default`,
        account_id: account.id,
        fetch_coupon: 0,
        get_position: 1,
        fetch_ipo: 0,
        subscribe_ipo: 0,
        cancel_ipo_codes: "",
        ipo_tasks: [],
        config: {
          wait_seconds: 0,
        },
      });
      ElMessage.success("默认模板已创建");
      await refreshAll();
    } catch (error) {
      ElMessage.error(getErrorMessage(error));
    }
  }

  async function createSampleTaskQuick() {
    const account =
      accounts.value.find((item) => item.device_id && templates.value.some((tpl) => tpl.account_id === item.id)) ??
      accounts.value[0];
    if (!account) {
      ElMessage.warning("还没有可用账号，请先创建账号。");
      return;
    }

    const template = templates.value.find((item) => item.account_id === account.id) ?? templates.value[0];
    if (!template) {
      ElMessage.warning("还没有可用模板，请先创建模板。");
      return;
    }

    const deviceId = account.device_id ?? devices.value[0]?.id ?? null;
    if (!deviceId) {
      ElMessage.warning("还没有可用设备，请先创建设备。");
      return;
    }

    try {
      await adminApi.createTask({
        task_type: "collect",
        account_id: account.id,
        template_id: template.id,
        device_id: deviceId,
        priority: 100,
      });
      ElMessage.success("示例任务已创建");
      await refreshAll();
    } catch (error) {
      ElMessage.error(getErrorMessage(error));
    }
  }

  async function importExcelToDbQuick() {
    launcherLoading.value = true;
    try {
      const response = await adminApi.importExcelToDb();
      const item = response.item;
      ElMessage.success(
        `Excel 导入完成：账号 ${item.imported_accounts} 个，设备 ${item.imported_devices} 台，模板 ${item.imported_templates} 个`,
      );
      await refreshLauncherWorkspace();
    } catch (error) {
      ElMessage.error(getErrorMessage(error));
    } finally {
      launcherLoading.value = false;
    }
  }

  async function submitAccount() {
    try {
      const payload: Record<string, unknown> = {
        username: accountForm.username,
        real_name: accountForm.real_name,
        device_id: accountForm.device_id,
      };

      if (accountForm.password) {
        payload.password = accountForm.password;
      }

      if (editingAccountId.value) {
        await adminApi.updateAccount(editingAccountId.value, payload);
        ElMessage.success("账号已更新");
      } else {
        payload.password = accountForm.password;
        await adminApi.createAccount(payload);
        ElMessage.success("账号已创建");
      }

      resetAccountForm();
      await refreshAll();
    } catch (error) {
      ElMessage.error(getErrorMessage(error));
    }
  }

  async function submitDevice() {
    try {
      const payload = {
        name: deviceForm.name,
        device_type: deviceForm.device_type,
        mode: deviceForm.mode,
        serial: deviceForm.serial,
        emulator_index: deviceForm.emulator_index,
        status: deviceForm.status,
      };

      if (editingDeviceId.value) {
        await adminApi.updateDevice(editingDeviceId.value, payload);
        ElMessage.success("设备已更新");
      } else {
        await adminApi.createDevice(payload);
        ElMessage.success("设备已创建");
      }

      resetDeviceForm();
      await refreshAll();
    } catch (error) {
      ElMessage.error(getErrorMessage(error));
    }
  }

  async function checkDevice(device: Device) {
    if (checkingDeviceIds.value.includes(device.id)) {
      return;
    }

    checkingDeviceIds.value = [...checkingDeviceIds.value, device.id];
    try {
      const response = await adminApi.checkDevice(device.id);
      if (response.result?.ok) {
        ElMessage.success(
          `${device.name} 检查通过${response.result.product_name ? `：${response.result.product_name}` : ""}`,
        );
      } else {
        ElMessage.warning(`${device.name} 检查失败：${response.result?.message || response.error || "未知错误"}`);
      }
      await refreshAll();
    } catch (error) {
      ElMessage.error(getErrorMessage(error));
    } finally {
      checkingDeviceIds.value = checkingDeviceIds.value.filter((item) => item !== device.id);
    }
  }

  async function initDevice(device: Device) {
    if (initializingDeviceIds.value.includes(device.id)) {
      return;
    }

    initializingDeviceIds.value = [...initializingDeviceIds.value, device.id];
    try {
      const response = await adminApi.initDevice(device.id);
      if (response.result?.ok) {
        ElMessage.success(`${device.name} 初始化完成`);
      } else {
        ElMessage.warning(`${device.name} 初始化失败：${response.result?.message || response.error || "未知错误"}`);
      }
      await refreshAll();
    } catch (error) {
      ElMessage.error(getErrorMessage(error));
    } finally {
      initializingDeviceIds.value = initializingDeviceIds.value.filter((item) => item !== device.id);
    }
  }

  async function convertDeviceToMumu(device: Device) {
    if (convertingDeviceIds.value.includes(device.id)) {
      return;
    }

    convertingDeviceIds.value = [...convertingDeviceIds.value, device.id];
    try {
      const response = await adminApi.convertDeviceToMumu(device.id);
      if (response.result?.ok) {
        ElMessage.success(`${device.name} 已切换为 MuMu 本地设备，序号 #${response.result.emulator_index}`);
      } else {
        ElMessage.warning(`${device.name} 切换失败：${response.error || "未知错误"}`);
      }
      await refreshAll();
    } catch (error) {
      ElMessage.error(getErrorMessage(error));
    } finally {
      convertingDeviceIds.value = convertingDeviceIds.value.filter((item) => item !== device.id);
    }
  }

  async function assignEmulatorIndex(device: Device) {
    if (assigningIndexDeviceIds.value.includes(device.id)) {
      return;
    }

    assigningIndexDeviceIds.value = [...assigningIndexDeviceIds.value, device.id];
    try {
      const response = await adminApi.assignEmulatorIndex(device.id);
      if (response.result?.ok) {
        ElMessage.success(`${device.name} 已分配 MuMu 序号 #${response.result.emulator_index}`);
      } else {
        ElMessage.warning(`${device.name} 分配序号失败：${response.error || "未知错误"}`);
      }
      await refreshAll();
    } catch (error) {
      ElMessage.error(getErrorMessage(error));
    } finally {
      assigningIndexDeviceIds.value = assigningIndexDeviceIds.value.filter((item) => item !== device.id);
    }
  }

  async function releaseDevice(device: Device) {
    try {
      await ElMessageBox.confirm(
        `确认释放设备 ${device.name} (#${device.id}) 的当前占用吗？这适合处理 MuMu 卡死或残留占用。`,
        "释放设备占用",
        {
          confirmButtonText: "确认释放",
          cancelButtonText: "取消",
          type: "warning",
        },
      );
      const response = await adminApi.releaseDevice(device.id, true);
      ElMessage.success(
        response.result?.auto_requeued && response.result?.requeued_task_id
          ? `${device.name} 已释放，占用任务 #${response.result.previous_task_id} 已自动回队`
          : response.result?.previous_task_id
            ? `${device.name} 已释放，占用任务 #${response.result.previous_task_id}`
            : `${device.name} 已释放占用`,
      );
      await refreshAll();
    } catch (error) {
      if (!isMessageBoxCancel(error)) {
        ElMessage.error(getErrorMessage(error));
      }
    }
  }

  async function resetDeviceIdle(device: Device) {
    try {
      await ElMessageBox.confirm(
        `确认将设备 ${device.name} (#${device.id}) 强制重置为空闲吗？这通常用于处理 error/offline/busy 残留状态。`,
        "重置设备为空闲",
        {
          confirmButtonText: "确认重置",
          cancelButtonText: "取消",
          type: "warning",
        },
      );
      const response = await adminApi.resetDeviceIdle(device.id, true);
      ElMessage.success(
        response.result?.auto_requeued && response.result?.requeued_task_id
          ? `${device.name} 已重置为空闲，任务 #${response.result.previous_task_id} 已自动回队`
          : response.result?.previous_task_id
            ? `${device.name} 已重置为空闲，原占用任务 #${response.result.previous_task_id}`
            : `${device.name} 已重置为空闲`,
      );
      await refreshAll();
    } catch (error) {
      if (!isMessageBoxCancel(error)) {
        ElMessage.error(getErrorMessage(error));
      }
    }
  }

  async function resetDevicesIdle(devicesToReset: Device[]) {
    if (!devicesToReset.length) {
      ElMessage.warning("没有可重置的异常设备");
      return;
    }
    try {
      await ElMessageBox.confirm(
        `确认批量重置 ${devicesToReset.length} 台异常设备为空闲吗？这适合处理 MuMu 残留 busy/offline/error 状态。`,
        "批量重置异常设备",
        {
          confirmButtonText: "确认批量重置",
          cancelButtonText: "取消",
          type: "warning",
        },
      );
      const results = await Promise.allSettled(devicesToReset.map((device) => adminApi.resetDeviceIdle(device.id, true)));
      const succeeded = results.filter((item) => item.status === "fulfilled").length;
      const failed = results.length - succeeded;
      if (failed === 0) {
        ElMessage.success(`批量重置完成，共 ${succeeded} 台设备已恢复为空闲`);
      } else {
        ElMessage.warning(`批量重置完成，成功 ${succeeded} 台，失败 ${failed} 台`);
      }
      await refreshAll();
    } catch (error) {
      if (!isMessageBoxCancel(error)) {
        ElMessage.error(getErrorMessage(error));
      }
    }
  }

  async function repairDevice(device: Device) {
    if (repairingDeviceIds.value.includes(device.id)) {
      return;
    }

    repairingDeviceIds.value = [...repairingDeviceIds.value, device.id];
    try {
      await ElMessageBox.confirm(
        `确认对设备 ${device.name} (#${device.id}) 执行一键修复吗？系统会按需尝试重置状态、补 MuMu 序号、检查连接并初始化运行环境。`,
        "一键修复设备",
        {
          confirmButtonText: "开始修复",
          cancelButtonText: "取消",
          type: "warning",
        },
      );

      let currentDevice = device;
      const steps: string[] = [];

      if (currentDevice.current_task_id || ["error", "offline", "busy"].includes(currentDevice.status)) {
        await adminApi.resetDeviceIdle(currentDevice.id);
        steps.push("重置为空闲");
        currentDevice = { ...currentDevice, current_task_id: null, status: "idle" };
      }

      if (canConvertLauncherDevice(currentDevice)) {
        const convertResponse = await adminApi.convertDeviceToMumu(currentDevice.id);
        if (!convertResponse.result?.ok) {
          throw new Error(convertResponse.error || convertResponse.result?.message || "切换 MuMu 失败");
        }
        steps.push("切换 MuMu");
        currentDevice = {
          ...currentDevice,
          device_type: "mumu",
          mode: "local",
          emulator_index: convertResponse.result.emulator_index,
        };
      }

      if (needsLauncherEmulatorIndex(currentDevice)) {
        const assignResponse = await adminApi.assignEmulatorIndex(currentDevice.id);
        if (!assignResponse.result?.ok) {
          throw new Error(assignResponse.error || assignResponse.result?.message || "分配 MuMu 序号失败");
        }
        steps.push("补序号");
        currentDevice = {
          ...currentDevice,
          emulator_index: assignResponse.result.emulator_index,
        };
      }

      const checkResponse = await adminApi.checkDevice(currentDevice.id);
      if (!checkResponse.result?.ok) {
        throw new Error(checkResponse.result?.message || checkResponse.error || "设备检查失败");
      }
      steps.push("设备检查");

      const initResponse = await adminApi.initDevice(currentDevice.id);
      if (!initResponse.result?.ok) {
        throw new Error(initResponse.result?.message || initResponse.error || "设备初始化失败");
      }
      steps.push("设备初始化");

      await refreshAll();
      ElMessage.success(`${device.name} 一键修复完成：${steps.join(" / ")}`);
    } catch (error) {
      if (!isMessageBoxCancel(error)) {
        ElMessage.error(getErrorMessage(error));
      }
    } finally {
      repairingDeviceIds.value = repairingDeviceIds.value.filter((item) => item !== device.id);
    }
  }

  async function submitTemplate() {
    try {
      const payload = {
        name: templateForm.name,
        account_id: templateForm.account_id,
        fetch_coupon: templateForm.fetch_coupon ? 1 : 0,
        get_position: templateForm.get_position ? 1 : 0,
        fetch_ipo: templateForm.fetch_ipo ? 1 : 0,
        subscribe_ipo: templateForm.subscribe_ipo ? 1 : 0,
        cancel_ipo_codes: templateForm.cancel_ipo_codes,
        ipo_tasks: parseIpoTasks(templateForm.ipo_tasks_text),
        config: {
          wait_seconds: templateForm.wait_seconds ?? 0,
        },
      };

      if (editingTemplateId.value) {
        await adminApi.updateTemplate(editingTemplateId.value, payload);
        ElMessage.success("模板已更新");
      } else {
        await adminApi.createTemplate(payload);
        ElMessage.success("模板已创建");
      }

      resetTemplateForm();
      await refreshAll();
    } catch (error) {
      ElMessage.error(getErrorMessage(error));
    }
  }

  async function ensureTaskSubmissionReady(runNow: boolean) {
    const blockers: string[] = [];
    const warnings: string[] = [];
    const selectedDevice = devices.value.find((item) => item.id === taskForm.device_id) ?? null;

    if (!taskForm.account_id) blockers.push("请先选择任务账号。");
    if (!taskForm.device_id) blockers.push("当前账号还没有默认设备，请先绑定设备。");
    if (taskTypeRequiresTemplate(taskForm.task_type) && !taskForm.template_id) {
      blockers.push("当前任务必须绑定模板，请先为当前账号配置模板。");
    }
    if (preflight.value?.env.adb_ready === false) blockers.push("ADB 当前未就绪。");
    if (preflight.value?.env.mumu_path_exists === false) blockers.push("MuMu 路径当前未就绪。");

    if (selectedDevice && selectedDevice.status !== "idle") {
      warnings.push(`当前设备状态为 ${selectedDevice.status}，任务可能先排队或直接失败。`);
    }
    if ((preflight.value?.counts.devices_idle || 0) === 0) {
      warnings.push("当前没有空闲设备，任务大概率会先进入等待。");
    }
    if (runNow && !launcherStatus.value?.worker.running) {
      warnings.push("当前 Worker 尚未运行，虽然会尝试自动拉起，但建议关注启动结果。");
    }

    if (blockers.length) {
      await ElMessageBox.alert(blockers.join("\n"), "执行前预检未通过", {
        confirmButtonText: "知道了",
        type: "error",
      });
      return false;
    }

    if (warnings.length) {
      await ElMessageBox.confirm(warnings.join("\n"), "执行前预检提醒", {
        confirmButtonText: runNow ? "继续创建并执行" : "继续创建",
        cancelButtonText: "取消",
        type: "warning",
      });
    }

    return true;
  }

  async function submitTask() {
    try {
      if (!(await ensureTaskSubmissionReady(false))) {
        return;
      }

      const selectedTemplate = templates.value.find((item) => item.id === taskForm.template_id) ?? null;
      const response = await adminApi.createTaskBatch({
        task_type: taskForm.task_type,
        template_type: selectedTemplate?.template_type || taskForm.task_type,
        account_id: taskForm.account_id,
        account_ids: taskForm.account_id ? [taskForm.account_id] : [],
        target_scope: "single_account",
        template_id: taskForm.template_id,
        device_id: taskForm.device_id,
        priority: taskForm.priority,
        batch_name: `单账户任务 - ${formatTaskTypeLabel(taskForm.task_type)}`,
        params: {},
      });
      ElMessage.success(`任务已创建：${formatTaskTypeLabel(taskForm.task_type)}`);
      const firstTask = response.tasks[0];
      if (firstTask) {
        await refreshTasksAndOpenDetail(firstTask.id);
      } else {
        await refreshAll();
      }
    } catch (error) {
      if (!isMessageBoxCancel(error)) {
        ElMessage.error(getErrorMessage(error));
      }
    }
  }

  async function submitTaskAndRun() {
    try {
      if (!(await ensureTaskSubmissionReady(true))) {
        return;
      }

      const selectedTemplate = templates.value.find((item) => item.id === taskForm.template_id) ?? null;
      const response = await adminApi.createTaskBatchAndStart({
        task_type: taskForm.task_type,
        template_type: selectedTemplate?.template_type || taskForm.task_type,
        account_id: taskForm.account_id,
        account_ids: taskForm.account_id ? [taskForm.account_id] : [],
        target_scope: "single_account",
        template_id: taskForm.template_id,
        device_id: taskForm.device_id,
        priority: taskForm.priority,
        batch_name: `单账户任务 - ${formatTaskTypeLabel(taskForm.task_type)}`,
        params: {},
      });
      launcherStatus.value = response.status;
      ElMessage.success(`任务已创建并开始排队执行：${formatTaskTypeLabel(taskForm.task_type)}`);
      const firstTask = response.tasks[0];
      if (firstTask) {
        await refreshTasksAndOpenDetail(firstTask.id);
      } else {
        await refreshAll();
      }
    } catch (error) {
      if (!isMessageBoxCancel(error)) {
        ElMessage.error(getErrorMessage(error));
      }
    }
  }

  async function submitBatchTask() {
    try {
      const batchPayload = buildBatchTaskPayload();
      const matchedTemplates = templates.value.filter(
        (item) =>
          Boolean(item.enabled) &&
          String(item.template_type || item.task_type || "") === batchPayload.template_type,
      );
      if (!accounts.value.length) {
        await ElMessageBox.alert("当前还没有可用账号。", "无法创建批量任务", {
          confirmButtonText: "知道了",
          type: "error",
        });
        return;
      }
      if (!matchedTemplates.length) {
        await ElMessageBox.alert("当前没有找到对应类型的账号模板，批量任务暂时无法展开。", "无法创建批量任务", {
          confirmButtonText: "知道了",
          type: "error",
        });
        return;
      }
      const response = await adminApi.createTaskBatch(batchPayload);
      const skipped = (response as { skipped_account_ids?: number[] }).skipped_account_ids || [];
      if (skipped.length) {
        const skippedLabels = accounts.value
          .filter((item) => skipped.includes(item.id))
          .map((item) => item.real_name || item.username)
          .slice(0, 6);
        ElMessage.warning(
          `批次已创建，跳过 ${skipped.length} 个账号${skippedLabels.length ? `：${skippedLabels.join("、")}` : ""}`,
        );
      } else {
        ElMessage.success(`批次已创建：${batchPayload.batch_name}`);
      }
      const firstTask = response.tasks[0];
      if (firstTask) {
        await refreshTasksAndOpenDetail(firstTask.id);
      } else {
        await refreshAll();
      }
    } catch (error) {
      if (!isMessageBoxCancel(error)) {
        ElMessage.error(getErrorMessage(error));
      }
    }
  }

  async function submitBatchTaskAndRun() {
    try {
      const batchPayload = buildBatchTaskPayload();
      const matchedTemplates = templates.value.filter(
        (item) =>
          Boolean(item.enabled) &&
          String(item.template_type || item.task_type || "") === batchPayload.template_type,
      );
      if (!accounts.value.length) {
        await ElMessageBox.alert("当前还没有可用账号。", "无法创建批量任务", {
          confirmButtonText: "知道了",
          type: "error",
        });
        return;
      }
      if (!matchedTemplates.length) {
        await ElMessageBox.alert("当前没有找到对应类型的账号模板，批量任务暂时无法展开。", "无法创建批量任务", {
          confirmButtonText: "知道了",
          type: "error",
        });
        return;
      }
      const response = await adminApi.createTaskBatchAndStart(batchPayload);
      launcherStatus.value = response.status;
      const skipped = response.skipped_account_ids || [];
      if (skipped.length) {
        const skippedLabels = accounts.value
          .filter((item) => skipped.includes(item.id))
          .map((item) => item.real_name || item.username)
          .slice(0, 6);
        ElMessage.warning(
          `批次已创建并启动，跳过 ${skipped.length} 个账号${skippedLabels.length ? `：${skippedLabels.join("、")}` : ""}`,
        );
      } else {
        ElMessage.success(`批次已创建并启动：${batchPayload.batch_name}`);
      }
      const firstTask = response.tasks[0];
      if (firstTask) {
        await refreshTasksAndOpenDetail(firstTask.id);
      } else {
        await refreshAll();
      }
    } catch (error) {
      if (!isMessageBoxCancel(error)) {
        ElMessage.error(getErrorMessage(error));
      }
    }
  }

  function startEditAccount(account: Account) {
    editingAccountId.value = account.id;
    accountForm.username = account.username;
    accountForm.real_name = account.real_name ?? "";
    accountForm.password = "";
    accountForm.device_id = account.device_id;
  }

  function startEditDevice(device: Device) {
    editingDeviceId.value = device.id;
    deviceForm.name = device.name;
    deviceForm.device_type = device.device_type;
    deviceForm.mode = device.mode;
    deviceForm.serial = device.serial ?? "";
    deviceForm.emulator_index = device.emulator_index;
    deviceForm.status = device.status;
  }

  function startEditTemplate(template: TaskTemplate) {
    editingTemplateId.value = template.id;
    templateForm.name = template.name;
    templateForm.account_id = template.account_id;
    templateForm.fetch_coupon = Boolean(template.fetch_coupon);
    templateForm.get_position = Boolean(template.get_position);
    templateForm.fetch_ipo = Boolean(template.fetch_ipo);
    templateForm.subscribe_ipo = Boolean(template.subscribe_ipo);
    templateForm.cancel_ipo_codes = template.cancel_ipo_codes ?? "";
    templateForm.ipo_tasks_text = (template.ipo_tasks ?? [])
      .map((item) => `${item.stock_code},${item.target_qty}`)
      .join("\n");
    templateForm.wait_seconds =
      template.config?.wait_seconds === null || template.config?.wait_seconds === undefined
        ? 0
        : Number(template.config.wait_seconds);
  }

  async function removeAccount(id: number) {
    try {
      await ElMessageBox.confirm(`确认删除账号 #${id} 吗？`, "删除确认", { type: "warning" });
      await adminApi.deleteAccount(id);
      if (editingAccountId.value === id) {
        resetAccountForm();
      }
      ElMessage.success("账号已删除");
      await refreshAll();
    } catch (error) {
      if (!isMessageBoxCancel(error)) {
        ElMessage.error(getErrorMessage(error));
      }
    }
  }

  async function removeDevice(id: number) {
    try {
      await ElMessageBox.confirm(`确认删除设备 #${id} 吗？`, "删除确认", { type: "warning" });
      await adminApi.deleteDevice(id);
      if (editingDeviceId.value === id) {
        resetDeviceForm();
      }
      ElMessage.success("设备已删除");
      await refreshAll();
    } catch (error) {
      if (!isMessageBoxCancel(error)) {
        ElMessage.error(getErrorMessage(error));
      }
    }
  }

  async function removeTemplate(id: number) {
    try {
      await ElMessageBox.confirm(`确认删除模板 #${id} 吗？`, "删除确认", { type: "warning" });
      await adminApi.deleteTemplate(id);
      if (editingTemplateId.value === id) {
        resetTemplateForm();
      }
      ElMessage.success("模板已删除");
      await refreshAll();
    } catch (error) {
      if (!isMessageBoxCancel(error)) {
        ElMessage.error(getErrorMessage(error));
      }
    }
  }

  async function openTaskDetail(task: TaskItem) {
    try {
      const response: TaskDetailResponse = await adminApi.getTaskDetail(task.id);
      selectedTask.value = response.item;
      highlightedTaskId.value = response.item.id;
      taskSteps.value = response.steps;
      taskSummary.value = response.summary;
      taskIssue.value = response.issue;
      taskDiagnostics.value = response.diagnostics;
      taskDetailVisible.value = true;
    } catch (error) {
      ElMessage.error(getErrorMessage(error));
    }
  }

  function closeTaskDetail() {
    taskDetailVisible.value = false;
  }

  async function refreshTasksAndOpenDetail(taskId: number) {
    await refreshAll();
    const latestTask = tasks.value.find((item) => item.id === taskId);
    if (latestTask) {
      await openTaskDetail(latestTask);
    }
  }

  async function runTaskAction(action: "retry" | "cancel", task: TaskItem) {
    try {
      if (action === "retry") {
        await adminApi.retryTask(task.id);
        ElMessage.success(`任务 #${task.id} 已重试`);
      } else {
        await adminApi.cancelTask(task.id);
        ElMessage.success(`任务 #${task.id} 已取消`);
      }
      await refreshTasksAndOpenDetail(task.id);
    } catch (error) {
      ElMessage.error(getErrorMessage(error));
    }
  }

  async function runTaskCommand(
    command: "start" | "saving_result" | "finish_success" | "finish_failed",
    task: TaskItem,
  ) {
    try {
      const labels: Record<string, string> = {
        start: "开始执行",
        saving_result: "进入结果回写",
        finish_success: "标记成功",
        finish_failed: "标记失败",
      };
      const confirmMessages: Record<string, string> = {
        start: `确认将任务 #${task.id} 推进到“执行中”吗？`,
        saving_result: `确认将任务 #${task.id} 推进到“回写结果”吗？`,
        finish_success: `确认将任务 #${task.id} 直接标记为成功吗？`,
        finish_failed: `确认将任务 #${task.id} 标记为失败吗？`,
      };

      let payload: { result?: Record<string, unknown>; error_message?: string } | undefined;
      if (command === "finish_failed") {
        const { value } = await ElMessageBox.prompt(
          "请输入失败原因，这会写入任务错误信息，便于后续排障。",
          "标记任务失败",
          {
            confirmButtonText: "确认失败",
            cancelButtonText: "取消",
            inputPlaceholder: "例如：页面元素缺失 / 登录超时 / 人工终止",
            inputValue: task.error_message || "",
          },
        );
        payload = { error_message: String(value || "").trim() || "由后台手动标记为失败" };
      } else {
        await ElMessageBox.confirm(confirmMessages[command], labels[command], {
          confirmButtonText: "继续",
          cancelButtonText: "取消",
          type: command === "finish_success" ? "success" : "warning",
        });
        if (command === "saving_result" || command === "finish_success") {
          payload = { result: task.result_json || {} };
        }
      }

      await adminApi.taskCommand(task.id, command, payload);
      const resultLabels: Record<string, string> = {
        start: "已开始执行",
        saving_result: "已进入结果回写",
        finish_success: "已标记成功",
        finish_failed: "已标记失败",
      };
      ElMessage.success(`任务 #${task.id} ${resultLabels[command]}`);
      await refreshTasksAndOpenDetail(task.id);
    } catch (error) {
      if (!isMessageBoxCancel(error)) {
        ElMessage.error(getErrorMessage(error));
      }
    }
  }

  async function assignTask(task: TaskItem) {
    try {
      await adminApi.assignTask(task.id, task.device_id ?? null);
      ElMessage.success(`任务 #${task.id} 已指派`);
      await refreshTasksAndOpenDetail(task.id);
    } catch (error) {
      ElMessage.error(getErrorMessage(error));
    }
  }

  async function runTaskBatchActionDetailed(action: "retry" | "cancel", selectedTasks: TaskItem[]) {
    const taskIds = selectedTasks.map((task) => task.id);
    const actionLabel = action === "retry" ? "重试" : "取消";

    if (!taskIds.length) {
      ElMessage.warning(`没有可批量${actionLabel}的任务`);
      return;
    }

    try {
      const result = await adminApi.batchTaskAction(action, taskIds);
      const succeeded = result.succeeded.length;
      const failed = result.failed.length;

      if (failed === 0) {
        ElMessage.success(`批量${actionLabel}成功，共 ${succeeded} 个任务`);
      } else {
        const lines = [
          `批量${actionLabel}完成`,
          `成功：${succeeded}`,
          `失败：${failed}`,
          "",
          "失败详情：",
          ...result.failed.map((item) => `- 任务 #${item.task_id}: ${item.error}`),
        ];
        await ElMessageBox.alert(lines.join("\n"), `批量${actionLabel}结果`, {
          confirmButtonText: "知道了",
        });
      }
      await refreshAll();
    } catch (error) {
      ElMessage.error(getErrorMessage(error));
    }
  }

  async function runTaskBatchCommandDetailed(
    command: "start" | "saving_result" | "finish_success" | "finish_failed",
    selectedTasks: TaskItem[],
  ) {
    const taskIds = selectedTasks.map((task) => task.id);
    const labels: Record<string, string> = {
      start: "开始执行",
      saving_result: "回写结果",
      finish_success: "标记成功",
      finish_failed: "标记失败",
    };

    if (!taskIds.length) {
      ElMessage.warning(`没有可批量${labels[command]}的任务`);
      return;
    }

    try {
      let errorMessage: string | undefined;
      if (command === "finish_failed") {
        const { value } = await ElMessageBox.prompt(
          `请为这 ${taskIds.length} 个任务输入统一失败原因，便于后续排障。`,
          "批量标记失败",
          {
            confirmButtonText: "确认失败",
            cancelButtonText: "取消",
            inputPlaceholder: "例如：页面元素缺失 / 登录超时 / 人工终止",
          },
        );
        errorMessage = String(value || "").trim() || "由后台批量手动标记为失败";
      } else {
        const confirmMessages: Record<string, string> = {
          start: `确认将选中的 ${taskIds.length} 个任务推进到“执行中”吗？`,
          saving_result: `确认将选中的 ${taskIds.length} 个任务推进到“回写结果”吗？`,
          finish_success: `确认将选中的 ${taskIds.length} 个任务直接标记为成功吗？`,
          finish_failed: "",
        };
        await ElMessageBox.confirm(confirmMessages[command], `批量${labels[command]}`, {
          confirmButtonText: "继续",
          cancelButtonText: "取消",
          type: command === "finish_success" ? "success" : "warning",
        });
      }

      const result = await adminApi.batchTaskAction(command, taskIds, undefined, errorMessage);
      const succeeded = result.succeeded.length;
      const failed = result.failed.length;

      if (failed === 0) {
        ElMessage.success(`批量${labels[command]}成功，共 ${succeeded} 个任务`);
      } else {
        const lines = [
          `批量${labels[command]}完成`,
          `成功：${succeeded}`,
          `失败：${failed}`,
          "",
          "失败详情：",
          ...result.failed.map((item) => `- 任务 #${item.task_id}: ${item.error}`),
        ];
        await ElMessageBox.alert(lines.join("\n"), `批量${labels[command]}结果`, {
          confirmButtonText: "知道了",
        });
      }
      await refreshAll();
    } catch (error) {
      if (!isMessageBoxCancel(error)) {
        ElMessage.error(getErrorMessage(error));
      }
    }
  }

  async function runTaskBatchAssignDetailed(selectedTasks: TaskItem[], deviceId: number | null) {
    const taskIds = selectedTasks.map((task) => task.id);

    if (!taskIds.length) {
      ElMessage.warning("没有可批量指派的任务");
      return;
    }
    if (deviceId === null) {
      ElMessage.warning("请先选择批量指派的设备");
      return;
    }

    try {
      const result = await adminApi.batchTaskAction("assign", taskIds, deviceId);
      const succeeded = result.succeeded.length;
      const failed = result.failed.length;

      if (failed === 0) {
        ElMessage.success(`批量指派成功，共 ${succeeded} 个任务`);
      } else {
        const lines = [
          "批量指派完成",
          `成功：${succeeded}`,
          `失败：${failed}`,
          "",
          "失败详情：",
          ...result.failed.map((item) => `- 任务 #${item.task_id}: ${item.error}`),
        ];
        await ElMessageBox.alert(lines.join("\n"), "批量指派结果", {
          confirmButtonText: "知道了",
        });
      }
      await refreshAll();
    } catch (error) {
      ElMessage.error(getErrorMessage(error));
    }
  }

  watch(
    () => taskForm.account_id,
    (accountId) => {
      const account = accounts.value.find((item) => item.id === accountId) ?? null;
      taskForm.device_id = account?.device_id ?? null;
      const matchedTemplates = templates.value.filter((item) => item.account_id === accountId);
      if (!matchedTemplates.some((item) => item.id === taskForm.template_id)) {
        taskForm.template_id = matchedTemplates[0]?.id ?? null;
      }
    },
  );

  onMounted(async () => {
    await refreshAll();
    refreshTimer = window.setInterval(() => {
      refreshAll().catch(() => undefined);
    }, 10000);
  });

  onBeforeUnmount(() => {
    if (refreshTimer !== null) {
      window.clearInterval(refreshTimer);
    }
  });

  return {
    loading,
    taskDetailVisible,
    preflight,
    checkingDeviceIds,
    initializingDeviceIds,
    convertingDeviceIds,
    assigningIndexDeviceIds,
    repairingDeviceIds,
    launcherLoading,
    launcherStatus,
    guidedLaunchState,
    setupLoading,
    setupEnv,
    summary,
    accounts,
    devices,
    templates,
    taskBatches,
    tasks,
    taskSteps,
    taskSummary,
    taskIssue,
    taskDiagnostics,
    selectedTask,
    highlightedTaskId,
    accountForm,
    deviceForm,
    templateForm,
    taskForm,
    batchTaskForm,
    accountTitle,
    deviceTitle,
    templateTitle,
    availableTaskTemplates,
    selectedTaskAccount,
    selectedTaskTemplate,
    readyTemplateCount,
    taskRiskSummary,
    todayExecutionSummary,
    taskFormStatus,
    taskPrecheckItems,
    formatTaskTypeLabel,
    formatTaskTypeText,
    deviceLabel,
    getAccountReadiness,
    getTemplateReadiness,
    refreshAll,
    resetAccountForm,
    resetDeviceForm,
    resetTemplateForm,
    submitAccount,
    submitDevice,
    checkDevice,
    initDevice,
    convertDeviceToMumu,
    assignEmulatorIndex,
    releaseDevice,
    resetDeviceIdle,
    resetDevicesIdle,
    repairDevice,
    refreshLauncherWorkspace,
    refreshLauncherStatus,
    refreshSetupEnv,
    saveSetupEnv,
    startWorker,
    stopWorker,
    restartWorker,
    startStack,
    runGuidedLaunch,
    prepareLauncherDevices,
    createDefaultTemplateQuick,
    createSampleTaskQuick,
    importExcelToDbQuick,
    submitTemplate,
    submitTask,
    submitTaskAndRun,
    submitBatchTask,
    submitBatchTaskAndRun,
    startEditAccount,
    startEditDevice,
    startEditTemplate,
    removeAccount,
    removeDevice,
    removeTemplate,
    openTaskDetail,
    closeTaskDetail,
    runTaskAction,
    runTaskCommand,
    runTaskBatchActionDetailed,
    runTaskBatchCommandDetailed,
    runTaskBatchAssignDetailed,
    assignTask,
  };
}
