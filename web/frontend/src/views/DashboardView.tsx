import { useEffect, useState } from "react";
import { Alert, Button, Card, Col, Empty, Row, Spin } from "antd";
import { RightOutlined } from "@ant-design/icons";
import {
  ApiError,
  AlertItem,
  OpsOverview,
  WoRow,
  opsAlerts,
  opsOverview,
  opsWorkOrders,
} from "../api";
import { useI18n } from "../i18n";
import KpiCard from "../components/KpiCard";
import StatusTag from "../components/StatusTag";
import PageHeader from "../components/PageHeader";
import { ChartLegend, Donut } from "../components/Charts";
import { palette } from "../theme";

const STATUS_COLORS: Record<string, string> = {
  open: "#0f62fe",
  in_progress: "#f1c21b",
  assigned: "#4589ff",
  completed: "#24a148",
  closed: "#8d8d8d",
  cancelled: "#da1e28",
};

const STATUS_LABELS: Record<string, string> = {
  open: "未关闭",
  in_progress: "进行中",
  assigned: "待处理",
  completed: "已完成",
  closed: "已关闭",
  cancelled: "已取消",
};

export default function DashboardView({
  token,
  orgId,
  onGoto,
}: {
  token: string;
  orgId: string;
  onGoto: (route: string) => void;
}) {
  const { t } = useI18n();
  const [overview, setOverview] = useState<OpsOverview | null>(null);
  const [wos, setWos] = useState<WoRow[]>([]);
  const [alerts, setAlerts] = useState<AlertItem[]>([]);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!orgId) return;
    let cancelled = false;
    setLoading(true);
    setError("");
    const run = async () => {
      try {
        const [ov, wo, al] = await Promise.all([
          opsOverview(token, orgId),
          opsWorkOrders(token, orgId, { limit: 500 }),
          opsAlerts(token, orgId),
        ]);
        if (!cancelled) {
          setOverview(ov);
          setWos(wo.work_orders);
          setAlerts(al.alerts);
        }
      } catch (err) {
        if (!cancelled) setError(err instanceof ApiError ? err.message : String(err));
      } finally {
        if (!cancelled) setLoading(false);
      }
    };
    void run();
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [orgId]);

  if (loading && !overview) {
    return (
      <div style={{ display: "grid", placeItems: "center", height: "60vh" }}>
        <Spin />
      </div>
    );
  }

  // status distribution (from the full work-order list)
  const buckets = new Map<string, number>();
  for (const w of wos) {
    const key = (w.status || "open").toLowerCase();
    buckets.set(key, (buckets.get(key) ?? 0) + 1);
  }
  const segments = [...buckets.entries()].map(([k, v]) => ({
    label: t(STATUS_LABELS[k] ?? k),
    value: v,
    color: STATUS_COLORS[k] ?? "#8d8d8d",
  }));

  return (
    <div>
      <PageHeader
        title={t("概览")}
        subtitle={t("工业预测性维护控制台")}
        extra={
          <Button size="small" onClick={() => onGoto("alerts")}>
            {t("预警中心")} <RightOutlined />
          </Button>
        }
      />

      {error && <Alert type="error" showIcon closable message={error} onClose={() => setError("")} style={{ marginBottom: 16 }} />}

      {overview && (
        <>
          <Row gutter={[12, 12]} style={{ marginBottom: 16 }}>
            <Col xs={12} sm={8} lg={4}>
              <KpiCard title={t("设备总数")} value={overview.assets} tone="primary" />
            </Col>
            <Col xs={12} sm={8} lg={4}>
              <KpiCard title={t("未关闭工单")} value={overview.open_work_orders} tone="info" />
            </Col>
            <Col xs={12} sm={8} lg={4}>
              <KpiCard title={t("高风险工单")} value={overview.high_risk_work_orders} tone={overview.high_risk_work_orders > 0 ? "danger" : "neutral"} />
            </Col>
            <Col xs={12} sm={8} lg={4}>
              <KpiCard title={t("A 级关键设备")} value={overview.critical_assets} tone="warning" />
            </Col>
            <Col xs={12} sm={8} lg={4}>
              <KpiCard title={t("备件种类")} value={overview.spare_parts} tone="primary" />
            </Col>
            <Col xs={12} sm={8} lg={4}>
              <KpiCard title={t("库存预警")} value={overview.stock_alerts} tone={overview.stock_alerts > 0 ? "danger" : "neutral"} />
            </Col>
          </Row>

          <Row gutter={[16, 16]}>
            <Col xs={24} lg={14}>
              <Card size="small" title={t("工单状态分布")} style={{ borderRadius: 4 }}>
                {segments.length === 0 ? (
                  <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description={t("暂无数据")} />
                ) : (
                  <div style={{ display: "flex", gap: 24, alignItems: "center", flexWrap: "wrap" }}>
                    <Donut segments={segments} />
                    <div style={{ flex: 1, minWidth: 200 }}>
                      <ChartLegend segments={segments} />
                    </div>
                  </div>
                )}
              </Card>
            </Col>
            <Col xs={24} lg={10}>
              <Card
                size="small"
                title={t("预警事项")}
                style={{ borderRadius: 4 }}
                extra={
                  <Button type="link" size="small" style={{ padding: 0 }} onClick={() => onGoto("alerts")}>
                    {t("查看全部")}
                  </Button>
                }
              >
                {alerts.length === 0 ? (
                  <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description={t("暂无预警，一切正常。")} />
                ) : (
                  <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
                    {alerts.slice(0, 6).map((a, i) => (
                      <div key={i} style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 13, background: "#f7f8fa", padding: "8px 10px", borderRadius: 4 }}>
                        <span className="sa-dot" style={{ background: a.level === "high" ? palette.danger : a.level === "warn" ? palette.warning : palette.info }} />
                        <span style={{ fontWeight: 600 }} className="sa-mono">{a.asset_id || a.asset_name || "—"}</span>
                        <span style={{ color: "#525252", flex: 1, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{a.title}</span>
                        <StatusTag value={a.level === "high" ? "high" : a.level === "warn" ? "medium" : "low"} kind="priority" />
                      </div>
                    ))}
                  </div>
                )}
              </Card>
            </Col>
          </Row>

          <Row gutter={[16, 16]} style={{ marginTop: 16 }}>
            <Col xs={24} lg={12}>
              <Card
                size="small"
                title={t("近期未关闭工单")}
                style={{ borderRadius: 4 }}
                extra={
                  <Button type="link" size="small" style={{ padding: 0 }} onClick={() => onGoto("work_orders")}>
                    {t("查看全部")}
                  </Button>
                }
              >
                {overview.recent_work_orders.length === 0 ? (
                  <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description={t("暂无数据")} />
                ) : (
                  <div style={{ display: "flex", flexDirection: "column" }}>
                    {overview.recent_work_orders.map((w) => (
                      <div key={w.id} style={{ display: "flex", alignItems: "center", gap: 8, padding: "8px 0", borderBottom: "1px solid #f0f0f0", fontSize: 13 }}>
                        <span className="sa-mono" style={{ fontWeight: 600 }}>{w.id}</span>
                        <span style={{ color: "#525252", flex: 1, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                          {w.asset_id} · {w.description || "—"}
                        </span>
                        <StatusTag value={w.priority} kind="priority" />
                      </div>
                    ))}
                  </div>
                )}
              </Card>
            </Col>
            <Col xs={24} lg={12}>
              <Card
                size="small"
                title={t("近期设备")}
                style={{ borderRadius: 4 }}
                extra={
                  <Button type="link" size="small" style={{ padding: 0 }} onClick={() => onGoto("assets")}>
                    {t("查看全部")}
                  </Button>
                }
              >
                {overview.recent_assets.length === 0 ? (
                  <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description={t("暂无数据")} />
                ) : (
                  <div style={{ display: "flex", flexDirection: "column" }}>
                    {overview.recent_assets.map((a) => (
                      <div key={a.id} style={{ display: "flex", alignItems: "center", gap: 8, padding: "8px 0", borderBottom: "1px solid #f0f0f0", fontSize: 13 }}>
                        <span className="sa-mono" style={{ fontWeight: 600 }}>{a.id}</span>
                        <span style={{ color: "#525252", flex: 1 }}>{a.name} · {a.location || "—"}</span>
                        <StatusTag value={a.criticality} kind="criticality" />
                      </div>
                    ))}
                  </div>
                )}
              </Card>
            </Col>
          </Row>
        </>
      )}
    </div>
  );
}
