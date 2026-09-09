import { FormEvent, useEffect, useRef, useState } from "react";
import { installDomI18n, useLang } from "./i18n";
import {
  ApiError,
  AlertItem,
  AssetDetail,
  AssetRow,
  AuditRow,
  CatalogItem,
  Connector,
  CostReport,
  InviteRow,
  LlmConfig,
  LlmConfigInput,
  LlmProviderMeta,
  LlmStatus,
  Me,
  MemberRow,
  Membership,
  Message,
  OpsOverview,
  OrgUsage,
  Session,
  SpareRow,
  SystemStatus,
  TenantRow,
  Tokens,
  WoRow,
  adminSystem,
  adminTenants,
  auditSessions,
  clearTokens,
  connectorCatalog,
  createConnector,
  createSession,
  deleteConnector,
  deleteSession,
  eventSourceUrl,
  listConnectors,
  listMessages,
  listSessions,
  llmCatalog,
  llmStatus,
  loadActiveOrg,
  loadTokens,
  login,
  me,
  opsAlerts,
  opsAsset,
  opsAssets,
  opsOverview,
  opsSpareParts,
  opsWorkOrders,
  orgCost,
  orgDetail,
  orgUsage,
  saveActiveOrg,
  saveLlmConfig,
  saveTokens,
  sendMessage,
  testConnector,
  testLlm,
  updateConnector,
  acceptInvite,
  adminResetPassword,
  changeMemberRole,
  confirmPasswordReset,
  createInvite,
  joinInvite,
  listInvites,
  listMembers,
  register,
  registrationTargets,
  removeMember,
  requestPasswordReset,
  revokeInvite,
  updateOrganization,
  RegistrationTarget,
} from "./api";

/* ---------------------------------- styles ---------------------------------- */

const C: Record<string, React.CSSProperties> = {
  page: {
    height: "100vh",
    display: "flex",
    flexDirection: "column",
    fontFamily:
      "system-ui, -apple-system, 'Segoe UI', 'PingFang SC', 'Microsoft YaHei', sans-serif",
    background: "#eef1f5",
    color: "#1f2329",
  },
  authWrap: { alignItems: "center", justifyContent: "center" },
  card: {
    background: "#fff",
    borderRadius: 14,
    padding: "28px 36px",
    boxShadow: "0 10px 30px rgba(0,0,0,.08)",
    width: 380,
  },
  brand: { fontSize: 20, fontWeight: 700, marginBottom: 4, textAlign: "center" },
  brandSub: { fontSize: 12, color: "#8a919f", textAlign: "center", marginBottom: 20 },
  field: { marginBottom: 12 },
  label: { display: "block", fontSize: 12, color: "#5a6472", marginBottom: 4 },
  input: {
    width: "100%",
    boxSizing: "border-box",
    padding: "9px 12px",
    border: "1px solid #d3d9e2",
    borderRadius: 8,
    fontSize: 14,
    outline: "none",
  },
  tabs: { display: "flex", gap: 8, marginBottom: 16 },
  tab: {
    flex: 1,
    padding: "7px 0",
    border: "1px solid #d3d9e2",
    borderRadius: 8,
    background: "#fff",
    cursor: "pointer",
    fontSize: 13,
  },
  tabActive: { background: "#1f6feb", borderColor: "#1f6feb", color: "#fff" },
  primaryBtn: {
    width: "100%",
    padding: "10px 0",
    border: "none",
    borderRadius: 8,
    background: "#1f6feb",
    color: "#fff",
    fontSize: 14,
    cursor: "pointer",
  },
  topbar: {
    height: 52,
    background: "#fff",
    borderBottom: "1px solid #e3e8ef",
    display: "flex",
    alignItems: "center",
    justifyContent: "space-between",
    padding: "0 18px",
    flexShrink: 0,
  },
  topTitle: { fontSize: 15, fontWeight: 600 },
  topRight: { display: "flex", alignItems: "center", gap: 12, fontSize: 13, color: "#5a6472" },
  linkBtn: {
    background: "none",
    border: "none",
    color: "#1f6feb",
    cursor: "pointer",
    fontSize: 13,
  },
  workspace: { flex: 1, display: "flex", minHeight: 0 },
  sidebar: {
    width: 280,
    background: "#fff",
    borderRight: "1px solid #e3e8ef",
    display: "flex",
    flexDirection: "column",
    flexShrink: 0,
  },
  orgRow: { padding: "12px 14px 8px", fontSize: 13, color: "#5a6472" },
  orgSelect: {
    width: "100%",
    marginTop: 6,
    padding: "6px 8px",
    borderRadius: 8,
    border: "1px solid #d3d9e2",
    fontSize: 13,
  },
  newBtn: {
    margin: "6px 12px 10px",
    padding: "8px 0",
    border: "none",
    borderRadius: 8,
    background: "#eaf2ff",
    color: "#1f6feb",
    cursor: "pointer",
    fontSize: 13,
    fontWeight: 600,
  },
  sessionList: { overflowY: "auto", flex: 1 },
  sessionItem: {
    padding: "10px 14px",
    borderLeft: "3px solid transparent",
    cursor: "pointer",
    fontSize: 13,
  },
  sessionItemActive: { background: "#f2f6ff", borderLeftColor: "#1f6feb" },
  sessionTitle: { fontWeight: 600, marginBottom: 3, overflow: "hidden", textOverflow: "ellipsis" },
  sessionPreview: {
    color: "#8a919f",
    fontSize: 12,
    overflow: "hidden",
    textOverflow: "ellipsis",
    whiteSpace: "nowrap",
  },
  main: { flex: 1, display: "flex", flexDirection: "column", minWidth: 0 },
  chatHeader: {
    padding: "10px 18px",
    background: "#fff",
    borderBottom: "1px solid #e3e8ef",
    fontSize: 14,
    fontWeight: 600,
    flexShrink: 0,
    display: "flex",
    justifyContent: "space-between",
    alignItems: "center",
  },
  dangerBtn: {
    border: "1px solid #f3c1c1",
    background: "#fff",
    color: "#d93025",
    borderRadius: 6,
    padding: "3px 10px",
    fontSize: 12,
    cursor: "pointer",
  },
  empty: {
    flex: 1,
    display: "flex",
    alignItems: "center",
    justifyContent: "center",
    color: "#8a919f",
    fontSize: 14,
  },
  messageList: {
    flex: 1,
    overflowY: "auto",
    padding: "18px 22px",
    display: "flex",
    flexDirection: "column",
    gap: 14,
  },
  bubbleRow: { display: "flex", flexDirection: "column", alignItems: "flex-start" },
  bubbleRowUser: { alignItems: "flex-end" },
  meta: { fontSize: 11, color: "#9aa2ae", margin: "0 4px 4px" },
  bubble: {
    maxWidth: "72%",
    padding: "10px 14px",
    borderRadius: 12,
    background: "#fff",
    fontSize: 14,
    lineHeight: 1.6,
    whiteSpace: "pre-wrap",
    wordBreak: "break-word",
  },
  bubbleUser: { background: "#1f6feb", color: "#fff" },
  bubbleNotice: { background: "#fff8e1", border: "1px solid #f0e0a0" },
  bubbleError: { background: "#fdecea", border: "1px solid #f3c1c1", color: "#a12622" },
  confirmRow: { display: "flex", gap: 8, marginTop: 8 },
  confirmBtn: {
    border: "1px solid #d3d9e2",
    background: "#fff",
    borderRadius: 999,
    padding: "4px 14px",
    fontSize: 12,
    cursor: "pointer",
  },
  confirmYes: { background: "#e8f5ee", color: "#14824d", borderColor: "#a9dcc0" },
  confirmNo: { background: "#fff", color: "#d93025", borderColor: "#f3c1c1" },
  composer: {
    flexShrink: 0,
    borderTop: "1px solid #e3e8ef",
    background: "#fff",
    padding: "12px 16px",
    display: "flex",
    gap: 10,
    alignItems: "flex-end",
  },
  textarea: {
    flex: 1,
    minHeight: 40,
    maxHeight: 120,
    resize: "none",
    border: "1px solid #d3d9e2",
    borderRadius: 10,
    padding: "9px 12px",
    fontSize: 14,
    fontFamily: "inherit",
    outline: "none",
  },
  sendBtn: {
    border: "none",
    background: "#1f6feb",
    color: "#fff",
    borderRadius: 10,
    padding: "9px 18px",
    cursor: "pointer",
    fontSize: 14,
    alignSelf: "flex-end",
  },
  banner: {
    margin: "8px 16px 0",
    background: "#fdecea",
    border: "1px solid #f3c1c1",
    color: "#a12622",
    borderRadius: 8,
    padding: "6px 12px",
    fontSize: 13,
  },
};

/* --------------------------------- helpers ---------------------------------- */

function memberLabel(role: string): string {
  const map: Record<string, string> = {
    owner: "所有者",
    admin: "管理员",
    member: "成员",
    viewer: "只读",
  };
  return map[role] ?? role;
}

const ROLE_RANK: Record<string, number> = { viewer: 0, member: 1, admin: 2, owner: 3 };

/* --------------------------------- App -------------------------------------- */

export default function App() {
  const [tokens, setTokens] = useState<Tokens | null>(() => loadTokens());
  // One-shot tokens in the URL: ?invite=… (join) or ?reset=… (new password).
  const [urlToken, setUrlToken] = useState<{ kind: "invite" | "reset"; value: string } | null>(
    () => {
      const params = new URLSearchParams(window.location.search);
      const invite = params.get("invite");
      const reset = params.get("reset");
      if (invite) return { kind: "invite", value: invite };
      if (reset) return { kind: "reset", value: reset };
      return null;
    },
  );

  useEffect(() => {
    installDomI18n();
  }, []);

  const clearUrlToken = () => {
    if (!urlToken) return;
    setUrlToken(null);
    const url = new URL(window.location.href);
    url.searchParams.delete(urlToken.kind);
    window.history.replaceState(null, "", url.pathname + url.search + url.hash);
  };

  const handleAuthed = (t: Tokens) => {
    saveTokens(t);
    setTokens(t);
  };

  const handleLogout = () => {
    clearTokens();
    setTokens(null);
  };

  if (tokens) {
    // a logged-in user following a ?invite link joins directly
    if (urlToken?.kind === "invite") return <JoinForLoggedIn token={urlToken.value} onDone={clearUrlToken} />;
    return <Console tokens={tokens} onLogout={handleLogout} />;
  }
  if (urlToken?.kind === "invite") {
    return (
      <AcceptInviteView
        token={urlToken.value}
        onAuthed={(t) => {
          handleAuthed(t);
          clearUrlToken();
        }}
      />
    );
  }
  if (urlToken?.kind === "reset") {
    return <ResetPasswordView token={urlToken.value} onDone={clearUrlToken} />;
  }
  return <AuthView onAuthed={handleAuthed} />;
}

