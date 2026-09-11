/* Engineering-grade UI i18n (zh ↔ en).
 *
 * Chinese-first: source strings are Chinese literals used directly in JSX and
 * passed through `t()`. English is resolved from the dictionary below; any
 * missing key gracefully falls back to the Chinese source text.
 *
 *   const { t } = useI18n();
 *   t("设备台账")            // zh → 设备台账 · en → Asset register
 *   t("共 {n} 条", { n })    // interpolation via {name}
 */

import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import type { ReactNode } from "react";

export type Lang = "zh" | "en";

const LANG_KEY = "shuang_console_lang";

const EN: Record<string, string> = {
  // brand / chrome
  "双安控制台": "ShuangAn Console",
  "工业预测性维护控制台": "Industrial predictive-maintenance console",
  "当前组织": "Organization",
  "切换组织": "Switch organization",
  "退出登录": "Sign out",
  "中文": "中文",
  "English": "English",

  // navigation groups
  "工作台": "Workbench",
  "概览": "Overview",
  "智能对话": "AI assistant",
  "运维管理": "Operations",
  "设备台账": "Asset register",
  "工单管理": "Work orders",
  "备件库存": "Spare parts",
  "预警中心": "Alert center",
  "系统管理": "Administration",
  "成员与权限": "Members & roles",
  "连接器": "Connectors",
  "模型设置": "Model settings",
  "监控审计": "Monitoring & audit",

  // common
  "保存": "Save",
  "取消": "Cancel",
  "删除": "Delete",
  "确认": "Confirm",
  "关闭": "Close",
  "刷新": "Refresh",
  "搜索": "Search",
  "全部": "All",
  "状态": "Status",
  "优先级": "Priority",
  "类型": "Type",
  "角色": "Role",
  "名称": "Name",
  "邮箱": "Email",
  "位置": "Location",
  "描述": "Description",
  "操作": "Actions",
  "加载中…": "Loading…",
  "暂无数据": "No data",
  "共 {n} 条": "Total {n}",
  "仅看未关闭": "Open only",
  "仅显示低于再订购点": "Below reorder point only",
  "低库存": "Low stock",
  "正常": "Normal",
  "未知": "Unknown",
  "无": "None",
  "详情": "Details",
  "所有者": "Owner",
  "管理员": "Admin",
  "成员": "Member",
  "只读": "Viewer",

  // status
  "未关闭": "Open",
  "已关闭": "Closed",
  "已完成": "Completed",
  "进行中": "In progress",
  "已取消": "Cancelled",
  "运行": "Running",
  "停机": "Stopped",
  "待处理": "Pending",
  "高危": "Critical",
  "高": "High",
  "中": "Medium",
  "低": "Low",
  "注意": "Warning",
  "提示": "Info",
  "关键度": "Criticality",
  "A 级关键设备": "Critical assets (A)",

  // dashboard
  "设备总数": "Assets",
  "未关闭工单": "Open work orders",
  "高风险工单": "High-risk orders",
  "备件种类": "Spare SKUs",
  "库存预警": "Stock alerts",
  "工单状态分布": "Work-order status",
  "近期未关闭工单": "Recent open work orders",
  "近期设备": "Recent assets",
  "预警事项": "Active alerts",
  "暂无预警，一切正常。": "No alerts — all clear.",
  "查看全部": "View all",
  "消息量趋势（近 {n} 天）": "Message trend (last {n} days)",
  "会话数": "Sessions",
  "消息数": "Messages",
  "最近活跃": "Last activity",
  "接入连接器": "Connectors",
  "成员数": "Members",

  // chat
  "+ 新建会话": "New session",
  "新建会话": "New session",
  "发送": "Send",
  "输入消息，Enter 发送，Shift+Enter 换行": "Type a message · Enter to send · Shift+Enter for newline",
  "当前角色为只读，不能发送消息": "Read-only role — sending disabled",
  "未命名会话": "Untitled session",
  "暂无消息": "No messages yet",
  "还没有会话，点击上方按钮开始。": "No sessions yet — create one above.",
  "请先在左侧创建一个会话": "Create a session on the left first",
  "请选择左侧会话，或新建一个会话": "Pick a session on the left or create one",
  "删除会话": "Delete session",
  "助手思考中…": "Assistant is thinking…",
  "向助手提问吧，例如：": "Ask the assistant, e.g. ",
  "“P-201 最近有哪些未关闭的工单？”": "“Any open work orders for P-201?”",
  "批准执行": "Approve",
  "拒绝": "Decline",
  "引用：": "Sources: ",
  "会话": "Sessions",
  "双安助手": "ShuangAn Assistant",
  "我": "Me",

  // ops
  "设备 ID / 名称 / 位置": "Asset ID / name / location",
  "厂商": "Manufacturer",
  "型号": "Model",
  "兼容备件": "Compatible spares",
  "库存": "Stock",
  "再订购点": "Reorder point",
  "兼容设备": "Compatible assets",
  "SKU": "SKU",
  "备件": "Spare part",
  "工单": "Work order",
  "设备": "Asset",
  "未关闭工单（{n}）": "Open work orders ({n})",
  "兼容备件（{n}）": "Compatible spares ({n})",
  "设备档案与关键度分级": "Asset register & criticality",
  "纠正/预防/预测/改进工单": "Corrective / preventive / predictive / improvement",
  "库存与再订购点追踪": "Stock & reorder-point tracking",
  "高风险工单与低库存备件": "High-risk orders & low-stock spares",

  // members & invites
  "成员与角色": "Members & roles",
  "管理成员、角色与访问权限": "Manage members, roles & access",
  "邀请成员": "Invite members",
  "生成邀请链接": "Create invite link",
  "复制邀请链接": "Copy invite link",
  "移出": "Remove",
  "撤销": "Revoke",
  "已加入": "Joined",
  "已过期": "Expired",
  "待接受": "Pending",
  "（我）": " (me)",
  "重置密码": "Reset password",
  "复制重置链接": "Copy reset link",
  "管理员（创建者）": "Admin (creator)",
  "允许自助注册": "Allow self-registration",
  "新用户注册时可直接加入本组织为普通成员": "New users can sign up straight into this org as members",
  "开启后，注册页会出现本组织选项；关闭后新成员需通过邀请加入。": "When on, this org appears on the sign-up page; when off, new members join via invite.",
  "对方打开链接创建账号后即自动加入本组织。": "The invitee creates an account from the link and joins automatically.",
  "你无权管理该成员": "You cannot manage this member",

  // connectors
  "连接器配置": "Connector configuration",
  "+ 新建连接器": "New connector",
  "新建连接器": "New connector",
  "设置（JSON；token/secret/api_key 等字段将加密存储）": "Settings (JSON; token/secret/api_key fields are encrypted at rest)",
  "保存连接器": "Save connector",
  "测试连接": "Test connection",
  "停用": "Disable",
  "启用": "Enable",
  "主资产源": "Primary CMMS",
  "已停用": "Disabled",
  "已启用": "Enabled",
  "连接成功": "Connection OK",
  "测试中…": "Testing…",
  "（资产源）": " (asset source)",
  "尚未配置连接器。": "No connectors configured.",
  "资产连接器（CMMS）将自动注入对话 Agent。": "The asset connector (CMMS) is injected into the chat agent automatically.",
  "设置（机密已脱敏）": "Settings (secrets masked)",

  // model settings
  "模型设置": "Model settings",
  "提供商": "Provider",
  "模型名称": "Model name",
  "Ollama（本地部署）": "Ollama (local)",
  "OpenAI 兼容接口": "OpenAI-compatible",
  "API Key（加密存储，绝不回显明文）": "API Key (encrypted at rest, never shown)",
  "Base URL": "Base URL",
  "启用该模型（用于本组织对话 Agent）": "Enable (used by this org's chat agent)",
  "保存配置": "Save",
  "当前生效": "Active",
  "（组织配置）": " (org config)",
  "（全局默认，组织配置可覆盖）": " (global default, overridable)",
  "尚未配置模型——对话时将提示未接入 LLM": "No model configured — chat will report LLM unavailable",
  "仅填模型名，勿带提供商前缀。": "Model name only — no provider prefix.",
  "当前角色为只读，模型设置为只读视图。": "Read-only — model settings are view-only.",
  "DeepSeek 官方": "DeepSeek (official)",
  "通义千问 · DashScope": "Qwen · DashScope",
  "OpenAI 官方": "OpenAI (official)",

  // monitoring
  "平台监控": "Platform monitor",
  "系统健康": "System health",
  "运行环境": "Environment",
  "框架版本": "Framework",
  "数据库": "Database",
  "已运行": "Uptime",
  "用户": "Users",
  "聊天消息": "Chat messages",
  "缓存 Agent": "Cached agents",
  "已启动 Agent": "Started agents",
  "实时流": "Live streams",
  "租户用量": "Tenant usage",
  "暂无租户": "No tenants",
  "组织监控": "Organization monitor",
  "用量（近 {n} 天）": "Usage (last {n} days)",
  "启用连接器": "Connectors enabled",
  "窗口内消息": "Messages in window",
  "会话审计": "Session audit",
  "发起人": "Created by",
  "用户消息": "User msgs",
  "助手消息": "Assistant msgs",
  "最近消息": "Last message",
  "暂无会话": "No sessions",
  "成本估算（近 {n} 天）": "Cost estimate (last {n} days)",
  "估算 Token": "Tokens (est.)",
  "估算费用 USD": "Cost USD (est.)",
  "检测权限中…": "Checking privileges…",
  "模型": "Model",
  "估算基于字符数与模型价目表，仅供观察。": "Estimate from character counts & price list — indicative only.",

  // auth
  "注册": "Sign up",
  "登录": "Sign in",
  "组织名称": "Organization name",
  "姓名": "Full name",
  "密码（至少 8 位）": "Password (min 8 chars)",
  "创建组织并开始": "Create & start",
  "注册新组织": "Create organization",
  "请稍候…": "Please wait…",
  "显示名称": "Display name",
  "忘记密码？": "Forgot password?",
  "发送重置邮件": "Send reset email",
  "返回登录": "Back to sign in",
  "设置新密码": "Set a new password",
  "新密码（至少 8 位）": "New password (min 8 chars)",
  "保存新密码": "Save new password",
  "密码已重置，请用新密码登录。": "Password updated — sign in with your new password.",
  "去登录": "Go to sign in",
  "输入账号邮箱，我们会发送密码重置邮件": "Enter the account email and we'll send a password-reset link",
  "加入的组织（开放注册）": "Join an open organization",
  "创建新组织": "Create a new org",
  "注册并加入": "Sign up & join",
  "接受组织邀请": "Accept invitation",
  "创建账号后将自动加入该组织": "Creating an account joins the org automatically",
  "接受邀请并加入": "Accept & join",
  "加入组织": "Join organization",
  "正在将当前账号加入组织…": "Joining the current account to the org…",
  "返回控制台": "Back to console",
  "登录到您的组织控制台": "Sign in to your organization console",
};

