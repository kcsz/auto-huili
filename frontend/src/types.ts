export interface ApiListResponse<T> {
  success: boolean;
  items: T[];
}

export interface ApiItemResponse<T> {
  success: boolean;
  item: T;
}

export interface Account {
  id: number;
  username: string;
  real_name: string;
  display_name?: string;
  device_id: number | null;
  device_name?: string;
  enabled: number;
  has_password: number;
  created_at?: string;
  updated_at?: string;
}

export interface Device {
  id: number;
  name: string;
  device_type: string;
  mode: string;
  serial?: string;
  emulator_index: number | null;
  status: string;
  current_task_id: number | null;
  enabled: number;
  last_seen_at?: string | null;
  metadata_json?: string;
}

export interface IpoTask {
  id?: number;
  stock_code: string;
  target_qty: string;
  sort_order?: number;
  enabled?: number;
}

export interface TaskTemplate {
  id: number;
  name: string;
  account_id: number;
  username?: string;
  real_name?: string;
  task_type?: string;
  template_code?: string;
  template_type?: string;
  description?: string;
  risk_level?: string;
  scope_type?: string;
  fetch_coupon: number;
  get_position: number;
  fetch_ipo: number;
  subscribe_ipo: number;
  cancel_ipo_codes: string;
  ipo_tasks: IpoTask[];
  config?: {
    wait_seconds?: number | null;
    [key: string]: unknown;
  };
  enabled: number;
}

export interface TaskItem {
  id: number;
  batch_id?: number | null;
  task_type: string;
  account_id: number;
  template_id: number | null;
  device_id: number | null;
  status: string;
  priority: number;
  context_json: Record<string, unknown>;
  result_json: Record<string, unknown>;
  error_message: string;
  retry_count: number;
  requested_by: string;
  created_at?: string;
  started_at?: string | null;
  finished_at?: string | null;
  updated_at?: string;
  username?: string;
  real_name?: string;
  summary?: {
    current_stage_key: string;
    current_stage_label: string;
    progress_percent: number;
    latest_step_name: string;
    latest_step_label?: string;
    latest_step_status: string;
    latest_error: string;
    execution_segment_key?: string;
    execution_segment_label?: string;
    execution_segment_description?: string;
    stage_items: Array<{
      key: string;
      label: string;
      state: string;
      order: number;
    }>;
  };
  issue?: {
    category: string;
    label: string;
    severity: string;
    retryable: boolean;
    message: string;
    suggestion?: string;
    execution_segment_key?: string;
    execution_segment_label?: string;
  };
  allowed_actions?: {
    assign: boolean;
    cancel: boolean;
    retry: boolean;
    start: boolean;
    saving_result: boolean;
    finish_success: boolean;
    finish_failed: boolean;
  };
  diagnostics?: {
    total_runtime_seconds: number | null;
    current_wait_seconds: number | null;
    overall_severity: string;
    alerts: Array<{
      type: string;
      severity: string;
      message: string;
      step_name?: string;
      stage_key?: string;
    }>;
    current_wait_alert: {
      type: string;
      severity: string;
      message: string;
      step_name?: string;
      stage_key?: string;
    } | null;
    slowest_step: {
      step_name: string;
      step_label: string;
      status: string;
      created_at: string;
      duration_seconds: number | null;
      stage_key: string;
      threshold_seconds?: number | null;
      severity?: string;
      is_latest: boolean;
    } | null;
    stage_durations: Array<{
      stage_key: string;
      duration_seconds: number;
      threshold_seconds?: number | null;
      severity?: string;
    }>;
    steps: Array<{
      step_name: string;
      step_label: string;
      status: string;
      created_at: string;
      duration_seconds: number | null;
      stage_key: string;
      execution_segment_key?: string;
      execution_segment_label?: string;
      threshold_seconds?: number | null;
      severity?: string;
      is_latest: boolean;
    }>;
  };
  evidence?: {
    screenshots: Array<{
      name: string;
      url: string;
      modified_at: string;
      size: number;
    }>;
    log_excerpt: string[];
    log_file: string;
  };
}

export interface TaskBatch {
  id: number;
  batch_name: string;
  template_id: number | null;
  template_type: string;
  target_scope: string;
  status: string;
  requested_by: string;
  params_json?: Record<string, unknown> | string;
  summary_json?: Record<string, unknown> | string;
  params?: Record<string, unknown>;
  summary?: {
    total?: number;
    queued?: number;
    assigned?: number;
    running?: number;
    success?: number;
    failed?: number;
    cancelled?: number;
    requested_total?: number;
    created?: number;
    skipped?: number;
    skipped_account_ids?: number[];
  };
  error_message?: string;
  created_at?: string;
  started_at?: string | null;
  finished_at?: string | null;
  updated_at?: string;
  template_name?: string;
  risk_level?: string;
  task_count?: number;
  success_count?: number;
  failed_count?: number;
  running_count?: number;
}

