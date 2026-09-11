import { useEffect, useRef, useState } from "react";
import { App as AntApp, Avatar, Button, Empty, Input, Spin } from "antd";
import { DeleteOutlined, RobotOutlined, SendOutlined, UserOutlined } from "@ant-design/icons";
import {
  ApiError,
  Message as ChatMessage,
  Session,
  createSession,
  deleteSession,
  eventSourceUrl,
  listMessages,
  listSessions,
  sendMessage,
} from "../api";
import { useI18n } from "../i18n";

interface SseEvent {
  type: string;
  data: { message?: ChatMessage; message_id?: number };
}

export default function ChatView({
  token,
  orgId,
  meUserId,
  meUserName,
  canWrite,
  canDelete,
}: {
  token: string;
  orgId: string;
  meUserId: string;
  meUserName: string;
  canWrite: boolean;
  canDelete: boolean;
}) {
  const { t } = useI18n();
  const { message, modal } = AntApp.useApp();
  const [sessions, setSessions] = useState<Session[]>([]);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [loadingMsgs, setLoadingMsgs] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [draft, setDraft] = useState("");
  const listRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!orgId) return;
    setError("");
    listSessions(token, orgId)
      .then((rows) => {
        setSessions(rows);
        setSessionId((prev) => (rows.some((s) => s.id === prev) ? prev : (rows[0]?.id ?? null)));
      })
      .catch((err) => setError(err instanceof ApiError ? err.message : String(err)));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [orgId]);

  useEffect(() => {
    if (!orgId || !sessionId) {
      setMessages([]);
      return;
    }
    setLoadingMsgs(true);
    listMessages(token, orgId, sessionId)
      .then(setMessages)
      .catch((err) => setError(err instanceof ApiError ? err.message : String(err)))
      .finally(() => setLoadingMsgs(false));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [orgId, sessionId]);

  useEffect(() => {
    if (!orgId || !sessionId) return;
    const source = new EventSource(eventSourceUrl(orgId, sessionId, token));
    source.onerror = () => undefined; // EventSource auto-reconnects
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
  }, [orgId, sessionId, token]);

  useEffect(() => {
    listRef.current?.scrollTo({ top: listRef.current.scrollHeight });
  }, [messages.length, busy]);

  const create = async () => {
    if (!orgId) return;
    try {
      const s = await createSession(token, orgId, "");
      setSessionId(s.id);
      setSessions((prev) => [s, ...prev]);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : String(err));
    }
  };

  const removeSession = () => {
    if (!orgId || !sessionId) return;
    const target = sessionId;
    modal.confirm({
      title: t("删除会话"),
      content: "确定删除该会话及其全部消息吗？此操作不可撤销。",
      okText: t("删除"),
      okButtonProps: { danger: true },
      cancelText: t("取消"),
      onOk: async () => {
        try {
          await deleteSession(token, orgId, target);
          setSessionId(null);
          setSessions((prev) => prev.filter((s) => s.id !== target));
        } catch (err) {
          message.error(err instanceof ApiError ? err.message : String(err));
        }
      },
    });
  };

  const send = async (text: string) => {
    const content = text.trim();
    if (!content || !orgId || !sessionId || busy) return;
    setBusy(true);
    setError("");
    try {
      const res = await sendMessage(token, orgId, sessionId, content);
      setMessages((prev) => {
        const next = [...prev];
        for (const m of res.messages) if (!next.some((x) => x.id === m.id)) next.push(m);
        return next;
      });
      setDraft("");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const currentTitle = sessions.find((s) => s.id === sessionId)?.title;

  return (
    <div style={{ display: "flex", height: "100%", border: "1px solid #e0e0e0", borderRadius: 4, overflow: "hidden", background: "#fff" }}>
      {/* session sidebar */}
      <div style={{ width: 280, flexShrink: 0, borderRight: "1px solid #e0e0e0", display: "flex", flexDirection: "column", background: "#fafbfc" }}>
        <div style={{ padding: 14 }}>
          <Button type="primary" block onClick={() => void create()} disabled={!canWrite || !orgId}>
            + {t("新建会话")}
          </Button>
        </div>
        <div style={{ flex: 1, overflowY: "auto" }}>
          {sessions.map((s) => (
            <div
              key={s.id}
              className={`sa-session-item${s.id === sessionId ? " is-active" : ""}`}
              style={{ padding: "10px 14px", borderBottom: "1px solid #f0f0f0" }}
              onClick={() => setSessionId(s.id)}
            >
              <div style={{ fontWeight: 600, fontSize: 13, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                {s.title || t("未命名会话")}
              </div>
              <div style={{ color: "#8d8d8d", fontSize: 12, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap", marginTop: 2 }}>
                {s.last_message_preview || t("暂无消息")}
              </div>
            </div>
          ))}
          {sessions.length === 0 && (
            <div style={{ padding: 16, fontSize: 13, color: "#8d8d8d" }}>{t("还没有会话，点击上方按钮开始。")}</div>
          )}
        </div>
      </div>

      {/* conversation */}
      <div style={{ flex: 1, display: "flex", flexDirection: "column", minWidth: 0 }}>
        {sessionId ? (
          <>
            <div style={{ padding: "12px 20px", borderBottom: "1px solid #e0e0e0", fontSize: 14, fontWeight: 600, display: "flex", justifyContent: "space-between", alignItems: "center", flexShrink: 0 }}>
              <span>{currentTitle || t("智能对话")}</span>
              {canDelete && (
                <Button danger size="small" icon={<DeleteOutlined />} onClick={removeSession}>
                  {t("删除会话")}
                </Button>
              )}
            </div>
            <div ref={listRef} className="sa-chat-stream" style={{ flex: 1, overflowY: "auto", padding: "20px 24px" }}>
              {loadingMsgs && messages.length === 0 && (
                <div style={{ display: "grid", placeItems: "center", height: "100%" }}>
                  <Spin />
                </div>
              )}
              {!loadingMsgs && messages.length === 0 && !busy && (
                <div style={{ display: "grid", placeItems: "center", height: "100%" }}>
                  <Empty description={<span style={{ color: "#8d8d8d" }}>{t("向助手提问吧，例如：")}{t("“P-201 最近有哪些未关闭的工单？”")}</span>} />
                </div>
              )}
              <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
                {messages.map((m) => (
                  <MessageRow key={m.id} m={m} mine={m.user_id === meUserId} canWrite={canWrite} onConfirm={(ok) => void send(ok ? "是" : "不")} userName={meUserName} />
                ))}
                {busy && (
                  <div className="sa-msg-row">
                    <Avatar style={{ background: "#e8f0fe", color: "#0f62fe" }} icon={<RobotOutlined />} />
                    <div className="sa-msg-bubble" style={{ color: "#8d8d8d" }}>{t("助手思考中…")}</div>
                  </div>
                )}
              </div>
            </div>
            <div style={{ flexShrink: 0, borderTop: "1px solid #e0e0e0", background: "#fff", padding: "12px 16px", display: "flex", gap: 10, alignItems: "flex-end" }}>
              <Input.TextArea
                value={draft}
                disabled={!canWrite}
                autoSize={{ minRows: 1, maxRows: 5 }}
                style={{ borderRadius: 4, fontSize: 14 }}
                placeholder={canWrite ? t("输入消息，Enter 发送，Shift+Enter 换行") : t("当前角色为只读，不能发送消息")}
                onChange={(e) => setDraft(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey) {
                    e.preventDefault();
                    void send(draft);
                  }
                }}
              />
              <Button type="primary" icon={<SendOutlined />} disabled={!canWrite || busy || !draft.trim()} loading={busy} onClick={() => void send(draft)}>
                {t("发送")}
              </Button>
            </div>
          </>
        ) : (
          <div style={{ flex: 1, display: "grid", placeItems: "center" }}>
            <Empty description={<span style={{ color: "#8d8d8d" }}>{sessions.length === 0 ? t("请先在左侧创建一个会话") : t("请选择左侧会话，或新建一个会话")}</span>} />
          </div>
        )}
      </div>
    </div>
  );
}

function MessageRow({
  m,
  mine,
  canWrite,
  onConfirm,
  userName,
}: {
  m: ChatMessage;
  mine: boolean;
  canWrite: boolean;
  onConfirm: (confirm: boolean) => void;
  userName: string;
}) {
  const { t } = useI18n();
  const cls = ["sa-msg-bubble", m.role === "user" && mine ? "mine" : "", m.kind === "notice" ? "notice" : "", m.kind === "error" ? "error" : ""]
    .filter(Boolean)
    .join(" ");
  const tag = m.kind === "notice" ? t("提示") : m.kind === "error" ? t("错误") : "";
  const sender = m.role === "user" ? (m.sender_name || userName || t("我")) : t("双安助手");
  const when = (m.created_at || "").slice(0, 16).replace("T", " ");

  return (
    <div className={`sa-msg-row${m.role === "user" && mine ? " mine" : ""}`}>
      <Avatar style={m.role === "user" ? { background: "#0f62fe" } : { background: "#e8f0fe", color: "#0f62fe" }} icon={m.role === "user" ? <UserOutlined /> : <RobotOutlined />} />
      <div style={{ display: "flex", flexDirection: "column", alignItems: m.role === "user" && mine ? "flex-end" : "flex-start", maxWidth: "100%" }}>
        <div style={{ fontSize: 11, color: "#8d8d8d", margin: "0 2px 4px" }}>{sender} · {when}</div>
        <div className={cls}>
          {tag ? `[${tag}] ` : ""}
          {m.content}
        </div>
        {m.role === "assistant" && m.requires_confirmation && canWrite && (
          <div style={{ display: "flex", gap: 8, marginTop: 8 }}>
            <Button size="small" type="primary" onClick={() => onConfirm(true)}>{t("批准执行")}</Button>
            <Button size="small" danger onClick={() => onConfirm(false)}>{t("拒绝")}</Button>
          </div>
        )}
        {m.role === "assistant" && m.citations && m.citations.length > 0 && (
          <div style={{ fontSize: 11, color: "#8d8d8d", marginTop: 4 }}>
            {t("引用：")}{m.citations.map((c) => c.source || c.quote).filter(Boolean).join("；")}
          </div>
        )}
      </div>
    </div>
  );
}