function storeLang(lang: Lang): void {
  try {
    localStorage.setItem(LANG_KEY, lang);
  } catch {
    /* storage unavailable — session only */
  }
}

export function loadLang(): Lang {
  try {
    const stored = localStorage.getItem(LANG_KEY);
    return stored === "en" || stored === "zh" ? stored : "zh";
  } catch {
    return "zh";
  }
}

export function translate(lang: Lang, text: string, vars?: Record<string, string | number>): string {
  let out = lang === "en" ? (EN[text] ?? text) : text;
  if (vars) {
    for (const [k, v] of Object.entries(vars)) out = out.split(`{${k}}`).join(String(v));
  }
  return out;
}

interface I18nApi {
  lang: Lang;
  t: (text: string, vars?: Record<string, string | number>) => string;
  setLang: (lang: Lang) => void;
  toggle: () => void;
}

const I18nContext = createContext<I18nApi>({
  lang: "zh",
  t: (text) => text,
  setLang: () => undefined,
  toggle: () => undefined,
});

export function LangProvider({ children }: { children: ReactNode }) {
  const [lang, setLangState] = useState<Lang>(() => loadLang());

  const setLang = useCallback((next: Lang) => {
    setLangState(next);
    storeLang(next);
    document.documentElement.lang = next === "en" ? "en" : "zh-CN";
  }, []);

  useEffect(() => {
    document.documentElement.lang = lang === "en" ? "en" : "zh-CN";
  }, [lang]);

  const api = useMemo<I18nApi>(
    () => ({
      lang,
      t: (text, vars) => translate(lang, text, vars),
      setLang,
      toggle: () => setLang(lang === "zh" ? "en" : "zh"),
    }),
    [lang, setLang],
  );

  return <I18nContext.Provider value={api}>{children}</I18nContext.Provider>;
}

export function useI18n(): I18nApi {
  return useContext(I18nContext);
}
