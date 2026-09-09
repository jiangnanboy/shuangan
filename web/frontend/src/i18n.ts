/* Lightweight UI i18n — zh ↔ en.

Approach: exact-text overlay. The console ships Chinese-first UI; instead of
rewriting every JSX literal, an English-mode overlay swaps whole text nodes
whose trimmed content matches the phrase table below. React re-renders (new
messages, panels) are covered by a MutationObserver while English is active.

Coverage is UI chrome + common labels (auth, nav, chat, tables). Server-side
/ data-driven sentences stay Chinese until backend i18n lands (P6 scope note).
*/

export type Lang = "zh" | "en";

const LANG_KEY = "shuang_console_lang";
const LANG_EVENT = "shuang:lang";

const PHRASES: Array<[string, string]> = [
  // brand / chrome
  ["双安控制台", "ShuangAn Console"],
  ["多租户工业智能运维 Agent 网关", "Multi-tenant industrial AI Agent gateway"],
  ["对话", "Chat"],
  ["看板", "Dashboard"],
  ["监控", "Monitor"],
  ["连接器", "Connectors"],
  ["退出", "Sign out"],
  ["当前组织", "Organization"],

  // auth
  ["注册新组织", "Create organization"],
  ["登录", "Sign in"],
  ["组织名称", "Organization name"],
  ["姓名", "Full name"],
  ["邮箱", "Email"],
  ["密码（至少 8 位）", "Password (min 8 chars)"],
  ["创建组织并开始", "Create & start"],
  ["请稍候…", "Please wait…"],
  ["注册", "Sign up"],
  ["显示名称", "Display name"],

  // chat
  ["+ 新建会话", "+ New session"],
  ["发送", "Send"],
  ["输入消息，Enter 发送，Shift+Enter 换行", "Type a message · Enter to send · Shift+Enter newline"],
  ["当前角色为只读，不能发送消息", "Read-only role — sending disabled"],
  ["未命名会话", "Untitled session"],
  ["暂无消息", "No messages yet"],
  ["还没有会话，点击上方按钮开始。", "No sessions yet — create one above."],
  ["请先在左侧创建一个会话", "Create a session on the left first"],
  ["请选择左侧会话，或新建一个会话", "Pick a session on the left or create one"],
  ["删除会话", "Delete session"],
  ["助手思考中…", "Assistant is thinking…"],
  ["向助手提问吧，例如：“P-201 最近有哪些未关闭的工单？”", "Ask the assistant, e.g. “Any open work orders for P-201?”"],
  ["批准执行", "Approve"],
  ["拒绝", "Decline"],
  ["提示", "Notice"],
  ["错误", "Error"],
  ["引用：", "Sources: "],
  ["所有者", "Owner"],
  ["管理员", "Admin"],
  ["成员", "Member"],
  ["只读", "Viewer"],

  // connectors panel
  ["连接器配置（当前组织）", "Connectors (current org)"],
  ["+ 新建连接器", "+ New connector"],
  ["名称", "Name"],
  ["类型", "Type"],
  ["设置（JSON；token/secret/api_key 等字段将加密存储）", "Settings (JSON; token/secret/api_key fields are encrypted)"],
  ["保存连接器", "Save connector"],

  // tenant model settings (LLM panel)
  ["模型", "Model"],
  ["模型设置（当前组织）", "Model settings (this org)"],
  ["提供商", "Provider"],
  ["模型名称", "Model name"],
  ["Ollama（本地部署）", "Ollama (local)"],
  ["OpenAI 兼容接口", "OpenAI-compatible"],
  ["本机 / 内网自建的 Ollama 服务，无需 API Key。", "Self-hosted Ollama on this host / LAN — no API key."],
  ["任意 OpenAI 兼容端点（DeepSeek / 通义千问 / 第三方中转等），需填 Base URL 与 API Key。", "Any OpenAI-compatible endpoint (DeepSeek / Qwen / relays…) — Base URL & API key required."],
  ["DeepSeek 官方", "DeepSeek (official)"],
  ["通义千问 · DashScope", "Qwen · DashScope"],
  ["OpenAI 官方", "OpenAI (official)"],
  ["API Key（加密存储，绝不回显明文）", "API Key (encrypted at rest, never shown)"],
  ["启用该模型（用于本组织对话 Agent）", "Enable (used by this org's chat agent)"],
  ["保存配置", "Save"],
  ["当前角色为只读，模型设置为只读视图。", "Read-only — model settings are view-only."],
  ["仅填模型名，勿带提供商前缀。", "Model name only — no provider prefix."],

  // org admin (members & invites)
  ["组织管理", "Organization admin"],
  ["成员与角色", "Members & roles"],
  ["邀请成员", "Invite members"],
  ["生成邀请链接", "Create invite link"],
  ["复制邀请链接", "Copy invite link"],
  ["移出", "Remove"],
  ["撤销", "Revoke"],
  ["已加入", "Joined"],
  ["已过期", "Expired"],
  ["状态", "Status"],
  ["角色", "Role"],
  ["（我）", " (me)"],
  ["重置密码", "Reset password"],
  ["复制重置链接", "Copy reset link"],
  ["管理员（创建者）", "Admin (creator)"],
  ["允许自助注册（新用户可直接注册加入本组织为普通成员）", "Allow self-registration (new users sign up straight into this org as members)"],
  ["开启后，注册页会出现本组织选项；关闭后新成员需通过邀请加入。", "When on, this org appears on the sign-up page; when off, new members join via invite."],
  ["对方打开链接创建账号后即自动加入本组织（无需再次输入邮箱）。", "The invitee creates an account from the link and joins this org automatically (no email re-entry)."],

  // auth: forgot password / self-register into an open org
  ["忘记密码？", "Forgot password?"],
  ["发送重置邮件", "Send reset email"],
  ["返回登录", "Back to sign in"],
  ["设置新密码", "Set a new password"],
  ["新密码（至少 8 位）", "New password (min 8 chars)"],
  ["保存新密码", "Save new password"],
  ["密码已重置，请用新密码登录。", "Password updated — sign in with your new password."],
  ["去登录", "Go to sign in"],
  ["输入账号邮箱，我们会发送密码重置邮件", "Enter the account email and we'll send a password-reset link"],
  ["加入的组织（开放注册）", "Join an open organization"],
  ["创建新组织", "Create a new org"],
  ["注册并加入", "Sign up & join"],

  // invite accept / join views
  ["接受组织邀请", "Accept invitation"],
  ["创建账号后将自动加入该组织", "Creating an account joins the org automatically"],
  ["接受邀请并加入", "Accept & join"],
  ["加入组织", "Join organization"],
  ["正在将当前账号加入组织…", "Joining the current account to the org…"],
  ["返回控制台", "Back to console"],
  ["尚未配置连接器。", "No connectors configured."],
  ["点击右上角新建；资产连接器（CMMS）将自动注入对话 Agent。", "Create one in the top-right; the asset connector (CMMS) is injected into the chat agent automatically."],
  ["测试连接", "Test connection"],
  ["停用", "Disable"],
  ["启用", "Enable"],
  ["删除", "Delete"],
  ["主资产源", "Primary CMMS"],
  ["已停用", "Disabled"],
  ["连接器已创建。", "Connector created."],
  ["测试中…", "Testing…"],
  ["连接成功。", "Connection OK."],
  ["类型 ", "Type "],
  ["（资产源）", " (asset source)"],
  ["设置（机密已脱敏）：", "Settings (secrets masked): "],

  // ops dashboard
  ["概览", "Overview"],
  ["设备", "Assets"],
  ["工单", "Work orders"],
  ["备件", "Spare parts"],
  ["预警", "Alerts"],
  ["设备总数", "Assets"],
  ["未关闭工单", "Open work orders"],
  ["高风险工单", "High-risk orders"],
  ["A 级关键设备", "Critical assets (A)"],
  ["备件种类", "Spare SKUs"],
  ["库存预警", "Stock alerts"],
  ["近期未关闭工单", "Recent open work orders"],
  ["设备列表前几条", "Assets (preview)"],
  ["无", "None"],
  ["关闭", "Close"],
  ["兼容备件", "Compatible spares"],
  ["设备", "Assets"],
  ["工单", "Work orders"],
  ["优先级", "Priority"],
  ["状态", "Status"],
  ["描述", "Description"],
  ["位置", "Location"],
  ["厂商", "Manufacturer"],
  ["型号", "Model"],
  ["关键度", "Criticality"],
  ["库存", "Stock"],
  ["再订购点", "Reorder point"],
  ["兼容设备", "Compatible assets"],
  ["搜索", "Search"],
  ["搜索设备 ID/名称/位置，回车", "Search asset ID/name/location, Enter"],
  ["仅显示低于再订购点", "Only below reorder point"],
  ["全部", "All"],
  ["加载中…", "Loading…"],
  ["暂无预警，一切正常。", "No alerts — all good."],
  ["高危", "High"],
  ["注意", "Warn"],
  ["未关闭", "Open"],
  ["已关闭", "Closed"],
  ["运行", "Running"],
  ["停机", "Stopped"],
  ["共 ", "Total "],
  ["条：无匹配", " — no match"],

  // monitor panel
  ["平台监控", "Platform monitor"],
  ["系统健康", "System health"],
  ["运行环境", "Environment"],
  ["框架版本", "Framework"],
  ["数据库", "Database"],
  ["已运行", "Uptime"],
  ["用户", "Users"],
  ["聊天消息", "Chat messages"],
  ["缓存 Agent", "Cached agents"],
  ["已启动 Agent", "Started agents"],
  ["实时流", "Live streams"],
  ["租户用量", "Tenant usage"],
  ["暂无租户", "No tenants"],
  ["组织监控（当前租户）", "Organization monitor (this tenant)"],
  ["用量（近", "Usage (last "],
  ["天）", " days)"],
  ["启用连接器", "Connectors enabled"],
  ["窗口内消息", "Messages in window"],
  ["最近活跃", "Last activity"],
  ["会话审计（回放索引）", "Session audit (replay index)"],
  ["发起人", "Created by"],
  ["用户消息", "User messages"],
  ["助手消息", "Assistant messages"],
  ["最近消息", "Last message"],
  ["暂无会话", "No sessions"],
  ["成本估算（近", "Cost estimate (last "],
  ["估算 Token", "Tokens (est.)"],
  ["估算费用 USD", "Cost USD (est.)"],
  ["检测权限中…", "Checking privileges…"],
  ["模型", "Model"],
  ["共", "Total"],
  ["条：无匹配", " — no match"],
  ["类型", "Type"],
];