export interface TaskStep {
  id: number;
  task_instance_id: number;
  step_name: string;
  status: string;
  payload_json: Record<string, unknown>;
  error_message: string;
  step_label?: string;
  created_at?: string;
}

export interface TaskDetailResponse {
  success: boolean;
  item: TaskItem;
  steps: TaskStep[];
  summary: {
    current_stage_key: string;
    current_stage_label: string;
    progress_percent: number;
    latest_step_name: string;
    latest_step_label?: string;
    latest_step_status: string;
    latest_error: string;
    execution_segment_key?: string;
    execution_segment_label?: string;
    execution_segment_description?: string;
    stage_items: Array<{
      key: string;
      label: string;
      state: string;
      order: number;
    }>;
  };
  issue: {
    category: string;
    label: string;
    severity: string;
    retryable: boolean;
    message: string;
    suggestion?: string;
    execution_segment_key?: string;
    execution_segment_label?: string;
  };
  diagnostics: NonNullable<TaskItem["diagnostics"]>;
  evidence: NonNullable<TaskItem["evidence"]>;
}

export interface TaskSummary {
  success: boolean;
  queued: number;
  running: number;
  success_count: number;
  failed_count: number;
  cancelled_count: number;
}

export interface PreflightSummary {
  success: boolean;
  ready: boolean;
  warnings: string[];
  counts: {
    accounts_total: number;
    accounts_ready: number;
    devices_total: number;
    devices_idle: number;
    templates_total: number;
    templates_ready: number;
    queued_tasks: number;
    running_tasks: number;
  };
  env: {
    use_http_mode: string;
    device_serial: boolean;
    mumu_path: string;
    mumu_path_exists: boolean;
    data_api_url: boolean;
    frontend_ready: boolean;
    config_db_exists: boolean;
    excel_fallback_present: boolean;
    adb_ready: boolean;
    adb_path: string;
    uiautomator2_ready: boolean;
  };
}

export interface AccountForm {
  username: string;
  real_name: string;
  password: string;
  device_id: number | null;
}

export interface DeviceForm {
  name: string;
  device_type: string;
  mode: string;
  serial: string;
  emulator_index: number | null;
  status: string;
}

export interface TemplateForm {
  name: string;
  account_id: number | null;
  fetch_coupon: boolean;
  get_position: boolean;
  fetch_ipo: boolean;
  subscribe_ipo: boolean;
  cancel_ipo_codes: string;
  ipo_tasks_text: string;
  wait_seconds: number | null;
}

export interface TaskForm {
  task_type: string;
  account_id: number | null;
  template_id: number | null;
  device_id: number | null;
  priority: number;
}

export interface BatchTaskForm {
  task_type: string;
  priority: number;
  stock_code: string;
  target_qty_mode: "max" | "fixed";
  target_qty: number | null;
  collect_scope: "assets_positions" | "ipo_records" | "full";
}

export interface DeviceCheckResponse {
  success: boolean;
  error?: string;
  item?: Device;
  result?: {
    ok: boolean;
    message: string;
    checked_at: string;
    mode: string;
    device_type: string;
    serial: string;
    emulator_index: number | null;
    product_name?: string;
    display?: string;
  };
}

export interface DeviceInitResponse {
  success: boolean;
  error?: string;
  item?: Device;
  result?: {
    ok: boolean;
    message: string;
    started_at: string;
    support?: Record<string, unknown>;
    steps?: Array<Record<string, unknown>>;
  };
}

export interface DeviceConvertResponse {
  success: boolean;
  error?: string;
  item?: Device;
  result?: {
    ok: boolean;
    message: string;
    emulator_index: number;
  };
}

export interface DeviceAssignIndexResponse {
  success: boolean;
  error?: string;
  item?: Device;
  result?: {
    ok: boolean;
    message: string;
    emulator_index: number;
  };
}

export interface DeviceRuntimeActionResponse {
  success: boolean;
  error?: string;
  item?: Device;
  result?: {
    ok: boolean;
    message: string;
    previous_task_id?: number | null;
  };
}

export interface LauncherStatus {
  admin: {
    running: boolean;
    pid: number | null;
    url: string;
  };
  worker: {
    running: boolean;
    pid: number | null;
    started_at: string;
    python: string;
    command: string[];
  };
  environment: {
    python: string;
    frontend_ready: boolean;
    config_db_exists: boolean;
    adb_ready: boolean;
    mumu_path_exists: boolean;
  };
}

export interface SetupEnvField {
  key: string;
  label: string;
  kind: string;
  value: string;
  effective_value?: string;
  configured: boolean;
  valid: boolean;
  default_value?: string;
  description?: string;
  placeholder?: string;
}

export interface SetupEnvSummary {
  env_file: string;
  items: SetupEnvField[];
}
