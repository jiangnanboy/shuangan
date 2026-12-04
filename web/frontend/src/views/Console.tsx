import { useEffect, useMemo, useState } from "react";
import type { ReactNode } from "react";
import { Avatar, Button, Dropdown, Select, Tag } from "antd";
import {
  AlertOutlined,
  ApiOutlined,
  ClusterOutlined,
  CommentOutlined,
  DashboardOutlined,
  DatabaseOutlined,
  FundOutlined,
  GlobalOutlined,
  LogoutOutlined,
  PartitionOutlined,
  ProfileOutlined,
  RobotOutlined,
  TeamOutlined,
} from "@ant-design/icons";
import { ApiError, Me, Membership, Tokens, loadActiveOrg, me, saveActiveOrg } from "../api";
import { ROLE_RANK, memberLabel } from "../roles";
import { useI18n } from "../i18n";
import AppShell from "../components/AppShell";
import type { ShellNavGroup } from "../components/AppShell";
import DashboardView from "./DashboardView";
import ChatView from "./ChatView";
import WorkflowView from "./WorkflowView";
import OpsView from "./OpsView";
import type { OpsTab } from "./OpsView";
import MembersPanel from "./admin/MembersPanel";
import ConnectorsPanel from "./admin/ConnectorsPanel";
import LLMPanel from "./admin/LLMPanel";
import MonitorPanel from "./admin/MonitorPanel";

export type RouteKey = "dashboard" | "chat" | "workflows" | OpsTab | "members" | "connectors" | "models" | "monitor";

interface RouteDef {
  key: RouteKey;
  label: string;
  icon: ReactNode;
}

const WORKBENCH: RouteDef[] = [
  { key: "dashboard", label: "概览", icon: <DashboardOutlined /> },
  { key: "chat", label: "智能对话", icon: <CommentOutlined /> },
  { key: "workflows", label: "工作流", icon: <PartitionOutlined /> },
];

const OPS: RouteDef[] = [
  { key: "assets", label: "设备台账", icon: <ClusterOutlined /> },
  { key: "work_orders", label: "工单管理", icon: <ProfileOutlined /> },
  { key: "spare_parts", label: "备件库存", icon: <DatabaseOutlined /> },
  { key: "alerts", label: "预警中心", icon: <AlertOutlined /> },
];

const ADMIN: RouteDef[] = [
  { key: "members", label: "成员与权限", icon: <TeamOutlined /> },
  { key: "connectors", label: "连接器", icon: <ApiOutlined /> },
  { key: "models", label: "模型设置", icon: <RobotOutlined /> },
  { key: "monitor", label: "监控审计", icon: <FundOutlined /> },
];

function useMembership(data: Me | null, orgId: string): Membership | null {
  if (!data || !orgId) return null;
  return data.memberships.find((m) => m.organization_id === orgId) ?? null;
}