const TABLE = new Map(PHRASES);
const REVERSE = new Map(PHRASES.map(([zh, en]) => [en, zh]));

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

let current: Lang = loadLang();
const listeners = new Set<() => void>();

export function getLang(): Lang {
  return current;
}

export function setLang(lang: Lang): void {
  if (lang === current) return;
  current = lang;
  storeLang(lang);
  document.documentElement.lang = lang === "en" ? "en" : "zh-CN";
  window.dispatchEvent(new Event(LANG_EVENT));
  // apply after React has had a chance to flush pending DOM writes
  requestAnimationFrame(() => applyDomLanguage(lang));
  for (const fn of listeners) fn();
}

export function useLang(): { lang: Lang; toggle: () => void } {
  const [lang] = useStateProxy();
  return {
    lang,
    toggle: () => setLang(lang === "zh" ? "en" : "zh"),
  };
}

// tiny local bridge to React state
import { useEffect, useState } from "react"; // eslint-disable-line import/first

function useStateProxy(): [Lang, (lang: Lang) => void] {
  const [state, setState] = useState<Lang>(() => getLang());
  useEffect(() => {
    const onChange = () => setState(getLang());
    window.addEventListener(LANG_EVENT, onChange);
    return () => window.removeEventListener(LANG_EVENT, onChange);
  }, []);
  return [state, setLang];
}

