import { useEffect, useState } from "react";
import {
  Alert,
  Button,
  Card,
  Checkbox,
  Descriptions,
  Drawer,
  Empty,
  Input,
  Select,
  Table,
  Tabs,
} from "antd";
import type { TableColumnsType } from "antd";
import {
  ApiError,
  AlertItem,
  AssetDetail,
  AssetRow,
  SpareRow,
  WoRow,
  opsAlerts,
  opsAsset,
  opsAssets,
  opsSpareParts,
  opsWorkOrders,
} from "../api";
import { useI18n } from "../i18n";
import PageHeader from "../components/PageHeader";
import StatusTag from "../components/StatusTag";

export type OpsTab = "assets" | "work_orders" | "spare_parts" | "alerts";

const TAB_META: { key: OpsTab; label: string; sub: string }[] = [
  { key: "assets", label: "设备台账", sub: "设备档案与关键度分级" },
  { key: "work_orders", label: "工单管理", sub: "纠正/预防/预测/改进工单" },
  { key: "spare_parts", label: "备件库存", sub: "库存与再订购点追踪" },
  { key: "alerts", label: "预警中心", sub: "高风险工单与低库存备件" },
];

export default function OpsView({
  token,
  orgId,
  tab,
  onTabChange,
}: {
  token: string;
  orgId: string;
  tab: OpsTab;
  onTabChange: (t: OpsTab) => void;
}) {
  const { t } = useI18n();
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
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!orgId) return;
    let cancelled = false;
    setLoading(true);
    setError("");
    const run = async () => {
      try {
        if (tab === "assets") {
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
  }, [orgId, tab, search, woStatus, belowReorder]);

  const openDetail = async (assetId: string) => {
    setDetail(null);
    try {
      setDetail(await opsAsset(token, orgId, assetId));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : String(err));
    }
  };

  const meta = TAB_META.find((m) => m.key === tab)!;

  const assetColumns: TableColumnsType<AssetRow> = [
    {
      title: "设备 ID",
      dataIndex: "id",
      width: 150,
      render: (id: string, a) => (
        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <Button type="link" style={{ padding: 0, fontWeight: 600 }} onClick={() => void openDetail(id)}>
            {id}
          </Button>
          <StatusTag value={a.criticality} kind="criticality" />
        </div>
      ),
    },
    { title: t("名称"), dataIndex: "name", render: (v: string) => v || "—" },
    { title: t("类型"), dataIndex: "type", render: (v: string) => v || "—" },
    { title: t("位置"), dataIndex: "location", render: (v: string) => v || "—" },
    { title: t("厂商"), dataIndex: "manufacturer", render: (v: string) => v || "—" },
    { title: t("型号"), dataIndex: "model", render: (v: string) => v || "—" },
    { title: t("状态"), dataIndex: "status", render: (v: string) => (v ? <StatusTag value={v} kind="status" /> : "—") },
  ];

  const woColumns: TableColumnsType<WoRow> = [
    { title: t("工单"), dataIndex: "id", width: 150, render: (v: string) => <span className="sa-mono" style={{ fontWeight: 600 }}>{v}</span> },
    { title: t("设备"), dataIndex: "asset_id", width: 120, render: (v: string) => <span className="sa-mono">{v}</span> },
    { title: t("类型"), dataIndex: "type", render: (v: string) => v || "—" },
    { title: t("优先级"), dataIndex: "priority", width: 110, render: (v: string) => <StatusTag value={v} kind="priority" /> },
    { title: t("状态"), dataIndex: "status", width: 110, render: (v: string) => <StatusTag value={v} kind="status" /> },
    { title: t("描述"), dataIndex: "description", render: (v: string, w) => v || w.asset_id || "—" },
  ];

  const spareColumns: TableColumnsType<SpareRow> = [
    { title: t("备件"), dataIndex: "name", render: (v: string, p) => <span><span className="sa-mono">{p.id}</span> · {v}</span> },
    { title: t("SKU"), dataIndex: "sku", render: (v: string) => <span className="sa-mono">{v || "—"}</span> },
    {
      title: t("库存"),
      dataIndex: "quantity_on_hand",
      width: 140,
      render: (v: string, p) => {
        const low = Number(v) < Number(p.reorder_point);
        return (
          <span style={{ fontWeight: 600, color: low ? "#da1e28" : "#161616" }}>
            {v} / {p.reorder_point}
          </span>
        );
      },
    },
    { title: t("再订购点"), dataIndex: "reorder_point", width: 110 },
    { title: t("兼容设备"), dataIndex: "compatible_assets", render: (v: string[]) => (v || []).join(", ") || "—" },
  ];

  const toolbar =
    tab === "assets" ? (
      <Input.Search
        allowClear
        style={{ width: 300 }}
        value={searchInput}
        onChange={(e) => setSearchInput(e.target.value)}
        onSearch={(v) => setSearch(v.trim())}
        placeholder={t("设备 ID / 名称 / 位置")}
        enterButton={t("搜索")}
      />
    ) : tab === "work_orders" ? (
      <Select
        style={{ width: 150 }}
        value={woStatus}
        onChange={setWoStatus}
        options={[
          { value: "open", label: t("未关闭") },
          { value: "closed", label: t("已关闭") },
          { value: "", label: t("全部") },
        ]}
      />
    ) : tab === "spare_parts" ? (
      <Checkbox checked={belowReorder} onChange={(e) => setBelowReorder(e.target.checked)}>
        {t("仅显示低于再订购点")}
      </Checkbox>
    ) : undefined;

  const emptyText = (total: number) => (
    <div style={{ padding: 20, color: "#8d8d8d" }}>{t("共 {n} 条", { n: total })}</div>
  );

  return (
    <div>
      <PageHeader title={t(meta.label)} subtitle={t(meta.sub)} />

      <Card size="small" style={{ borderRadius: 4 }} styles={{ body: { padding: 0 } }}>
        <Tabs
          activeKey={tab}
          onChange={(k) => onTabChange(k as OpsTab)}
          items={TAB_META.map((m) => ({ key: m.key, label: t(m.label) }))}
          tabBarExtraContent={toolbar}
          style={{ padding: "0 16px" }}
        />

        <div style={{ padding: "0 16px 16px" }}>
          {error && <Alert type="error" showIcon closable message={error} onClose={() => setError("")} style={{ marginBottom: 12 }} />}

          {tab === "assets" && (
            <Table<AssetRow>
              rowKey="id"
              size="middle"
              loading={loading}
              columns={assetColumns}
              dataSource={assets}
              pagination={{ pageSize: 10, showSizeChanger: false, hideOnSinglePage: true }}
              locale={{ emptyText: emptyText(assetTotal) }}
            />
          )}

          {tab === "work_orders" && (
            <Table<WoRow>
              rowKey="id"
              size="middle"
              loading={loading}
              columns={woColumns}
              dataSource={wos}
              pagination={{ pageSize: 10, showSizeChanger: false, hideOnSinglePage: true }}
              locale={{ emptyText: emptyText(woTotal) }}
            />
          )}

          {tab === "spare_parts" && (
            <Table<SpareRow>
              rowKey={(p) => p.id || p.sku || p.name}
              size="middle"
              loading={loading}
              columns={spareColumns}
              dataSource={spares}
              pagination={{ pageSize: 10, showSizeChanger: false, hideOnSinglePage: true }}
              locale={{ emptyText: emptyText(spareTotal) }}
            />
          )}

          {tab === "alerts" && (
            <>
              {alertItems.length === 0 ? (
                <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description={<span style={{ color: "#8d8d8d" }}>{t("暂无预警，一切正常。")}</span>} />
              ) : (
                <div style={{ display: "flex", flexDirection: "column" }}>
                  {alertItems.map((a, i) => (
                    <div key={i} style={{ display: "flex", alignItems: "center", gap: 10, padding: "10px 0", borderBottom: "1px solid #f0f0f0", fontSize: 13 }}>
                      <StatusTag value={a.level === "high" ? "high" : a.level === "warn" ? "medium" : "low"} kind="priority" />
                      <span className="sa-mono" style={{ fontWeight: 600 }}>{a.asset_id || a.asset_name || "—"}</span>
                      <span style={{ color: "#525252", flex: 1 }}>{a.title}</span>
                      {a.kind === "work_order" && (
                        <Button size="small" type="link" style={{ padding: 0 }} onClick={() => a.asset_id && void openDetail(a.asset_id)}>
                          {t("详情")}
                        </Button>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </>
          )}
        </div>
      </Card>

      <Drawer width={560} open={Boolean(detail)} onClose={() => setDetail(null)} title={detail ? `${detail.asset.id} · ${detail.asset.name}` : ""} footer={<div style={{ textAlign: "right" }}><Button onClick={() => setDetail(null)}>{t("关闭")}</Button></div>}>
        {detail && (
          <>
            <Descriptions
              column={2}
              size="small"
              style={{ marginBottom: 16 }}
              items={[
                { key: "type", label: t("类型"), children: detail.asset.type || "—" },
                { key: "loc", label: t("位置"), children: detail.asset.location || "—" },
                { key: "mfr", label: t("厂商"), children: detail.asset.manufacturer || "—" },
                { key: "model", label: t("型号"), children: detail.asset.model || "—" },
                { key: "crit", label: t("关键度"), children: <StatusTag value={detail.asset.criticality} kind="criticality" /> },
                { key: "status", label: t("状态"), children: detail.asset.status ? <StatusTag value={detail.asset.status} kind="status" /> : "—" },
              ]}
            />
            <div style={{ fontWeight: 600, fontSize: 13, margin: "14px 0 8px" }}>{t("未关闭工单（{n}）", { n: detail.open_work_orders.length })}</div>
            <div style={{ display: "flex", flexDirection: "column" }}>
              {detail.open_work_orders.map((w) => (
                <div key={w.id} style={{ display: "flex", alignItems: "center", gap: 8, padding: "8px 0", borderBottom: "1px solid #f0f0f0", fontSize: 13 }}>
                  <span className="sa-mono" style={{ fontWeight: 600 }}>{w.id}</span>
                  <span style={{ color: "#525252", flex: 1 }}>{w.description || "—"}</span>
                  <StatusTag value={w.priority} kind="priority" />
                </div>
              ))}
              {detail.open_work_orders.length === 0 && <div style={{ color: "#8d8d8d", fontSize: 13 }}>{t("暂无数据")}</div>}
            </div>
            <div style={{ fontWeight: 600, fontSize: 13, margin: "14px 0 8px" }}>{t("兼容备件（{n}）", { n: detail.compatible_spares.length })}</div>
            <div style={{ display: "flex", flexDirection: "column" }}>
              {detail.compatible_spares.map((p) => (
                <div key={p.id} style={{ padding: "8px 0", borderBottom: "1px solid #f0f0f0", fontSize: 13 }}>
                  <span className="sa-mono">{p.id}</span> · {p.name}
                </div>
              ))}
              {detail.compatible_spares.length === 0 && <div style={{ color: "#8d8d8d", fontSize: 13 }}>{t("暂无数据")}</div>}
            </div>
          </>
        )}
      </Drawer>
    </div>
  );
}