/* --------------------------- ResetPasswordView ------------------------------- */

function ResetPasswordView({ token, onDone }: { token: string; onDone: () => void }) {
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);
  const [error, setError] = useState("");

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const res = await confirmPasswordReset(token, password);
      setDone(res.ok);
      if (!res.ok) setError(res.message);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div style={{ ...C.page, ...C.authWrap }}>
      <div style={C.card}>
        <div style={C.brand}>设置新密码</div>
        {done ? (
          <>
            <div style={{ ...C.banner, background: "#e8f5ee", color: "#14824d", borderColor: "#a9dcc0", marginBottom: 12 }}>
              密码已重置，请用新密码登录。
            </div>
            <button style={C.primaryBtn} onClick={onDone}>
              去登录
            </button>
          </>
        ) : (
          <form onSubmit={submit}>
            <div style={C.field}>
              <label style={C.label}>新密码（至少 8 位）</label>
              <input
                style={C.input}
                type="password"
                required
                minLength={8}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
              />
            </div>
            {error && <div style={{ ...C.banner, margin: "0 0 12px" }}>{error}</div>}
            <button style={C.primaryBtn} disabled={busy}>
              {busy ? "请稍候…" : "保存新密码"}
            </button>
          </form>
        )}
      </div>
    </div>
  );
}

/* --------------------------- AcceptInviteView ---------------------------------- */

function AcceptInviteView({ token, onAuthed }: { token: string; onAuthed: (t: Tokens) => void }) {
  const [fullName, setFullName] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      onAuthed(await acceptInvite(token, fullName || "新成员", password));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div style={{ ...C.page, ...C.authWrap }}>
      <div style={C.card}>
        <div style={C.brand}>接受组织邀请</div>
        <div style={C.brandSub}>创建账号后将自动加入该组织</div>
        <form onSubmit={submit}>
          <div style={C.field}>
            <label style={C.label}>姓名</label>
            <input style={C.input} value={fullName} onChange={(e) => setFullName(e.target.value)} placeholder="显示名称" />
          </div>
          <div style={C.field}>
            <label style={C.label}>密码（至少 8 位）</label>
            <input style={C.input} type="password" required minLength={8} value={password} onChange={(e) => setPassword(e.target.value)} />
          </div>
          {error && <div style={{ ...C.banner, margin: "0 0 12px" }}>{error}</div>}
          <button style={C.primaryBtn} disabled={busy}>
            {busy ? "请稍候…" : "接受邀请并加入"}
          </button>
        </form>
      </div>
    </div>
  );
}

/* --------------------------- JoinForLoggedIn ----------------------------------- */

function JoinForLoggedIn({ token, onDone }: { token: string; onDone: () => void }) {
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    let alive = true;
    joinInvite(token)
      .then(() => {
        if (alive) onDone();
      })
      .catch((err) => {
        if (alive) {
          setBusy(false);
          setError(err instanceof ApiError ? err.message : String(err));
        }
      });
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return (
    <div style={{ ...C.page, ...C.authWrap }}>
      <div style={C.card}>
        <div style={C.brand}>加入组织</div>
        {busy ? (
          <div style={C.brandSub}>正在将当前账号加入组织…</div>
        ) : (
          <>
            <div style={{ ...C.banner, marginBottom: 12 }}>{error || "加入失败"}</div>
            <button style={C.primaryBtn} onClick={onDone}>
              返回控制台
            </button>
          </>
        )}
      </div>
    </div>
  );
}

/* -------------------------------- AuthView ---------------------------------- */

type AuthPanel = "login" | "register" | "forgot";

function AuthView({ onAuthed }: { onAuthed: (t: Tokens) => void }) {
  const [panel, setPanel] = useState<AuthPanel>("register");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [fullName, setFullName] = useState("");
  const [orgName, setOrgName] = useState("");
  // orgs that accept direct self-registration (public list)
  const [targets, setTargets] = useState<RegistrationTarget[]>([]);
  const [joinOrgId, setJoinOrgId] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [forgotDone, setForgotDone] = useState("");

  useEffect(() => {
    registrationTargets()
      .then((rows) => {
        setTargets(rows);
        // single open org → join it directly (feels like a normal sign-up)
        if (rows.length === 1) setJoinOrgId(rows[0].organization_id);
      })
      .catch(() => undefined);
  }, []);

  const joiningOrg = Boolean(joinOrgId);
  const switchingToRegister = () => {
    setPanel("register");
    setError("");
    setForgotDone("");
  };

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      if (panel === "login") {
        onAuthed(await login(email, password));
        return;
      }
      if (panel === "forgot") {
        const res = await requestPasswordReset(email);
        setForgotDone(res.message);
        return;
      }
      // register
      const t = await register(
        joiningOrg
          ? { email, password, full_name: fullName || "新用户", organization_id: joinOrgId }
          : {
              email,
              password,
              full_name: fullName || "新用户",
              organization_name: orgName.trim() || fullName.trim() || "我的组织",
            },
      );
      onAuthed(t);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div style={{ ...C.page, ...C.authWrap }}>
      <div style={C.card}>
        <div style={C.brand}>ShuangAn Console · 双安控制台</div>
        <div style={C.brandSub}>多租户工业智能运维 Agent 网关</div>
        {panel !== "forgot" && (
          <div style={C.tabs}>
            <button
              style={{ ...C.tab, ...(panel === "register" ? C.tabActive : null) }}
              onClick={switchingToRegister}
            >
              注册
            </button>
            <button
              style={{ ...C.tab, ...(panel === "login" ? C.tabActive : null) }}
              onClick={() => {
                setPanel("login");
                setError("");
              }}
            >
              登录
            </button>
          </div>
        )}

        <form onSubmit={submit}>
          {panel === "forgot" ? (
            <>
              <div style={C.brandSub}>输入账号邮箱，我们会发送密码重置邮件</div>
              <div style={C.field}>
                <label style={C.label}>邮箱</label>
                <input style={C.input} type="email" required value={email} onChange={(e) => setEmail(e.target.value)} placeholder="you@company.com" />
              </div>
              {forgotDone && <div style={{ ...C.banner, margin: "0 0 12px", background: "#e8f5ee", color: "#14824d", borderColor: "#a9dcc0" }}>{forgotDone}</div>}
              {error && <div style={{ ...C.banner, margin: "0 0 12px" }}>{error}</div>}
              <button style={C.primaryBtn} disabled={busy}>
                {busy ? "请稍候…" : "发送重置邮件"}
              </button>
              <div style={{ textAlign: "center", marginTop: 10 }}>
                <button type="button" style={C.linkBtn} onClick={() => { setPanel("login"); setError(""); }}>
                  返回登录
                </button>
              </div>
            </>
          ) : (
            <>
              {panel === "register" && targets.length > 0 && (
                <div style={C.field}>
                  <label style={C.label}>加入的组织（开放注册）</label>
                  <select style={C.input} value={joinOrgId} onChange={(e) => setJoinOrgId(e.target.value)}>
                    <option value="">创建新组织</option>
                    {targets.map((t) => (
                      <option key={t.organization_id} value={t.organization_id}>
                        {t.name}
                      </option>
                    ))}
                  </select>
                </div>
              )}
              {panel === "register" && !joiningOrg && (
                <div style={C.field}>
                  <label style={C.label}>组织名称</label>
                  <input style={C.input} value={orgName} onChange={(e) => setOrgName(e.target.value)} placeholder="例如：上海化工一厂" />
                </div>
              )}
              <div style={C.field}>
                <label style={C.label}>姓名</label>
                <input style={C.input} value={fullName} onChange={(e) => setFullName(e.target.value)} placeholder="显示名称" />
              </div>
              <div style={C.field}>
                <label style={C.label}>邮箱</label>
                <input style={C.input} type="email" required value={email} onChange={(e) => setEmail(e.target.value)} placeholder="you@company.com" />
              </div>
              <div style={C.field}>
                <label style={C.label}>密码（至少 8 位）</label>
                <input style={C.input} type="password" required minLength={8} value={password} onChange={(e) => setPassword(e.target.value)} />
              </div>
              {panel === "login" && (
                <div style={{ textAlign: "right", marginBottom: 10 }}>
                  <button type="button" style={C.linkBtn} onClick={() => { setPanel("forgot"); setError(""); setForgotDone(""); }}>
                    忘记密码？
                  </button>
                </div>
              )}
              {error && <div style={{ ...C.banner, margin: "0 0 12px" }}>{error}</div>}
              <button style={C.primaryBtn} disabled={busy}>
                {busy
                  ? "请稍候…"
                  : panel === "login"
                    ? "登录"
                    : joiningOrg
                      ? "注册并加入"
                      : "创建组织并开始"}
              </button>
            </>
          )}
        </form>
      </div>
    </div>
  );
}

/* --------------------------------- Console ---------------------------------- */

interface SseEvent {
  type: string;
  session_id?: string;
  data: { message?: Message; message_id?: number };
}