function applyNode(node: Text, toEnglish: boolean): boolean {
  const value = node.nodeValue ?? "";
  const trimmed = value.trim();
  if (!trimmed) return false;
  const target = toEnglish ? TABLE.get(trimmed) : REVERSE.get(trimmed);
  if (target === undefined || target === value) return false;
  const padding = value.length - value.trimStart().length;
  const prefix = value.slice(0, padding);
  const suffixEnd = value.length - value.trimEnd().length;
  const suffix = value.slice(value.length - suffixEnd);
  node.nodeValue = prefix + target + suffix;
  return true;
}

export function applyDomLanguage(lang: Lang): void {
  const root = document.getElementById("root");
  if (!root) return;
  const toEnglish = lang === "en";
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  const nodes: Text[] = [];
  let n = walker.nextNode();
  while (n) {
    const el = n.parentElement;
    if (el && el.closest("[data-keep]") === null) nodes.push(n as Text);
    n = walker.nextNode();
  }
  for (const node of nodes) applyNode(node, toEnglish);
}

let installed = false;

export function installDomI18n(): void {
  if (installed) return;
  installed = true;
  document.documentElement.lang = getLang() === "en" ? "en" : "zh-CN";
  const root = document.getElementById("root");
  if (root) applyDomLanguage(getLang());
  // Keep the overlay fresh while English mode is active (React re-renders,
  // SSE appends, etc.)
  const observer = new MutationObserver(() => {
    if (getLang() === "en") applyDomLanguage("en");
  });
  observer.observe(document.body, { childList: true, subtree: true, characterData: true });
  window.addEventListener(LANG_EVENT, () => {
    if (getLang() === "en") applyDomLanguage("en");
  });
  window.addEventListener("beforeunload", () => observer.disconnect());
}