export default function Console({ tokens, onLogout }: { tokens: Tokens; onLogout: () => void }) {
  const { t, lang, toggle } = useI18n();
  const [meData, setMeData] = useState<Me | null>(null);
  const [orgId, setOrgId] = useState<string>("");
  const [route, setRoute] = useState<RouteKey>("dashboard");
  const [error, setError] = useState("");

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

  const membership = useMembership(meData, orgId);
  const role = membership?.role ?? "viewer";
  const isAdmin = ROLE_RANK[role] >= ROLE_RANK.admin;
  const canWrite = ROLE_RANK[role] >= ROLE_RANK.member;

  const menuGroups = useMemo<ShellNavGroup[]>(() => {
    const groups: ShellNavGroup[] = [
      { key: "workbench", label: t("工作台"), children: WORKBENCH.map((r) => ({ key: r.key, label: t(r.label), icon: r.icon })) },
      { key: "ops", label: t("运维管理"), children: OPS.map((r) => ({ key: r.key, label: t(r.label), icon: r.icon })) },
    ];
    if (isAdmin) {
      groups.push({ key: "admin", label: t("系统管理"), children: ADMIN.map((r) => ({ key: r.key, label: t(r.label), icon: r.icon })) });
    }
    return groups;
  }, [isAdmin, t]);

  const routeDef = [...WORKBENCH, ...OPS, ...ADMIN].find((r) => r.key === route);
  const groupLabel =
    WORKBENCH.some((r) => r.key === route) ? t("工作台")
    : OPS.some((r) => r.key === route) ? t("运维管理")
    : t("系统管理");

  const meUser = meData?.user;
  const initials = (meUser?.full_name || meUser?.email || "?").trim().slice(0, 1).toUpperCase();

  const renderView = () => {
    if (route === "dashboard") return <DashboardView token={tokens.access_token} orgId={orgId} onGoto={(r) => setRoute(r as RouteKey)} />;
    if (route === "chat") return <ChatView token={tokens.access_token} orgId={orgId} meUserId={meUser?.id ?? ""} meUserName={meUser?.full_name ?? ""} canWrite={canWrite} canDelete={isAdmin} />;
    if (route === "workflows") return <WorkflowView token={tokens.access_token} orgId={orgId} canWrite={canWrite} canConfigure={isAdmin} />;
    if (route === "assets" || route === "work_orders" || route === "spare_parts" || route === "alerts") {
      return <OpsView token={tokens.access_token} orgId={orgId} tab={route as OpsTab} onTabChange={(tab) => setRoute(tab)} />;
    }
    if (route === "members") return <MembersPanel token={tokens.access_token} orgId={orgId} meUserId={meUser?.id ?? ""} myRole={role} />;
    if (route === "connectors") return <ConnectorsPanel token={tokens.access_token} orgId={orgId} canConfigure={isAdmin} />;
    if (route === "models") return <LLMPanel token={tokens.access_token} orgId={orgId} canConfigure={isAdmin} />;
    if (route === "monitor") return <MonitorPanel token={tokens.access_token} orgId={orgId} isOrgAdmin={isAdmin} userEmail={meUser?.email ?? ""} />;
    return null;
  };

  return (
    <AppShell
      brand={t("双安控制台")}
      brandSub={t("工业预测性维护控制台")}
      menuGroups={menuGroups}
      selectedKey={route}
      onSelect={(k) => setRoute(k as RouteKey)}
      headerLeft={
        <div style={{ display: "flex", alignItems: "center", gap: 8, minWidth: 0 }}>
          <span style={{ color: "#8d8d8d" }}>{groupLabel}</span>
          <span style={{ color: "#c6c6c6" }}>/</span>
          <span style={{ fontWeight: 600 }}>{routeDef ? t(routeDef.label) : ""}</span>
        </div>
      }
      headerRight={
        <>
          {meData && meData.memberships.length > 1 ? (
            <Select
              size="small"
              style={{ width: 220 }}
              value={orgId}
              onChange={(v) => {
                setOrgId(v);
                saveActiveOrg(v);
                setRoute("dashboard");
              }}
              options={meData.memberships.map((m) => ({
                value: m.organization_id,
                label: `${m.organization_name}（${t(memberLabel(m.role))}）`,
              }))}
            />
          ) : (
            <Tag color="blue" style={{ marginInlineEnd: 0 }}>
              {membership?.organization_name || "—"}
            </Tag>
          )}
          <Button type="text" size="small" icon={<GlobalOutlined />} onClick={toggle}>
            {lang === "zh" ? "EN" : "中文"}
          </Button>
          <Dropdown
            trigger={["click"]}
            menu={{
              items: [{ key: "logout", icon: <LogoutOutlined />, label: t("退出登录"), onClick: onLogout }],
            }}
          >
            <Button type="text" style={{ display: "flex", alignItems: "center", gap: 8, height: 40 }}>
              <Avatar size={26} style={{ background: "#0f62fe", fontSize: 12 }}>
                {initials}
              </Avatar>
              <span style={{ fontSize: 13, color: "#525252" }}>
                {meUser?.full_name || meUser?.email} · {t(memberLabel(role))}
              </span>
            </Button>
          </Dropdown>
        </>
      }
      footer={
        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <Avatar size={26} style={{ background: "#333", fontSize: 12 }}>
            {initials}
          </Avatar>
          <div style={{ minWidth: 0, flex: 1 }}>
            <div style={{ color: "#f4f4f4", fontSize: 13, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
              {meUser?.full_name || meUser?.email}
            </div>
            <div style={{ color: "#6f6f6f", fontSize: 11 }}>{t(memberLabel(role))}</div>
          </div>
          <Button type="text" size="small" icon={<LogoutOutlined />} style={{ color: "#c6c6c6" }} onClick={onLogout} />
        </div>
      }
    >
      {error ? (
        <div style={{ background: "#fff", border: "1px solid #e0e0e0", borderRadius: 4, padding: 24, color: "#da1e28" }}>
          {error}
        </div>
      ) : orgId ? (
        renderView()
      ) : (
        <div style={{ background: "#fff", border: "1px solid #e0e0e0", borderRadius: 4, padding: 48, textAlign: "center", color: "#8d8d8d" }}>
          {t("加载中…")}
        </div>
      )}
    </AppShell>
  );
}