function Console({ tokens, onLogout }: { tokens: Tokens; onLogout: () => void }) {
  const [meData, setMeData] = useState<Me | null>(null);
  const [orgId, setOrgId] = useState<string>("");
  const [view, setView] = useState<"chat" | "ops" | "admin">("chat");
  const [sessions, setSessions] = useState<Session[]>([]);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [draft, setDraft] = useState("");
  const listRef = useRef<HTMLDivElement>(null);

  const { lang, toggle } = useLang();

  const membership = useMemoMembership(meData, orgId);
  const role = membership?.role ?? "viewer";
  const canWrite = ROLE_RANK[role] >= ROLE_RANK.member;
  const canDelete = ROLE_RANK[role] >= ROLE_RANK.admin;

  // boot: who am I?
  useEffect(() => {
    me(tokens.access_token)
      .then((m) => {
        setMeData(m);
        const saved = loadActiveOrg();
        const first = m.memberships[0]?.organization_id ?? "";
        setOrgId(saved && m.memberships.some((x) => x.organization_id === saved) ? saved : first);
      })
      .catch((err) => {
        setError(err instanceof ApiError ? err.message : String(err));
        if (err instanceof ApiError && err.status === 401) onLogout();
      });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // sessions per org
  useEffect(() => {
    if (!orgId) return;
    listSessions(tokens.access_token, orgId)
      .then((rows) => {
        setSessions(rows);
        if (!rows.some((s) => s.id === sessionId)) setSessionId(rows[0]?.id ?? null);
      })
      .catch((err) => setError(err instanceof ApiError ? err.message : String(err)));
    saveActiveOrg(orgId);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [orgId]);

  // load history when a session is selected
  useEffect(() => {
    if (!orgId || !sessionId) {
      setMessages([]);
      return;
    }
    listMessages(tokens.access_token, orgId, sessionId)
      .then(setMessages)
      .catch((err) => setError(err instanceof ApiError ? err.message : String(err)));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [orgId, sessionId]);

  // SSE live stream (deduped by message id)
  useEffect(() => {
    if (!orgId || !sessionId) return;
    const source = new EventSource(eventSourceUrl(orgId, sessionId, tokens.access_token));
    source.onerror = () => {
      /* EventSource auto-reconnects; ignore transient errors */
    };
    source.onmessage = (ev: MessageEvent<string>) => {
      let payload: SseEvent;
      try {
        payload = JSON.parse(ev.data) as SseEvent;
      } catch {
        return;
      }
      const msg = payload.data?.message;
      if (msg && (payload.type === "message" || payload.type === "turn_done")) {
        setMessages((prev) => (prev.some((m) => m.id === msg.id) ? prev : [...prev, msg]));
      }
    };
    return () => source.close();
  }, [orgId, sessionId, tokens.access_token]);

  // autoscroll on new messages
  useEffect(() => {
    listRef.current?.scrollTo({ top: listRef.current.scrollHeight });
  }, [messages.length, busy]);

  const appendResult = (msgs: Message[]) => {
    setMessages((prev) => {
      const next = [...prev];
      for (const m of msgs) if (!next.some((x) => x.id === m.id)) next.push(m);
      return next;
    });
  };

  const refreshSessions = (rows: Session[] | null = null) => {
    if (!orgId) return;
    if (rows) {
      setSessions(rows);
      return;
    }
    listSessions(tokens.access_token, orgId)
      .then(setSessions)
      .catch(() => undefined);
  };

  const create = async () => {
    if (!orgId) return;
    try {
      const s = await createSession(tokens.access_token, orgId, "");
      setSessionId(s.id);
      refreshSessions([s, ...sessions]);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : String(err));
    }
  };

  const removeSession = async () => {
    if (!orgId || !sessionId) return;
    if (!window.confirm("确定删除该会话及其全部消息吗？此操作不可撤销。")) return;
    try {
      await deleteSession(tokens.access_token, orgId, sessionId);
      setSessionId(null);
      refreshSessions(sessions.filter((s) => s.id !== sessionId));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : String(err));
    }
  };

  const send = async (text: string) => {
    const content = text.trim();
    if (!content || !orgId || !sessionId || busy) return;
    setBusy(true);
    setError("");
    try {
      const res = await sendMessage(tokens.access_token, orgId, sessionId, content);
      appendResult(res.messages);
      refreshSessions();
      setDraft("");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const confirmText = (confirm: boolean) => void send(confirm ? "是" : "不");

  const meUser = meData?.user;
  return (
    <div style={C.page}>
      <div style={C.topbar}>
        <div style={{ display: "flex", alignItems: "center", gap: 18 }}>
          <div style={C.topTitle}>双安控制台</div>
          <div style={{ display: "flex", gap: 4 }}>
            <button
              style={{ ...C.tab, padding: "5px 14px", flex: "none", ...(view === "chat" ? C.tabActive : null) }}
              onClick={() => setView("chat")}
            >
              对话
            </button>
            <button
              style={{ ...C.tab, padding: "5px 14px", flex: "none", ...(view === "ops" ? C.tabActive : null) }}
              onClick={() => setView("ops")}
            >
              看板
            </button>
            {canDelete && (
              <button
                style={{ ...C.tab, padding: "5px 14px", flex: "none", ...(view === "admin" ? C.tabActive : null) }}
                onClick={() => setView("admin")}
              >
                组织管理
              </button>
            )}
          </div>
        </div>
        <div style={C.topRight}>
          <span>
            {meUser?.full_name || meUser?.email}（角色 {memberLabel(role)}）
          </span>
          <button style={C.linkBtn} onClick={toggle}>
            {lang === "en" ? "中文" : "EN"}
          </button>
          <button style={C.linkBtn} onClick={onLogout}>
            退出
          </button>
        </div>
      </div>
      {error && <div style={C.banner}>{error}</div>}
      {view === "admin" && canDelete ? (
        <AdminPanel
          token={tokens.access_token}
          orgId={orgId}
          canConfigure={canDelete}
          isOrgAdmin={canDelete}
          userEmail={meUser?.email ?? ""}
          meUserId={meUser?.id ?? ""}
          myRole={role}
        />
      ) : view === "ops" ? (
        <OpsPanel token={tokens.access_token} orgId={orgId} />
      ) : (
      <div style={C.workspace}>
        {/* sessions sidebar */}
        <aside style={C.sidebar}>
          <div style={C.orgRow}>
            当前组织
            {meData && meData.memberships.length > 1 && (
              <select
                style={C.orgSelect}
                value={orgId}
                onChange={(e) => setOrgId(e.target.value)}
              >
                {meData.memberships.map((m) => (
                  <option key={m.organization_id} value={m.organization_id}>
                    {m.organization_name}（{memberLabel(m.role)}）
                  </option>
                ))}
              </select>
            )}
          </div>
          <button style={C.newBtn} onClick={create} disabled={!canWrite || !orgId}>
            + 新建会话
          </button>
          <div style={C.sessionList}>
            {sessions.map((s) => (
              <div
                key={s.id}
                style={{ ...C.sessionItem, ...(s.id === sessionId ? C.sessionItemActive : null) }}
                onClick={() => setSessionId(s.id)}
              >
                <div style={C.sessionTitle}>{s.title || "未命名会话"}</div>
                <div style={C.sessionPreview}>
                  {s.last_message_preview || "暂无消息"}
                </div>
              </div>
            ))}
            {sessions.length === 0 && (
              <div style={{ padding: 16, fontSize: 13, color: "#8a919f" }}>还没有会话，点击上方按钮开始。</div>
            )}
          </div>
        </aside>

        {/* chat panel */}
        <main style={C.main}>
          {sessionId ? (
            <>
              <div style={C.chatHeader}>
                <span>{sessions.find((s) => s.id === sessionId)?.title || "对话"}</span>
                {canDelete && (
                  <button style={C.dangerBtn} onClick={removeSession}>
                    删除会话
                  </button>
                )}
              </div>
              <div style={C.messageList} ref={listRef}>
                {messages.length === 0 && !busy && (
                  <div style={C.empty}>
                    向助手提问吧，例如：“P-201 最近有哪些未关闭的工单？”
                  </div>
                )}
                {messages.map((m) => (
                  <MessageRow key={m.id} message={m} mine={m.user_id === meUser?.id} canWrite={canWrite} onConfirm={confirmText} />
                ))}
                {busy && (
                  <div style={C.bubbleRow}>
                    <div style={{ ...C.bubble, color: "#8a919f" }}>助手思考中…</div>
                  </div>
                )}
              </div>
              <div style={C.composer}>
                <textarea
                  style={C.textarea}
                  value={draft}
                  disabled={!canWrite}
                  placeholder={canWrite ? "输入消息，Enter 发送，Shift+Enter 换行" : "当前角色为只读，不能发送消息"}
                  onChange={(e) => setDraft(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && !e.shiftKey) {
                      e.preventDefault();
                      void send(draft);
                    }
                  }}
                />
                <button style={C.sendBtn} disabled={!canWrite || busy || !draft.trim()} onClick={() => void send(draft)}>
                  发送
                </button>
              </div>
            </>
          ) : (
            <div style={C.empty}>
              {sessions.length === 0
                ? "请先在左侧创建一个会话"
                : "请选择左侧会话，或新建一个会话"}
            </div>
          )}
        </main>
      </div>
      )}
    </div>
  );
}

function useMemoMembership(data: Me | null, orgId: string): Membership | null {
  if (!data || !orgId) return null;
  return data.memberships.find((m) => m.organization_id === orgId) ?? null;
}

/* ------------------------------- MessageRow --------------------------------- */

function MessageRow({
  message: m,
  mine,
  canWrite,
  onConfirm,
}: {
  message: Message;
  mine: boolean;
  canWrite: boolean;
  onConfirm: (confirm: boolean) => void;
}) {
  const bubbleStyle = {
    ...C.bubble,
    ...(m.role === "user" && mine ? C.bubbleUser : null),
    ...(m.kind === "notice" ? C.bubbleNotice : null),
    ...(m.kind === "error" ? C.bubbleError : null),
  };
  const tag = m.kind === "notice" ? "提示" : m.kind === "error" ? "错误" : "";
  const sender = m.role === "user" ? m.sender_name || "我" : "双安助手";
  const when = (m.created_at || "").slice(0, 16).replace("T", " ");

  return (
    <div style={{ ...C.bubbleRow, ...(m.role === "user" && mine ? C.bubbleRowUser : null) }}>
      <div style={C.meta}>
        {sender} · {when}
      </div>
      <div style={bubbleStyle}>
        {tag ? `[${tag}] ` : ""}
        {m.content}
      </div>
      {m.role === "assistant" && m.requires_confirmation && canWrite && (
        <div style={C.confirmRow}>
          <button style={{ ...C.confirmBtn, ...C.confirmYes }} onClick={() => onConfirm(true)}>
            批准执行
          </button>
          <button style={{ ...C.confirmBtn, ...C.confirmNo }} onClick={() => onConfirm(false)}>
            拒绝
          </button>
        </div>
      )}
      {m.role === "assistant" && m.citations && m.citations.length > 0 && (
        <div style={{ fontSize: 11, color: "#9aa2ae", marginTop: 4 }}>
          引用：{m.citations.map((c) => c.source || c.quote).filter(Boolean).join("；")}
        </div>
      )}
    </div>
  );
}

/* ---------------------------- ConnectorsPanel ------------------------------- */

function ConnectorsPanel({
  token,
  orgId,
  canConfigure,
}: {
  token: string;
  orgId: string;
  canConfigure: boolean;
}) {
  const [catalog, setCatalog] = useState<CatalogItem[]>([]);
  const [rows, setRows] = useState<Connector[]>([]);
  const [showNew, setShowNew] = useState(false);
  const [name, setName] = useState("");
  const [type, setType] = useState("generic_cmms");
  const [settingsText, setSettingsText] = useState("{}");
  const [results, setResults] = useState<Record<string, { ok: boolean; message: string }>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const load = (quiet = false) =>
    Promise.all([connectorCatalog(token, orgId), listConnectors(token, orgId)])
      .then(([c, r]) => {
        setCatalog(c);
        setRows(r);
        if (r.length > 0 && r[0]) {
          setResults((prev) => {
            const fresh = { ...prev };
            for (const id of Object.keys(fresh)) {
              if (!r.some((x) => x.id === id)) delete fresh[id];
            }
            return fresh;
          });
        }
      })
      .catch((err) => {
        if (!quiet) setError(err instanceof ApiError ? err.message : String(err));
      });

  useEffect(() => {
    setError("");
    setNotice("");
    if (orgId) void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [orgId]);

  const typeMeta = (t: string): CatalogItem | undefined => catalog.find((c) => c.connector_type === t);

  const submitCreate = async () => {
    if (!name.trim() || busy) return;
    let settings: Record<string, unknown>;
    try {
      settings = JSON.parse(settingsText || "{}") as Record<string, unknown>;
    } catch {
      setError("设置必须是合法的 JSON");
      return;
    }
    setBusy(true);
    setError("");
    try {
      await createConnector(token, orgId, {
        name: name.trim(),
        connector_type: type,
        settings,
        enabled: true,
      });
      setName("");
      setSettingsText("{}");
      setShowNew(false);
      setNotice("连接器已创建。");
      await load(true);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const runTest = async (id: string) => {
    setError("");
    setResults((prev) => ({ ...prev, [id]: { ok: true, message: "测试中…" } }));
    try {
      const res = await testConnector(token, orgId, id);
      setResults((prev) => ({ ...prev, [id]: res }));
    } catch (err) {
      setResults((prev) => ({
        ...prev,
        [id]: { ok: false, message: err instanceof ApiError ? err.message : String(err) },
      }));
    }
  };

  const toggleEnabled = async (row: Connector) => {
    try {
      await updateConnector(token, orgId, row.id, { enabled: !row.enabled });
      await load(true);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : String(err));
    }
  };

  const removeRow = async (row: Connector) => {
    if (!window.confirm(`确定删除连接器「${row.name}」吗？`)) return;
    try {
      await deleteConnector(token, orgId, row.id);
      setNotice(`连接器「${row.name}」已删除。`);
      await load(true);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : String(err));
    }
  };

  const styles = {
    wrap: { flex: 1, overflowY: "auto", padding: 18 } as React.CSSProperties,
    head: { display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 12 } as React.CSSProperties,
    title: { fontSize: 15, fontWeight: 600 } as React.CSSProperties,
    card: { background: "#fff", borderRadius: 10, border: "1px solid #e3e8ef", padding: "12px 14px", marginBottom: 10 } as React.CSSProperties,
    row: { display: "flex", alignItems: "center", gap: 12, flexWrap: "wrap" as const },
    name: { fontWeight: 600, fontSize: 14 } as React.CSSProperties,
    tag: { fontSize: 11, color: "#1f6feb", background: "#eaf2ff", borderRadius: 999, padding: "2px 8px" } as React.CSSProperties,
    muted: { fontSize: 12, color: "#8a919f" } as React.CSSProperties,
    smallBtn: { border: "1px solid #d3d9e2", background: "#fff", borderRadius: 7, padding: "4px 10px", fontSize: 12, cursor: "pointer" } as React.CSSProperties,
    ok: { color: "#14824d", fontSize: 12 } as React.CSSProperties,
    bad: { color: "#d93025", fontSize: 12 } as React.CSSProperties,
    formCard: { background: "#fff", border: "1px dashed #c7d2e0", borderRadius: 10, padding: 14, marginBottom: 12 } as React.CSSProperties,
    formGrid: { display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10, marginBottom: 10 } as React.CSSProperties,
    area: { width: "100%", boxSizing: "border-box", fontFamily: "monospace", fontSize: 12, border: "1px solid #d3d9e2", borderRadius: 8, padding: 8, minHeight: 90 } as React.CSSProperties,
  };

  return (
    <div style={styles.wrap}>
      <div style={styles.head}>
        <div style={styles.title}>连接器配置（当前组织）</div>
        {canConfigure && !showNew && (
          <button style={C.newBtn} onClick={() => setShowNew(true)}>
            + 新建连接器
          </button>
        )}
      </div>
      {error && <div style={C.banner}>{error}</div>}
      {notice && <div style={{ ...C.banner, background: "#e8f5ee", color: "#14824d", borderColor: "#a9dcc0" }}>{notice}</div>}

      {showNew && canConfigure && (
        <div style={styles.formCard}>
          <div style={styles.formGrid}>
            <div>
              <label style={C.label}>名称</label>
              <input style={C.input} value={name} onChange={(e) => setName(e.target.value)} placeholder="例如：上海化工 CMMS" />
            </div>
            <div>
              <label style={C.label}>类型</label>
              <select
                style={C.input}
                value={type}
                onChange={(e) => {
                  setType(e.target.value);
                  const meta = typeMeta(e.target.value);
                  setSettingsText(meta?.connector_type === "generic_cmms" ? '{"data_dir": ""}' : "{}");
                }}
              >
                {catalog.map((c) => (
                  <option key={c.connector_type} value={c.connector_type}>
                    {c.label}
                    {c.asset_capable ? "（资产源）" : ""}
                  </option>
                ))}
              </select>
            </div>
          </div>
          <label style={C.label}>设置（JSON；token/secret/api_key 等字段将加密存储）</label>
          <textarea style={styles.area} value={settingsText} onChange={(e) => setSettingsText(e.target.value)} />
          <div style={{ display: "flex", gap: 8, marginTop: 8 }}>
            <button style={C.primaryBtn} disabled={busy} onClick={() => void submitCreate()}>
              {busy ? "保存中…" : "保存连接器"}
            </button>
            <button style={styles.smallBtn} onClick={() => setShowNew(false)}>
              取消
            </button>
          </div>
        </div>
      )}

      {rows.length === 0 && !showNew && (
        <div style={{ color: "#8a919f", fontSize: 13, padding: "18px 4px" }}>
          尚未配置连接器。{canConfigure ? "点击右上角新建；资产连接器（CMMS）将自动注入对话 Agent。" : ""}
        </div>
      )}

      {rows.map((row) => {
        const meta = typeMeta(row.connector_type);
        const test = results[row.id];
        return (
          <div style={styles.card} key={row.id}>
            <div style={{ ...styles.row, justifyContent: "space-between" }}>
              <div>
                <span style={styles.name}>{row.name}</span>{" "}
                <span style={styles.tag}>{meta?.label ?? row.connector_type}</span>
                {row.is_primary && <span style={{ ...styles.tag, marginLeft: 4, background: "#e8f5ee", color: "#14824d" }}>主资产源</span>}
                {!row.enabled && <span style={{ ...styles.tag, marginLeft: 4, background: "#f3f4f6", color: "#5a6472" }}>已停用</span>}
              </div>
              {canConfigure && (
                <div style={{ display: "flex", gap: 6 }}>
                  <button style={styles.smallBtn} onClick={() => void runTest(row.id)}>
                    测试连接
                  </button>
                  <button style={styles.smallBtn} onClick={() => void toggleEnabled(row)}>
                    {row.enabled ? "停用" : "启用"}
                  </button>
                  <button style={C.dangerBtn} onClick={() => void removeRow(row)}>
                    删除
                  </button>
                </div>
              )}
            </div>
            <div style={{ ...styles.muted, marginTop: 6 }}>
              类型 {row.connector_type} · 设置（机密已脱敏）：
              <code style={{ marginLeft: 4 }}>{JSON.stringify(row.settings)}</code>
            </div>
            {test && (
              <div style={{ marginTop: 6 }}>
                <span style={test.ok ? styles.ok : styles.bad}>
                  {test.ok ? "✓ " : "✗ "} {test.message}
                </span>
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}

/* ------------------------------ LLMPanel 模型设置 ----------------------------- */

const LLM_FIELD_HINTS: Record<string, { api?: string; base?: string }> = {
  ollama: { base: "http://localhost:11434" },
  openai_compat: { api: "sk-…", base: "https://api.deepseek.com" },
};

// One-click quick-fill for well-known OpenAI-compatible online endpoints.
const KNOWN_ENDPOINTS: { label: string; url: string; model: string }[] = [
  { label: "DeepSeek 官方", url: "https://api.deepseek.com", model: "deepseek-chat" },
  { label: "通义千问 · DashScope", url: "https://dashscope.aliyuncs.com/compatible-mode/v1", model: "qwen-plus" },
  { label: "OpenAI 官方", url: "https://api.openai.com/v1", model: "gpt-4o-mini" },
];

const KNOWN_MODELS = ["deepseek-chat", "deepseek-reasoner", "qwen-plus", "qwen-max", "gpt-4o-mini"];

function LLMPanel({
  token,
  orgId,
  canConfigure,
}: {
  token: string;
  orgId: string;
  canConfigure: boolean;
}) {
  const [meta, setMeta] = useState<LlmProviderMeta[]>([]);
  const [configured, setConfigured] = useState<LlmConfig | null>(null);
  const [active, setActive] = useState({ provider: "", model: "", source: "none", global: "" });
  const [provider, setProvider] = useState("ollama");
  const [model, setModel] = useState("");
  const [apiKey, setApiKey] = useState("");
  const [baseUrl, setBaseUrl] = useState("");
  const [enabled, setEnabled] = useState(false);
  const [test, setTest] = useState<{ ok: boolean; message: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const metaOf = (p: string): LlmProviderMeta | undefined => meta.find((m) => m.provider === p);
  const hints = LLM_FIELD_HINTS[provider] ?? {};

  const applyStatus = (st: LlmStatus) => {
    setConfigured(st.configured);
    setActive({
      provider: st.active_provider,
      model: st.active_model,
      source: st.active_source,
      global: st.global_default,
    });
    // Legacy rows saved as the hidden "deepseek" preset are surfaced through
    // the unified online entry with the official endpoint pre-filled.
    const legacyDeepseek = st.configured?.provider === "deepseek";
    setProvider(legacyDeepseek ? "openai_compat" : (st.configured?.provider ?? "ollama"));
    setModel(st.configured?.model ?? "");
    setApiKey(st.configured?.api_key ?? "");
    setBaseUrl(
      legacyDeepseek && !st.configured?.base_url
        ? "https://api.deepseek.com"
        : (st.configured?.base_url ?? ""),
    );
    setEnabled(st.configured?.enabled ?? false);
  };

  const load = async () => {
    try {
      const [cat, st] = await Promise.all([llmCatalog(token, orgId), llmStatus(token, orgId)]);
      setMeta(cat);
      applyStatus(st);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : String(err));
    }
  };

  useEffect(() => {
    setError("");
    setNotice("");
    if (orgId) void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [orgId]);

  // For local Ollama there is nothing to keep secret — never carry a leftover
  // cloud key around when the provider switches.
  const payload = (): LlmConfigInput => ({
    provider,
    model,
    base_url: baseUrl,
    enabled,
    api_key: provider === "ollama" ? "" : apiKey,
  });

  const save = async () => {
    if (!canConfigure || busy) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await saveLlmConfig(token, orgId, payload());
      await load();
      setNotice("已保存：模型配置已更新，对话 Agent 将在下次会话使用新配置。");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const runTest = async () => {
    if (!canConfigure || busy) return;
    setBusy(true);
    setError("");
    setTest({ ok: true, message: "测试中…" });
    try {
      const res = await testLlm(token, orgId, payload());
      setTest(res);
    } catch (err) {
      setTest({ ok: false, message: err instanceof ApiError ? err.message : String(err) });
    } finally {
      setBusy(false);
    }
  };

  const styles = {
    wrap: { flex: 1, overflowY: "auto", padding: 18 } as React.CSSProperties,
    head: { display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 12, gap: 10 } as React.CSSProperties,
    title: { fontSize: 15, fontWeight: 600 } as React.CSSProperties,
    chip: { fontSize: 12, padding: "4px 10px", borderRadius: 999, background: "#eaf2ff", color: "#1f6feb" } as React.CSSProperties,
    chipOk: { background: "#e8f5ee", color: "#14824d" } as React.CSSProperties,
    chipWarn: { background: "#fff4e5", color: "#9a6700" } as React.CSSProperties,
    card: { background: "#fff", borderRadius: 10, border: "1px solid #e3e8ef", padding: 16, maxWidth: 640 } as React.CSSProperties,
    grid: { display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10, marginBottom: 10 } as React.CSSProperties,
    full: { marginBottom: 10 } as React.CSSProperties,
    muted: { fontSize: 12, color: "#8a919f", marginTop: 6 } as React.CSSProperties,
    smallBtn: { border: "1px solid #d3d9e2", background: "#fff", borderRadius: 7, padding: "6px 14px", fontSize: 12, cursor: "pointer" } as React.CSSProperties,
    quickChip: { border: "1px solid #c9d6ea", background: "#f6f9ff", color: "#1f6feb", borderRadius: 999, padding: "3px 10px", fontSize: 12, cursor: "pointer" } as React.CSSProperties,
    ok: { color: "#14824d", fontSize: 13 } as React.CSSProperties,
    bad: { color: "#d93025", fontSize: 13 } as React.CSSProperties,
  };

  const activeChip = (() => {
    if (active.source === "org")
      return <span style={{ ...styles.chip, ...styles.chipOk }}>当前生效：{active.model}（组织配置）</span>;
    if (active.source === "global")
      return <span style={{ ...styles.chip, ...styles.chipWarn }}>当前生效：{active.model}（全局默认，组织配置可覆盖）</span>;
    return <span style={{ ...styles.chip, ...styles.chipWarn }}>尚未配置模型——对话时将提示未接入 LLM</span>;
  })();

  return (
    <div style={styles.wrap}>
      <div style={styles.head}>
        <div style={styles.title}>模型设置（当前组织）</div>
        {activeChip}
      </div>
      {error && <div style={C.banner}>{error}</div>}
      {notice && <div style={{ ...C.banner, background: "#e8f5ee", color: "#14824d", borderColor: "#a9dcc0" }}>{notice}</div>}
      {!canConfigure && (
        <div style={{ ...C.banner, background: "#f3f4f6", color: "#5a6472", borderColor: "#e3e8ef" }}>
          当前角色为只读，模型设置为只读视图。
        </div>
      )}

      <div style={styles.card}>
        <div style={styles.grid}>
          <div>
            <label style={C.label}>提供商</label>
            <select
              style={C.input}
              value={provider}
              disabled={!canConfigure}
              onChange={(e) => {
                const p = e.target.value;
                setProvider(p);
                setTest(null);
                // Without a saved row keep the form clean; the quick-fill
                // chips below Base URL populate the endpoint in one click.
                if (!configured) {
                  setApiKey("");
                  setModel("");
                  setBaseUrl("");
                }
              }}
            >
              {meta.map((m) => (
                <option key={m.provider} value={m.provider}>
                  {m.label}
                </option>
              ))}
            </select>
            <div style={styles.muted}>{metaOf(provider)?.description}</div>
          </div>
          <div>
            <label style={C.label}>模型名称</label>
            <input
              style={C.input}
              value={model}
              disabled={!canConfigure}
              list={provider === "openai_compat" ? "llm-model-suggestions" : undefined}
              placeholder={metaOf(provider)?.model_hint ? `如 ${metaOf(provider)?.model_hint}` : ""}
              onChange={(e) => setModel(e.target.value)}
            />
            {provider === "openai_compat" && (
              <datalist id="llm-model-suggestions">
                {KNOWN_MODELS.map((m) => (
                  <option key={m} value={m} />
                ))}
              </datalist>
            )}
            <div style={styles.muted}>仅填模型名，勿带提供商前缀。</div>
          </div>
        </div>

        {provider !== "ollama" && (
          <div style={styles.full}>
            <label style={C.label}>API Key（加密存储，绝不回显明文）</label>
            <input
              style={C.input}
              type="password"
              value={apiKey}
              disabled={!canConfigure}
              placeholder={hints.api ?? ""}
              onChange={(e) => setApiKey(e.target.value)}
            />
          </div>
        )}
        {(metaOf(provider)?.needs_base_url ?? false) && (
          <div style={styles.full}>
            <label style={C.label}>Base URL</label>
            <input
              style={C.input}
              value={baseUrl}
              disabled={!canConfigure}
              list="llm-endpoint-presets"
              placeholder={hints.base ?? "https://…"}
              onChange={(e) => setBaseUrl(e.target.value)}
            />
            <datalist id="llm-endpoint-presets">
              {KNOWN_ENDPOINTS.map((e) => (
                <option key={e.url} value={e.url}>
                  {e.label}
                </option>
              ))}
            </datalist>
            {provider === "openai_compat" && (
              <div style={{ display: "flex", gap: 6, flexWrap: "wrap", marginTop: 6 }}>
                {KNOWN_ENDPOINTS.map((e) => (
                  <button
                    type="button"
                    key={e.url}
                    style={styles.quickChip}
                    disabled={!canConfigure}
                    onClick={() => {
                      setBaseUrl(e.url);
                      if (!model.trim()) setModel(e.model);
                    }}
                  >
                    {e.label}
                  </button>
                ))}
              </div>
            )}
          </div>
        )}

        <label style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 13, marginBottom: 12, cursor: "pointer" }}>
          <input
            type="checkbox"
            checked={enabled}
            disabled={!canConfigure}
            onChange={(e) => setEnabled(e.target.checked)}
          />
          启用该模型（用于本组织对话 Agent）
        </label>

        {test && (
          <div style={{ marginBottom: 10 }}>
            <span style={test.ok ? styles.ok : styles.bad}>
              {test.ok ? "✓ " : "✗ "} {test.message}
            </span>
          </div>
        )}
        {canConfigure && (
          <div style={{ display: "flex", gap: 10 }}>
            <button style={{ ...C.primaryBtn, width: "auto", padding: "9px 22px" }} disabled={busy} onClick={() => void save()}>
              {busy ? "保存中…" : "保存配置"}
            </button>
            <button style={styles.smallBtn} disabled={busy} onClick={() => void runTest()}>
              测试连接
            </button>
          </div>
        )}
      </div>
    </div>
  );
}

/* ----------------------------- AdminPanel 组织管理 --------------------------- */

type AdminTab = "members" | "connectors" | "models" | "monitor";

const ADMIN_TABS: { key: AdminTab; label: string }[] = [
  { key: "members", label: "成员" },
  { key: "connectors", label: "连接器" },
  { key: "models", label: "模型" },
  { key: "monitor", label: "监控" },
];

function AdminPanel({
  token,
  orgId,
  canConfigure,
  isOrgAdmin,
  userEmail,
  meUserId,
  myRole,
}: {
  token: string;
  orgId: string;
  canConfigure: boolean;
  isOrgAdmin: boolean;
  userEmail: string;
  meUserId: string;
  myRole: string;
}) {
  const [tab, setTab] = useState<AdminTab>("members");
  const st = {
    bar: { background: "#fff", borderBottom: "1px solid #e3e8ef", padding: "6px 18px", display: "flex", alignItems: "center", gap: 8, flexShrink: 0 } as React.CSSProperties,
    title: { fontSize: 14, fontWeight: 600, marginRight: 8 } as React.CSSProperties,
    tab: { border: "1px solid #d3d9e2", background: "#fff", borderRadius: 8, padding: "5px 14px", fontSize: 13, cursor: "pointer" } as React.CSSProperties,
    tabOn: { background: "#1f6feb", color: "#fff", borderColor: "#1f6feb" } as React.CSSProperties,
  };
  return (
    <div style={{ flex: 1, display: "flex", flexDirection: "column", minHeight: 0 }}>
      <div style={st.bar}>
        <div style={st.title}>组织管理</div>
        {ADMIN_TABS.map((t) => (
          <button
            key={t.key}
            style={{ ...st.tab, ...(tab === t.key ? st.tabOn : null) }}
            onClick={() => setTab(t.key)}
          >
            {t.label}
          </button>
        ))}
      </div>
      {tab === "members" && (
        <MembersPanel token={token} orgId={orgId} meUserId={meUserId} myRole={myRole} />
      )}
      {tab === "connectors" && (
        <ConnectorsPanel token={token} orgId={orgId} canConfigure={canConfigure} />
      )}
      {tab === "models" && <LLMPanel token={token} orgId={orgId} canConfigure={canConfigure} />}
      {tab === "monitor" && (
        <MonitorPanel token={token} orgId={orgId} isOrgAdmin={isOrgAdmin} userEmail={userEmail} />
      )}
    </div>
  );
}

/* ----------------------------- MembersPanel ---------------------------------- */

const ROLE_OPTIONS: { key: string; label: string }[] = [
  { key: "owner", label: "管理员（创建者）" },
  { key: "admin", label: "管理员" },
  { key: "member", label: "成员" },
  { key: "viewer", label: "只读" },
];

/** Friendly role name for the admin panel (owner = 管理员（创建者）). */
function roleLabel(role: string): string {
  return ROLE_OPTIONS.find((r) => r.key === role)?.label ?? memberLabel(role);
}

function MembersPanel({
  token,
  orgId,
  meUserId,
  myRole,
}: {
  token: string;
  orgId: string;
  meUserId: string;
  myRole: string;
}) {
  const [rows, setRows] = useState<MemberRow[]>([]);
  const [invites, setInvites] = useState<InviteRow[]>([]);
  const [openReg, setOpenReg] = useState(false);
  const [email, setEmail] = useState("");
  const [inviteRole, setInviteRole] = useState("member");
  const [inviteLink, setInviteLink] = useState("");
  const [resetCard, setResetCard] = useState<{ name: string; url: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const myRank = ROLE_RANK[myRole] ?? 0;

  const load = async () => {
    try {
      const [m, i, org] = await Promise.all([
        listMembers(token, orgId),
        listInvites(token, orgId),
        orgDetail(token, orgId),
      ]);
      setRows(m);
      setInvites(i);
      setOpenReg(org.open_registration);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : String(err));
    }
  };

  useEffect(() => {
    setError("");
    setNotice("");
    setResetCard(null);
    if (orgId) void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [orgId]);

  const toggleOpenRegistration = async (next: boolean) => {
    setBusy(true);
    setError("");
    try {
      const org = await updateOrganization(token, orgId, { open_registration: next });
      setOpenReg(org.open_registration);
      setNotice(next ? "已开启开放注册：新用户注册时可直接加入本组织（普通成员）。" : "已关闭开放注册。");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  // Roles an admin may assign: 管理员 / 成员 / 只读, never above their own rank.
  const assignable = ROLE_OPTIONS.filter(
    (r) => r.key !== "owner" && (ROLE_RANK[r.key] ?? 0) <= myRank,
  );
  const inviteRoles = ROLE_OPTIONS.filter(
    (r) => r.key !== "owner" && (ROLE_RANK[r.key] ?? 0) <= myRank,
  );

  const canEdit = (m: MemberRow): boolean => {
    if (m.user_id === meUserId) return false;
    if (m.role === "owner") return false; // creator stays out of simplified role editing
    const targetRank = ROLE_RANK[m.role] ?? 0;
    if (targetRank > myRank) return false;
    return true;
  };

  const changeRole = async (m: MemberRow, role: string) => {
    setBusy(true);
    setError("");
    try {
      await changeMemberRole(token, orgId, m.user_id, role as MemberRow["role"]);
      setNotice(`已将 ${m.full_name || m.email} 的角色改为「${roleLabel(role)}」。`);
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const resetPassword = async (m: MemberRow) => {
    setBusy(true);
    setError("");
    try {
      const res = await adminResetPassword(token, orgId, m.user_id);
      setNotice(res.message);
      setResetCard({ name: m.full_name || m.email, url: res.reset_url });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const remove = async (m: MemberRow) => {
    if (!window.confirm(`确定将 ${m.full_name || m.email} 移出本组织吗？`)) return;
    setBusy(true);
    setError("");
    try {
      await removeMember(token, orgId, m.user_id);
      setNotice(`已将 ${m.full_name || m.email} 移出组织。`);
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const sendInvite = async () => {
    if (!email.trim() || busy) return;
    setBusy(true);
    setError("");
    setNotice("");
    setInviteLink("");
    try {
      const inv = await createInvite(token, orgId, email.trim(), inviteRole as MemberRow["role"]);
      setEmail("");
      const link = `${window.location.origin}${window.location.pathname}?invite=${encodeURIComponent(inv.accept_token)}`;
      setInviteLink(link);
      setNotice("邀请已创建，请把下方链接发给对方。");
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const revoke = async (inv: InviteRow) => {
    if (!window.confirm(`撤销发给 ${inv.email} 的邀请吗？`)) return;
    setBusy(true);
    setError("");
    try {
      await revokeInvite(token, orgId, inv.id);
      setNotice("邀请已撤销。");
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const copyLink = async (link: string) => {
    try {
      await navigator.clipboard.writeText(link);
      setNotice("邀请链接已复制到剪贴板。");
    } catch {
      window.prompt("请手动复制邀请链接：", link);
    }
  };

  const styles = {
    wrap: { flex: 1, overflowY: "auto", padding: 18 } as React.CSSProperties,
    title: { fontSize: 15, fontWeight: 600, marginBottom: 12 } as React.CSSProperties,
    card: { background: "#fff", borderRadius: 10, border: "1px solid #e3e8ef", padding: "12px 14px", marginBottom: 12 } as React.CSSProperties,
    muted: { fontSize: 12, color: "#8a919f", marginTop: 6 } as React.CSSProperties,
    smallBtn: { border: "1px solid #d3d9e2", background: "#fff", borderRadius: 7, padding: "4px 10px", fontSize: 12, cursor: "pointer" } as React.CSSProperties,
    table: { width: "100%", borderCollapse: "collapse", fontSize: 13 } as React.CSSProperties,
    th: { textAlign: "left", borderBottom: "1px solid #e3e8ef", padding: "8px 6px", color: "#5a6472", fontWeight: 600 } as React.CSSProperties,
    td: { borderBottom: "1px solid #f1f3f6", padding: "8px 6px" } as React.CSSProperties,
    tag: { fontSize: 11, background: "#eaf2ff", color: "#1f6feb", borderRadius: 999, padding: "2px 8px" } as React.CSSProperties,
    ok: { color: "#14824d" } as React.CSSProperties,
    bad: { color: "#d93025" } as React.CSSProperties,
  };

  return (
    <div style={styles.wrap}>
      <div style={styles.title}>成员与角色</div>
      {error && <div style={C.banner}>{error}</div>}
      {notice && <div style={{ ...C.banner, background: "#e8f5ee", color: "#14824d", borderColor: "#a9dcc0" }}>{notice}</div>}

      <div style={styles.card}>
        <label style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 13, cursor: "pointer" }}>
          <input
            type="checkbox"
            checked={openReg}
            disabled={busy}
            onChange={(e) => void toggleOpenRegistration(e.target.checked)}
          />
          允许自助注册（新用户可直接注册加入本组织为普通成员）
        </label>
        <div style={styles.muted}>开启后，注册页会出现本组织选项；关闭后新成员需通过邀请加入。</div>
      </div>

      {resetCard && (
        <div style={styles.card}>
          <div style={{ fontSize: 13 }}>
            已为 <b>{resetCard.name}</b> 生成重置链接（2 小时内有效）：
          </div>
          <div style={{ wordBreak: "break-all", background: "#f3f6fb", border: "1px solid #e3e8ef", borderRadius: 8, padding: 8, marginTop: 6 }}>
            {resetCard.url}
          </div>
          <button style={{ ...styles.smallBtn, marginTop: 6 }} onClick={() => void copyLink(resetCard.url)}>
            复制重置链接
          </button>
        </div>
      )}

      <div style={styles.card}>
        <table style={styles.table}>
          <thead>
            <tr>
              <th style={styles.th}>姓名</th>
              <th style={styles.th}>邮箱</th>
              <th style={styles.th}>角色</th>
              <th style={styles.th}></th>
            </tr>
          </thead>
          <tbody>
            {rows.map((m) => (
              <tr key={m.user_id}>
                <td style={styles.td}>
                  {m.full_name || "—"}
                  {m.user_id === meUserId && <span style={{ color: "#8a919f" }}>（我）</span>}
                </td>
                <td style={styles.td}>{m.email}</td>
                <td style={styles.td}>
                  {canEdit(m) && assignable.length > 0 ? (
                    <select
                      style={{ ...C.input, width: "auto", padding: "4px 6px" }}
                      value={assignable.some((r) => r.key === m.role) ? m.role : "member"}
                      disabled={busy}
                      onChange={(e) => void changeRole(m, e.target.value)}
                    >
                      {assignable.map((r) => (
                        <option key={r.key} value={r.key}>
                          {r.label}
                        </option>
                      ))}
                    </select>
                  ) : (
                    <span style={styles.tag}>{roleLabel(m.role)}</span>
                  )}
                </td>
                <td style={styles.td}>
                  {canEdit(m) && (
                    <div style={{ display: "flex", gap: 6, justifyContent: "flex-end" }}>
                      <button style={styles.smallBtn} disabled={busy} onClick={() => void resetPassword(m)}>
                        重置密码
                      </button>
                      <button style={C.dangerBtn} disabled={busy} onClick={() => void remove(m)}>
                        移出
                      </button>
                    </div>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div style={styles.card}>
        <div style={{ fontWeight: 600, fontSize: 14, marginBottom: 10 }}>邀请成员</div>
        <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
          <input
            style={{ ...C.input, flex: 1, minWidth: 220 }}
            type="email"
            value={email}
            placeholder="you@company.com"
            onChange={(e) => setEmail(e.target.value)}
          />
          <select
            style={{ ...C.input, width: 120 }}
            value={inviteRole}
            onChange={(e) => setInviteRole(e.target.value)}
          >
            {inviteRoles.map((r) => (
              <option key={r.key} value={r.key}>
                {r.label}
              </option>
            ))}
          </select>
          <button style={C.primaryBtn} disabled={busy || !email.trim()} onClick={() => void sendInvite()}>
            {busy ? "请稍候…" : "生成邀请链接"}
          </button>
        </div>
        {inviteLink && (
          <div style={{ ...styles.muted, marginTop: 8 }}>
            <div style={{ wordBreak: "break-all", background: "#f3f6fb", border: "1px solid #e3e8ef", borderRadius: 8, padding: 8 }}>
              {inviteLink}
            </div>
            <button style={{ ...styles.smallBtn, marginTop: 6 }} onClick={() => void copyLink(inviteLink)}>
              复制邀请链接
            </button>
          </div>
        )}
        <div style={styles.muted}>对方打开链接创建账号后即自动加入本组织（无需再次输入邮箱）。</div>

        {invites.length > 0 && (
          <table style={{ ...styles.table, marginTop: 12 }}>
            <thead>
              <tr>
                <th style={styles.th}>邮箱</th>
                <th style={styles.th}>角色</th>
                <th style={styles.th}>状态</th>
                <th style={styles.th}></th>
              </tr>
            </thead>
            <tbody>
              {invites.map((inv) => (
                <tr key={inv.id}>
                  <td style={styles.td}>{inv.email}</td>
                  <td style={styles.td}>{roleLabel(inv.role)}</td>
                  <td style={styles.td}>
                    {inv.accepted_at ? (
                      <span style={styles.ok}>已加入</span>
                    ) : inv.expires_at && inv.expires_at < new Date().toISOString() ? (
                      <span style={styles.bad}>已过期</span>
                    ) : (
                      <span style={styles.muted}>待接受（{String(inv.expires_at).slice(0, 10)} 截止）</span>
                    )}
                  </td>
                  <td style={styles.td}>
                    {!inv.accepted_at && (
                      <button style={C.dangerBtn} disabled={busy} onClick={() => void revoke(inv)}>
                        撤销
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}

/* --------------------------------- OpsPanel --------------------------------- */

type OpsTab = "overview" | "assets" | "work_orders" | "spare_parts" | "alerts";

const OPS_TABS: { key: OpsTab; label: string }[] = [
  { key: "overview", label: "概览" },
  { key: "assets", label: "设备" },
  { key: "work_orders", label: "工单" },
  { key: "spare_parts", label: "备件" },
  { key: "alerts", label: "预警" },
];

function OpsPanel({ token, orgId }: { token: string; orgId: string }) {
  const [tab, setTab] = useState<OpsTab>("overview");
  const [overview, setOverview] = useState<OpsOverview | null>(null);
  const [assets, setAssets] = useState<AssetRow[]>([]);
  const [assetTotal, setAssetTotal] = useState(0);
  const [wos, setWos] = useState<WoRow[]>([]);
  const [woTotal, setWoTotal] = useState(0);
  const [spares, setSpares] = useState<SpareRow[]>([]);
  const [spareTotal, setSpareTotal] = useState(0);
  const [alertItems, setAlertItems] = useState<AlertItem[]>([]);
  const [detail, setDetail] = useState<AssetDetail | null>(null);
  const [searchInput, setSearchInput] = useState("");
  const [search, setSearch] = useState("");
  const [woStatus, setWoStatus] = useState("open");
  const [belowReorder, setBelowReorder] = useState(false);
  const [err, setErr] = useState("");
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!orgId) return;
    let cancelled = false;
    setLoading(true);
    setErr("");
    const run = async () => {
      try {
        if (tab === "overview") {
          const data = await opsOverview(token, orgId);
          if (!cancelled) setOverview(data);
        } else if (tab === "assets") {
          const data = await opsAssets(token, orgId, { search, limit: 200 });
          if (!cancelled) {
            setAssets(data.assets);
            setAssetTotal(data.total);
          }
        } else if (tab === "work_orders") {
          const data = await opsWorkOrders(token, orgId, { status: woStatus, limit: 200 });
          if (!cancelled) {
            setWos(data.work_orders);
            setWoTotal(data.total);
          }
        } else if (tab === "spare_parts") {
          const data = await opsSpareParts(token, orgId, { below_reorder: belowReorder });
          if (!cancelled) {
            setSpares(data.spare_parts);
            setSpareTotal(data.total);
          }
        } else {
          const data = await opsAlerts(token, orgId);
          if (!cancelled) setAlertItems(data.alerts);
        }
      } catch (error) {
        if (!cancelled) setErr(error instanceof ApiError ? error.message : String(error));
      } finally {
        if (!cancelled) setLoading(false);
      }
    };
    void run();
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [orgId, tab, search, woStatus, belowReorder]);

  const openDetail = async (assetId: string) => {
    setDetail(null);
    try {
      setDetail(await opsAsset(token, orgId, assetId));
    } catch (error) {
      setErr(error instanceof ApiError ? error.message : String(error));
    }
  };

  const t = (s: string) => {
    const map: Record<string, string> = { high: "高危", low: "低", medium: "中", open: "未关闭", completed: "已完成", closed: "已关闭", running: "运行", stopped: "停机" };
    return map[s.toLowerCase()] ?? s;
  };
  const pill = (text: string, danger = false) =>
    text ? <span style={{ fontSize: 11, background: danger ? "#fdecea" : "#eaf2ff", color: danger ? "#d93025" : "#1f6feb", borderRadius: 999, padding: "2px 8px", marginLeft: 6 }}>{t(text)}</span> : null;

  const st = {
    wrap: { flex: 1, overflowY: "auto", padding: 18 } as React.CSSProperties,
    head: { display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 12, gap: 12, flexWrap: "wrap" as const },
    tabs: { display: "flex", gap: 6 } as React.CSSProperties,
    tabBtn: { border: "1px solid #d3d9e2", background: "#fff", borderRadius: 8, padding: "6px 14px", fontSize: 13, cursor: "pointer" } as React.CSSProperties,
    tabOn: { background: "#1f6feb", color: "#fff", borderColor: "#1f6feb" } as React.CSSProperties,
    kpis: { display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(140px, 1fr))", gap: 10, marginBottom: 14 } as React.CSSProperties,
    kpi: { background: "#fff", borderRadius: 10, border: "1px solid #e3e8ef", padding: "12px 14px" } as React.CSSProperties,
    num: { fontSize: 24, fontWeight: 700 } as React.CSSProperties,
    kname: { fontSize: 12, color: "#8a919f", marginTop: 2 } as React.CSSProperties,
    panel: { background: "#fff", borderRadius: 10, border: "1px solid #e3e8ef" } as React.CSSProperties,
    table: { width: "100%", borderCollapse: "collapse", fontSize: 13 } as React.CSSProperties,
    th: { textAlign: "left", padding: "8px 12px", borderBottom: "1px solid #eef1f5", color: "#8a919f", fontSize: 12, fontWeight: 600 } as React.CSSProperties,
    td: { padding: "8px 12px", borderBottom: "1px solid #eef1f5" } as React.CSSProperties,
    clickable: { color: "#1f6feb", cursor: "pointer" } as React.CSSProperties,
    subtitle: { fontSize: 13, color: "#5a6472", margin: "14px 0 8px" } as React.CSSProperties,
    empty: { color: "#8a919f", fontSize: 13, padding: 20, textAlign: "center" as const },
    detail: { background: "#fff", border: "1px solid #d3d9e2", borderRadius: 10, padding: 14, marginBottom: 12 } as React.CSSProperties,
    boxRow: { display: "flex", gap: 10, flexWrap: "wrap" as const } as React.CSSProperties,
    chip: { background: "#f6f8fa", borderRadius: 8, padding: "8px 12px", fontSize: 12 } as React.CSSProperties,
  };

  const kpi = (n: number, label: string, danger = false) => (
    <div style={st.kpi}>
      <div style={{ ...st.num, ...(danger ? { color: "#d93025" } : null) }}>{n}</div>
      <div style={st.kname}>{label}</div>
    </div>
  );

  return (
    <div style={st.wrap}>
      <div style={st.head}>
        <div style={st.tabs}>
          {OPS_TABS.map((o) => (
            <button
              key={o.key}
              style={{ ...st.tabBtn, ...(tab === o.key ? st.tabOn : null) }}
              onClick={() => setTab(o.key)}
            >
              {o.label}
            </button>
          ))}
        </div>
        {tab === "assets" && (
          <form
            style={{ display: "flex", gap: 8 }}
            onSubmit={(e) => {
              e.preventDefault();
              setSearch(searchInput.trim());
            }}
          >
            <input style={C.input} value={searchInput} onChange={(e) => setSearchInput(e.target.value)} placeholder="搜索设备 ID/名称/位置，回车" />
            <button type="submit" style={st.tabBtn}>搜索</button>
          </form>
        )}
        {tab === "work_orders" && (
          <select style={C.input} value={woStatus} onChange={(e) => setWoStatus(e.target.value)}>
            <option value="open">未关闭</option>
            <option value="closed">已关闭</option>
            <option value="">全部</option>
          </select>
        )}
        {tab === "spare_parts" && (
          <label style={{ fontSize: 13, display: "flex", alignItems: "center", gap: 6 }}>
            <input type="checkbox" checked={belowReorder} onChange={(e) => setBelowReorder(e.target.checked)} />
            仅显示低于再订购点
          </label>
        )}
      </div>

      {err && <div style={C.banner}>{err}</div>}
      {loading && tab !== "overview" && <div style={st.empty}>加载中…</div>}

      {tab === "overview" && overview && (
        <>
          <div style={st.kpis}>
            {kpi(overview.assets, "设备总数")}
            {kpi(overview.open_work_orders, "未关闭工单")}
            {kpi(overview.high_risk_work_orders, "高风险工单", overview.high_risk_work_orders > 0)}
            {kpi(overview.critical_assets, "A 级关键设备")}
            {kpi(overview.spare_parts, "备件种类")}
            {kpi(overview.stock_alerts, "库存预警", overview.stock_alerts > 0)}
          </div>
          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 16 }}>
            <div style={st.panel}>
              <div style={st.subtitle}>近期未关闭工单</div>
              {overview.recent_work_orders.length === 0 && <div style={st.empty}>无</div>}
              {overview.recent_work_orders.map((w) => (
                <div key={w.id} style={st.chip}>
                  {w.id} · {w.description || w.asset_id}
                  {pill(w.priority, w.priority.toLowerCase() === "high")}
                </div>
              ))}
            </div>
            <div style={st.panel}>
              <div style={st.subtitle}>设备列表前几条</div>
              {overview.recent_assets.length === 0 && <div style={st.empty}>无</div>}
              {overview.recent_assets.map((a) => (
                <div key={a.id} style={st.chip}>
                  {a.id} · {a.name} · {a.location}
                  {pill(a.criticality, a.criticality.toUpperCase() === "A")}
                </div>
              ))}
            </div>
          </div>
        </>
      )}

      {detail && (
        <div style={st.detail}>
          <div style={{ display: "flex", justifyContent: "space-between" }}>
            <strong>{detail.asset.id} · {detail.asset.name}</strong>
            <button style={st.tabBtn} onClick={() => setDetail(null)}>关闭</button>
          </div>
          <div style={{ ...st.boxRow, marginTop: 8 }}>
            <span style={st.chip}>类型 {detail.asset.type || "—"}</span>
            <span style={st.chip}>位置 {detail.asset.location || "—"}</span>
            <span style={st.chip}>厂商 {detail.asset.manufacturer || "—"}</span>
            <span style={st.chip}>型号 {detail.asset.model || "—"}</span>
            <span style={st.chip}>关键度 {detail.asset.criticality || "—"}</span>
          </div>
          <div style={st.subtitle}>未关闭工单（{detail.open_work_orders.length}）</div>
          {detail.open_work_orders.map((w) => (
            <div key={w.id} style={st.chip}>{w.id} · {w.description || "—"}{pill(w.priority, w.priority.toLowerCase() === "high")}</div>
          ))}
          <div style={st.subtitle}>兼容备件（{detail.compatible_spares.length}）</div>
          {detail.compatible_spares.map((p) => (
            <div key={p.id} style={st.chip}>{p.id} · {p.name}</div>
          ))}
        </div>
      )}

      {tab === "assets" && (
        <div style={st.panel}>
          <table style={st.table}>
            <thead><tr><th style={st.th}>ID</th><th style={st.th}>名称</th><th style={st.th}>类型</th><th style={st.th}>位置</th><th style={st.th}>状态</th></tr></thead>
            <tbody>
              {assets.map((a) => (
                <tr key={a.id}>
                  <td style={st.td}><span style={st.clickable} onClick={() => void openDetail(a.id)}>{a.id}</span>{pill(a.criticality, a.criticality.toUpperCase() === "A")}</td>
                  <td style={st.td}>{a.name}</td>
                  <td style={st.td}>{a.type || "—"}</td>
                  <td style={st.td}>{a.location || "—"}</td>
                  <td style={st.td}>{a.status || "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {!loading && assets.length === 0 && <div style={st.empty}>共 {assetTotal} 条：无匹配</div>}
        </div>
      )}

      {tab === "work_orders" && (
        <div style={st.panel}>
          <table style={st.table}>
            <thead><tr><th style={st.th}>工单</th><th style={st.th}>设备</th><th style={st.th}>类型</th><th style={st.th}>优先级</th><th style={st.th}>状态</th><th style={st.th}>描述</th></tr></thead>
            <tbody>
              {wos.map((w) => (
                <tr key={w.id}>
                  <td style={st.td}>{w.id}</td>
                  <td style={st.td}>{w.asset_id}</td>
                  <td style={st.td}>{w.type || "—"}</td>
                  <td style={st.td}>{pill(w.priority, w.priority.toLowerCase() === "high")}</td>
                  <td style={st.td}>{pill(w.status)}</td>
                  <td style={st.td}>{w.description || "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {!loading && wos.length === 0 && <div style={st.empty}>共 {woTotal} 条：无匹配</div>}
        </div>
      )}

      {tab === "spare_parts" && (
        <div style={st.panel}>
          <table style={st.table}>
            <thead><tr><th style={st.th}>备件</th><th style={st.th}>SKU</th><th style={st.th}>库存</th><th style={st.th}>再订购点</th><th style={st.th}>兼容设备</th></tr></thead>
            <tbody>
              {spares.map((p) => {
                const low = Number(p.quantity_on_hand) < Number(p.reorder_point);
                return (
                  <tr key={p.id}>
                    <td style={st.td}>{p.id} · {p.name}</td>
                    <td style={st.td}>{p.sku || "—"}</td>
                    <td style={st.td}>{pill(p.quantity_on_hand + "/" + p.reorder_point, low)}</td>
                    <td style={st.td}>{p.reorder_point}</td>
                    <td style={st.td}>{(p.compatible_assets || []).join(", ") || "—"}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
          {!loading && spares.length === 0 && <div style={st.empty}>共 {spareTotal} 条：无匹配</div>}
        </div>
      )}

      {tab === "alerts" && (
        <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
          {alertItems.length === 0 && <div style={st.empty}>暂无预警，一切正常。</div>}
          {alertItems.map((a, i) => (
            <div key={i} style={{ ...st.chip, display: "flex", justifyContent: "space-between", gap: 10 }}>
              <div>
                <b>{a.level === "high" ? "高危" : a.level === "warn" ? "注意" : "提示"}</b>
                {" · "}
                {a.kind === "work_order" && <span style={st.clickable} onClick={() => a.asset_id && void openDetail(a.asset_id)}>{a.asset_id || a.asset_name}</span>}
                {" · "}
                {a.title}
              </div>
              <span style={{ color: "#8a919f" }}>{a.status}</span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

/* ------------------------------- MonitorPanel ------------------------------- */

function MonitorPanel({
  token,
  orgId,
  isOrgAdmin,
  userEmail,
}: {
  token: string;
  orgId: string;
  isOrgAdmin: boolean;
  userEmail: string;
}) {
  const [platform, setPlatform] = useState<boolean | null>(null); // null = probing
  const [system, setSystem] = useState<SystemStatus | null>(null);
  const [tenants, setTenants] = useState<TenantRow[]>([]);
  const [usage, setUsage] = useState<OrgUsage | null>(null);
  const [audit, setAudit] = useState<AuditRow[]>([]);
  const [cost, setCost] = useState<CostReport | null>(null);
  const [err, setErr] = useState("");

  useEffect(() => {
    setPlatform(null);
    setErr("");
    adminSystem(token)
      .then(async (s) => {
        setSystem(s);
        setPlatform(true);
        try {
          setTenants(await adminTenants(token));
        } catch (error) {
          setErr(error instanceof ApiError ? error.message : String(error));
        }
      })
      .catch((error) => {
        if (error instanceof ApiError && error.status === 403) setPlatform(false);
        else setErr(error instanceof ApiError ? error.message : String(error));
      });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [orgId]);

  useEffect(() => {
    if (platform !== false || !isOrgAdmin || !orgId) return;
    setErr("");
    orgUsage(token, orgId)
      .then(setUsage)
      .catch((error) => setErr(error instanceof ApiError ? error.message : String(error)));
    auditSessions(token, orgId)
      .then(setAudit)
      .catch((error) => setErr(error instanceof ApiError ? error.message : String(error)));
    orgCost(token, orgId)
      .then(setCost)
      .catch((error) => setErr(error instanceof ApiError ? error.message : String(error)));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [platform, isOrgAdmin, orgId]);

  const fmt = (secs: number): string => {
    const m = Math.floor(secs / 60);
    return m >= 60 ? `${Math.floor(m / 60)}h${m % 60}m` : `${m}m${Math.round(secs % 60)}s`;
  };

  const st = {
    wrap: { flex: 1, overflowY: "auto", padding: 18 } as React.CSSProperties,
    title: { fontSize: 15, fontWeight: 600, marginBottom: 12 } as React.CSSProperties,
    panel: { background: "#fff", borderRadius: 10, border: "1px solid #e3e8ef", padding: 14, marginBottom: 14 } as React.CSSProperties,
    sub: { fontSize: 13, fontWeight: 600, marginBottom: 8 } as React.CSSProperties,
    grid: { display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(140px, 1fr))", gap: 10, marginBottom: 10 } as React.CSSProperties,
    cell: { background: "#f6f8fa", borderRadius: 8, padding: "8px 12px" } as React.CSSProperties,
    label: { fontSize: 11, color: "#8a919f" } as React.CSSProperties,
    num: { fontSize: 18, fontWeight: 700 } as React.CSSProperties,
    table: { width: "100%", borderCollapse: "collapse", fontSize: 13 } as React.CSSProperties,
    th: { textAlign: "left", padding: "7px 10px", borderBottom: "1px solid #eef1f5", color: "#8a919f", fontSize: 12 } as React.CSSProperties,
    td: { padding: "7px 10px", borderBottom: "1px solid #eef1f5" } as React.CSSProperties,
    empty: { color: "#8a919f", fontSize: 13, padding: "14px 0", textAlign: "center" as const },
    note: { color: "#8a919f", fontSize: 12 } as React.CSSProperties,
  };

  const info = (label: string, value: string | number) => (
    <div style={st.cell}>
      <div style={st.label}>{label}</div>
      <div style={st.num}>{value}</div>
    </div>
  );

  return (
    <div style={st.wrap}>
      {err && <div style={C.banner}>{err}</div>}

      {platform === null && <div style={st.empty}>检测权限中…</div>}

      {platform === true && system && (
        <>
          <div style={st.title}>平台监控</div>
          <div style={st.panel}>
            <div style={st.sub}>系统健康</div>
            <div style={st.grid}>
              {info("运行环境", system.env)}
              {info("框架版本", system.shuangan_version)}
              {info("数据库", system.db)}
              {info("已运行", fmt(system.uptime_seconds))}
              {info("组织", system.counts.organizations)}
              {info("用户", system.counts.users)}
              {info("聊天消息", system.counts.chat_messages)}
              {info("缓存 Agent", system.gateway.cached_agents)}
              {info("已启动 Agent", system.gateway.started_agents)}
              {info("实时流", system.gateway.live_streams)}
            </div>
          </div>
          <div style={st.panel}>
            <div style={st.sub}>租户用量</div>
            {tenants.length === 0 && <div style={st.empty}>暂无租户</div>}
            {tenants.length > 0 && (
              <table style={st.table}>
                <thead><tr><th style={st.th}>组织</th><th style={st.th}>Slug</th><th style={st.th}>成员</th><th style={st.th}>会话</th><th style={st.th}>消息</th><th style={st.th}>连接器</th></tr></thead>
                <tbody>
                  {tenants.map((t) => (
                    <tr key={t.organization_id}>
                      <td style={st.td}>{t.name}</td>
                      <td style={st.td}>{t.slug}</td>
                      <td style={st.td}>{t.members}</td>
                      <td style={st.td}>{t.sessions}</td>
                      <td style={st.td}>{t.messages}</td>
                      <td style={st.td}>{t.connectors}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        </>
      )}

      {platform === false && !isOrgAdmin && (
        <div style={st.empty}>
          当前账号不是平台运维，也不具备组织管理员权限，无法查看监控数据
          （当前 {userEmail || "—"}）。
        </div>
      )}

      {platform === false && isOrgAdmin && (
        <>
          <div style={st.title}>组织监控（当前租户）</div>
          {usage && (
            <div style={st.panel}>
              <div style={st.sub}>用量（近 {usage.days} 天）</div>
              <div style={st.grid}>
                {info("成员", usage.members)}
                {info("会话", usage.sessions)}
                {info("启用连接器", usage.connectors_enabled)}
                {info("窗口内消息", usage.messages_in_window)}
                {info("最近活跃", usage.last_activity_at ? String(usage.last_activity_at).slice(0, 16).replace("T", " ") : "—")}
              </div>
              {usage.by_user.length > 0 && (
                <table style={st.table}>
                  <thead><tr><th style={st.th}>用户</th><th style={st.th}>消息数</th><th style={st.th}>最近</th></tr></thead>
                  <tbody>
                    {usage.by_user.map((u) => (
                      <tr key={u.user_id ?? "agent"}>
                        <td style={st.td}>{u.sender}</td>
                        <td style={st.td}>{u.messages}</td>
                        <td style={st.td}>{String(u.last_at).slice(0, 16).replace("T", " ") || "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </div>
          )}

          <div style={st.panel}>
            <div style={st.sub}>会话审计（回放索引）</div>
            {audit.length === 0 && <div style={st.empty}>暂无会话</div>}
            {audit.length > 0 && (
              <table style={st.table}>
                <thead><tr><th style={st.th}>会话</th><th style={st.th}>发起人</th><th style={st.th}>用户消息</th><th style={st.th}>助手消息</th><th style={st.th}>最近消息</th></tr></thead>
                <tbody>
                  {audit.map((r) => (
                    <tr key={r.session_id}>
                      <td style={st.td}>{r.title || r.session_id.slice(0, 8)}</td>
                      <td style={st.td}>{r.created_by || "—"}</td>
                      <td style={st.td}>{r.user_messages}</td>
                      <td style={st.td}>{r.assistant_messages}</td>
                      <td style={st.td}>{r.last_message_at ? String(r.last_message_at).slice(0, 16).replace("T", " ") : "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>

          {cost && (
            <div style={st.panel}>
              <div style={st.sub}>成本估算（近 {cost.days} 天）</div>
              <div style={st.grid}>
                {info("模型", cost.model)}
                {info("估算 Token", cost.estimated_tokens)}
                {info("估算费用 USD", cost.estimated_cost_usd)}
              </div>
              <div style={st.note}>
                {cost.approximate ? "估算基于字符数与模型价目表，仅供观察（本地模型按免费计）。" : ""}
              </div>
            </div>
          )}
        </>
      )}
    </div>
  );
}
