import { useEffect, useState } from "react";
import { Alert, App as AntApp, Button, Card, Checkbox, Input, Select, Table, Tag } from "antd";
import type { TableColumnsType } from "antd";
import { CopyOutlined } from "@ant-design/icons";
import {
  ApiError,
  InviteRow,
  MemberRow,
  RoleKey,
  adminResetPassword,
  changeMemberRole,
  createInvite,
  listInvites,
  listMembers,
  orgDetail,
  removeMember,
  revokeInvite,
  updateOrganization,
} from "../../api";
import { ROLE_OPTIONS, ROLE_RANK, roleLabel } from "../../roles";
import { useI18n } from "../../i18n";
import PageHeader from "../../components/PageHeader";

export default function MembersPanel({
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
  const { t } = useI18n();
  const { message, modal } = AntApp.useApp();
  const [rows, setRows] = useState<MemberRow[]>([]);
  const [invites, setInvites] = useState<InviteRow[]>([]);
  const [openReg, setOpenReg] = useState(false);
  const [email, setEmail] = useState("");
  const [inviteRole, setInviteRole] = useState<RoleKey>("member");
  const [inviteLink, setInviteLink] = useState("");
  const [resetCard, setResetCard] = useState<{ name: string; url: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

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
      message.success(next ? "已开启开放注册：新用户注册时可直接加入本组织（普通成员）。" : "已关闭开放注册。");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const assignable = ROLE_OPTIONS.filter((r) => r.key !== "owner" && (ROLE_RANK[r.key] ?? 0) <= myRank);

  const canEdit = (m: MemberRow): boolean => {
    if (m.user_id === meUserId) return false;
    if (m.role === "owner") return false;
    const targetRank = ROLE_RANK[m.role] ?? 0;
    if (targetRank > myRank) return false;
    return true;
  };

  const changeRole = async (m: MemberRow, role: string) => {
    setBusy(true);
    setError("");
    try {
      await changeMemberRole(token, orgId, m.user_id, role as RoleKey);
      message.success(`已将 ${m.full_name || m.email} 的角色改为「${roleLabel(role)}」。`);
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
      message.success(res.message);
      setResetCard({ name: m.full_name || m.email, url: res.reset_url });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const remove = (m: MemberRow) => {
    modal.confirm({
      title: t("移出"),
      content: `确定将 ${m.full_name || m.email} 移出本组织吗？`,
      okText: t("移出"),
      okButtonProps: { danger: true },
      cancelText: t("取消"),
      onOk: async () => {
        try {
          await removeMember(token, orgId, m.user_id);
          message.success(`已将 ${m.full_name || m.email} 移出组织。`);
          await load();
        } catch (err) {
          message.error(err instanceof ApiError ? err.message : String(err));
        }
      },
    });
  };

  const sendInvite = async () => {
    if (!email.trim() || busy) return;
    setBusy(true);
    setError("");
    setInviteLink("");
    try {
      const inv = await createInvite(token, orgId, email.trim(), inviteRole);
      setEmail("");
      const link = `${window.location.origin}${window.location.pathname}?invite=${encodeURIComponent(inv.accept_token)}`;
      setInviteLink(link);
      message.success("邀请已创建，请把下方链接发给对方。");
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const revoke = (inv: InviteRow) => {
    modal.confirm({
      title: t("撤销"),
      content: `撤销发给 ${inv.email} 的邀请吗？`,
      okText: t("撤销"),
      okButtonProps: { danger: true },
      cancelText: t("取消"),
      onOk: async () => {
        try {
          await revokeInvite(token, orgId, inv.id);
          message.success("邀请已撤销。");
          await load();
        } catch (err) {
          message.error(err instanceof ApiError ? err.message : String(err));
        }
      },
    });
  };

  const copyLink = async (link: string, label: string) => {
    try {
      await navigator.clipboard.writeText(link);
      message.success(`${label}已复制到剪贴板。`);
    } catch {
      window.prompt(`请手动复制：`, link);
    }
  };

  const columns: TableColumnsType<MemberRow> = [
    {
      title: t("姓名"),
      dataIndex: "full_name",
      render: (v: string, m) => (
        <>
          <span style={{ fontWeight: 600 }}>{v || "—"}</span>
          {m.user_id === meUserId && <span style={{ color: "#8d8d8d" }}>{t("（我）")}</span>}
        </>
      ),
    },
    { title: t("邮箱"), dataIndex: "email", render: (v: string) => <span className="sa-mono">{v}</span> },
    {
      title: t("角色"),
      dataIndex: "role",
      width: 200,
      render: (r: RoleKey, m) =>
        canEdit(m) && assignable.length > 0 ? (
          <Select
            size="small"
            style={{ width: 160 }}
            value={assignable.some((o) => o.key === r) ? r : "member"}
            disabled={busy}
            onChange={(v) => void changeRole(m, v)}
            options={assignable.map((o) => ({ value: o.key, label: t(o.label) }))}
          />
        ) : (
          <Tag color="blue">{t(roleLabel(r))}</Tag>
        ),
    },
    {
      title: t("操作"),
      key: "actions",
      width: 200,
      align: "right",
      render: (_: unknown, m) =>
        canEdit(m) ? (
          <div style={{ display: "flex", gap: 8, justifyContent: "flex-end" }}>
            <Button size="small" disabled={busy} onClick={() => void resetPassword(m)}>
              {t("重置密码")}
            </Button>
            <Button size="small" danger disabled={busy} onClick={() => remove(m)}>
              {t("移出")}
            </Button>
          </div>
        ) : null,
    },
  ];

  const inviteColumns: TableColumnsType<InviteRow> = [
    { title: t("邮箱"), dataIndex: "email", render: (v: string) => <span className="sa-mono">{v}</span> },
    { title: t("角色"), dataIndex: "role", render: (r: RoleKey) => t(roleLabel(r)) },
    {
      title: t("状态"),
      key: "status",
      render: (_: unknown, inv) =>
        inv.accepted_at ? (
          <span style={{ color: "#24a148" }}>{t("已加入")}</span>
        ) : inv.expires_at && inv.expires_at < new Date().toISOString() ? (
          <span style={{ color: "#da1e28" }}>{t("已过期")}</span>
        ) : (
          <span style={{ color: "#8d8d8d" }}>{t("待接受")}（{String(inv.expires_at).slice(0, 10)}）</span>
        ),
    },
    {
      title: t("操作"),
      key: "actions",
      width: 100,
      align: "right",
      render: (_: unknown, inv) =>
        !inv.accepted_at ? (
          <Button size="small" danger disabled={busy} onClick={() => revoke(inv)}>
            {t("撤销")}
          </Button>
        ) : null,
    },
  ];

  return (
    <div>
      <PageHeader title={t("成员与角色")} subtitle={t("管理成员、角色与访问权限")} />

      {error && <Alert type="error" showIcon closable message={error} onClose={() => setError("")} style={{ marginBottom: 16 }} />}

      <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
        <Card size="small" style={{ borderRadius: 4 }}>
          <Checkbox checked={openReg} disabled={busy} onChange={(e) => void toggleOpenRegistration(e.target.checked)}>
            {t("允许自助注册")}
          </Checkbox>
          <div style={{ fontSize: 12, color: "#8d8d8d", marginTop: 8 }}>{t("开启后，注册页会出现本组织选项；关闭后新成员需通过邀请加入。")}</div>
        </Card>

        {resetCard && (
          <Card size="small" style={{ borderRadius: 4, borderLeft: "3px solid #0f62fe" }}>
            <div style={{ fontSize: 13 }}>
              已为 <b>{resetCard.name}</b> 生成重置链接（2 小时内有效）：
            </div>
            <div style={{ wordBreak: "break-all", background: "#f7f8fa", border: "1px solid #e0e0e0", borderRadius: 4, padding: 8, marginTop: 8, fontSize: 12 }} className="sa-mono">
              {resetCard.url}
            </div>
            <Button size="small" icon={<CopyOutlined />} style={{ marginTop: 8 }} onClick={() => void copyLink(resetCard.url, "重置链接")}>
              {t("复制重置链接")}
            </Button>
          </Card>
        )}

        <Card size="small" style={{ borderRadius: 4 }} styles={{ body: { padding: 0 } }}>
          <Table<MemberRow> rowKey="user_id" size="middle" columns={columns} dataSource={rows} pagination={false} />
        </Card>

        <Card size="small" title={t("邀请成员")} style={{ borderRadius: 4 }}>
          <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
            <Input
              type="email"
              style={{ flex: 1, minWidth: 220 }}
              value={email}
              placeholder="you@company.com"
              onChange={(e) => setEmail(e.target.value)}
            />
            <Select
              style={{ width: 160 }}
              value={inviteRole}
              onChange={setInviteRole}
              options={assignable.map((r) => ({ value: r.key, label: t(r.label) }))}
            />
            <Button type="primary" disabled={busy || !email.trim()} onClick={() => void sendInvite()}>
              {busy ? t("请稍候…") : t("生成邀请链接")}
            </Button>
          </div>
          {inviteLink && (
            <div style={{ marginTop: 12 }}>
              <div style={{ wordBreak: "break-all", background: "#f7f8fa", border: "1px solid #e0e0e0", borderRadius: 4, padding: 8, fontSize: 12 }} className="sa-mono">
                {inviteLink}
              </div>
              <Button size="small" icon={<CopyOutlined />} style={{ marginTop: 8 }} onClick={() => void copyLink(inviteLink, "邀请链接")}>
                {t("复制邀请链接")}
              </Button>
            </div>
          )}
          <div style={{ fontSize: 12, color: "#8d8d8d", marginTop: 8 }}>{t("对方打开链接创建账号后即自动加入本组织。")}</div>

          {invites.length > 0 && (
            <Table<InviteRow> rowKey="id" size="small" style={{ marginTop: 16 }} columns={inviteColumns} dataSource={invites} pagination={false} />
          )}
        </Card>
      </div>
    </div>
  );
}
