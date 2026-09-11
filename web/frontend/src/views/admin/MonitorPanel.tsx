import { useEffect, useState } from "react";
import { Alert, Card, Col, Empty, Row, Statistic, Table } from "antd";
import type { TableColumnsType } from "antd";
import {
  ApiError,
  AuditRow,
  CostReport,
  OrgUsage,
  SystemStatus,
  TenantRow,
  adminSystem,
  adminTenants,
  auditSessions,
  orgCost,
  orgUsage,
} from "../../api";
import { useI18n } from "../../i18n";
import PageHeader from "../../components/PageHeader";

export default function MonitorPanel({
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
  const { t } = useI18n();
  const [platform, setPlatform] = useState<boolean | null>(null);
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

  const info = (label: string, value: string | number, span = 4) => (
    <Col xs={12} sm={8} lg={span}>
      <Card size="small" style={{ borderRadius: 4, height: "100%" }} styles={{ body: { padding: "12px 16px" } }}>
        <Statistic title={<span style={{ fontSize: 12, color: "#525252" }}>{label}</span>} value={value} valueStyle={{ fontSize: 20, fontWeight: 700 }} />
      </Card>
    </Col>
  );

  const tenantColumns: TableColumnsType<TenantRow> = [
    { title: t("组织名称"), dataIndex: "name" },
    { title: "Slug", dataIndex: "slug", render: (v: string) => <span className="sa-mono">{v}</span> },
    { title: t("成员数"), dataIndex: "members" },
    { title: t("会话数"), dataIndex: "sessions" },
    { title: t("消息数"), dataIndex: "messages" },
    { title: t("接入连接器"), dataIndex: "connectors" },
  ];

  const byUserColumns: TableColumnsType<OrgUsage["by_user"][number]> = [
    { title: t("用户"), dataIndex: "sender" },
    { title: t("消息数"), dataIndex: "messages" },
    { title: t("最近活跃"), dataIndex: "last_at", render: (v: string) => String(v).slice(0, 16).replace("T", " ") || "—" },
  ];

  const auditColumns: TableColumnsType<AuditRow> = [
    { title: t("会话"), dataIndex: "title", render: (v: string, r) => v || r.session_id.slice(0, 8) },
    { title: t("发起人"), dataIndex: "created_by", render: (v: string) => v || "—" },
    { title: t("用户消息"), dataIndex: "user_messages" },
    { title: t("助手消息"), dataIndex: "assistant_messages" },
    { title: t("最近消息"), dataIndex: "last_message_at", render: (v: string) => (v ? String(v).slice(0, 16).replace("T", " ") : "—") },
  ];

  return (
    <div>
      <PageHeader title={t("监控审计")} subtitle={platform === true ? t("平台监控") : t("组织监控")} />

      {err && <Alert type="error" showIcon closable message={err} onClose={() => setErr("")} style={{ marginBottom: 16 }} />}

      {platform === null && (
        <div style={{ color: "#8d8d8d", fontSize: 13, textAlign: "center", padding: 40 }}>{t("检测权限中…")}</div>
      )}

      {platform === true && system && (
        <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
          <Card size="small" title={t("系统健康")} style={{ borderRadius: 4 }}>
            <Row gutter={[12, 12]}>
              {info(t("运行环境"), system.env)}
              {info(t("框架版本"), system.shuangan_version)}
              {info(t("数据库"), system.db)}
              {info(t("已运行"), fmt(system.uptime_seconds))}
              {info(t("组织名称"), system.counts.organizations)}
              {info(t("用户"), system.counts.users)}
              {info(t("聊天消息"), system.counts.chat_messages)}
              {info(t("缓存 Agent"), system.gateway.cached_agents)}
              {info(t("已启动 Agent"), system.gateway.started_agents)}
              {info(t("实时流"), system.gateway.live_streams)}
            </Row>
          </Card>
          <Card size="small" title={t("租户用量")} style={{ borderRadius: 4 }} styles={{ body: { padding: 0 } }}>
            {tenants.length === 0 ? (
              <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description={<span style={{ color: "#8d8d8d" }}>{t("暂无租户")}</span>} style={{ padding: 24 }} />
            ) : (
              <Table<TenantRow> rowKey="organization_id" size="middle" columns={tenantColumns} dataSource={tenants} pagination={false} />
            )}
          </Card>
        </div>
      )}

      {platform === false && !isOrgAdmin && (
        <Card size="small" style={{ borderRadius: 4 }}>
          <Empty description={<span style={{ color: "#8d8d8d" }}>当前账号不是平台运维，也不具备组织管理员权限，无法查看监控数据（当前 {userEmail || "—"}）。</span>} />
        </Card>
      )}

      {platform === false && isOrgAdmin && (
        <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
          {usage && (
            <Card size="small" style={{ borderRadius: 4 }}>
              <div style={{ fontWeight: 600, fontSize: 13, marginBottom: 12 }}>{t("用量（近 {n} 天）", { n: usage.days })}</div>
              <Row gutter={[12, 12]}>
                {info(t("成员数"), usage.members)}
                {info(t("会话数"), usage.sessions)}
                {info(t("启用连接器"), usage.connectors_enabled)}
                {info(t("窗口内消息"), usage.messages_in_window)}
                {info(t("最近活跃"), usage.last_activity_at ? String(usage.last_activity_at).slice(0, 16).replace("T", " ") : "—", 8)}
              </Row>
              {usage.by_user.length > 0 && (
                <Table<OrgUsage["by_user"][number]> rowKey={(u) => u.user_id ?? "agent"} size="small" style={{ marginTop: 16 }} columns={byUserColumns} dataSource={usage.by_user} pagination={false} />
              )}
            </Card>
          )}

          <Card size="small" title={t("会话审计")} style={{ borderRadius: 4 }} styles={{ body: { padding: 0 } }}>
            {audit.length === 0 ? (
              <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description={<span style={{ color: "#8d8d8d" }}>{t("暂无会话")}</span>} style={{ padding: 24 }} />
            ) : (
              <Table<AuditRow> rowKey="session_id" size="middle" columns={auditColumns} dataSource={audit} pagination={{ pageSize: 10, showSizeChanger: false, hideOnSinglePage: true }} />
            )}
          </Card>

          {cost && (
            <Card size="small" style={{ borderRadius: 4 }}>
              <div style={{ fontWeight: 600, fontSize: 13, marginBottom: 12 }}>{t("成本估算（近 {n} 天）", { n: cost.days })}</div>
              <Row gutter={[12, 12]}>
                {info(t("模型"), cost.model, 8)}
                {info(t("估算 Token"), cost.estimated_tokens, 8)}
                {info(t("估算费用 USD"), cost.estimated_cost_usd, 8)}
              </Row>
              <div style={{ fontSize: 12, color: "#8d8d8d", marginTop: 10 }}>{cost.approximate ? t("估算基于字符数与模型价目表，仅供观察。") : ""}</div>
            </Card>
          )}
        </div>
      )}
    </div>
  );
}
