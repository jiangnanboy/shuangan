import { useEffect, useState } from "react";
import { Alert, App as AntApp, Button, Card, Empty, Input, Select, Tag } from "antd";
import {
  ApiError,
  CatalogItem,
  Connector,
  connectorCatalog,
  createConnector,
  deleteConnector,
  listConnectors,
  testConnector,
  updateConnector,
} from "../../api";
import { useI18n } from "../../i18n";
import PageHeader from "../../components/PageHeader";

export default function ConnectorsPanel({
  token,
  orgId,
  canConfigure,
}: {
  token: string;
  orgId: string;
  canConfigure: boolean;
}) {
  const { t } = useI18n();
  const { message, modal } = AntApp.useApp();
  const [catalog, setCatalog] = useState<CatalogItem[]>([]);
  const [rows, setRows] = useState<Connector[]>([]);
  const [showNew, setShowNew] = useState(false);
  const [name, setName] = useState("");
  const [type, setType] = useState("generic_cmms");
  const [settingsText, setSettingsText] = useState("{}");
  const [results, setResults] = useState<Record<string, { ok: boolean; message: string }>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const load = async (quiet = false) => {
    try {
      const [c, r] = await Promise.all([connectorCatalog(token, orgId), listConnectors(token, orgId)]);
      setCatalog(c);
      setRows(r);
      setResults((prev) => {
        const fresh = { ...prev };
        for (const id of Object.keys(fresh)) {
          if (!r.some((x) => x.id === id)) delete fresh[id];
        }
        return fresh;
      });
    } catch (err) {
      if (!quiet) setError(err instanceof ApiError ? err.message : String(err));
    }
  };

  useEffect(() => {
    setError("");
    if (orgId) void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [orgId]);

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
      await createConnector(token, orgId, { name: name.trim(), connector_type: type, settings, enabled: true });
      setName("");
      setSettingsText("{}");
      setShowNew(false);
      message.success("连接器已创建。");
      await load(true);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const runTest = async (id: string) => {
    setError("");
    setResults((prev) => ({ ...prev, [id]: { ok: true, message: t("测试中…") } }));
    try {
      const res = await testConnector(token, orgId, id);
      setResults((prev) => ({ ...prev, [id]: res }));
    } catch (err) {
      setResults((prev) => ({ ...prev, [id]: { ok: false, message: err instanceof ApiError ? err.message : String(err) } }));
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

  const removeRow = (row: Connector) => {
    modal.confirm({
      title: t("删除"),
      content: `确定删除连接器「${row.name}」吗？`,
      okText: t("删除"),
      okButtonProps: { danger: true },
      cancelText: t("取消"),
      onOk: async () => {
        try {
          await deleteConnector(token, orgId, row.id);
          message.success(`连接器「${row.name}」已删除。`);
          await load(true);
        } catch (err) {
          message.error(err instanceof ApiError ? err.message : String(err));
        }
      },
    });
  };

  return (
    <div>
      <PageHeader
        title={t("连接器配置")}
        subtitle={t("资产连接器（CMMS）将自动注入对话 Agent。")}
        extra={
          canConfigure && !showNew ? (
            <Button type="primary" onClick={() => setShowNew(true)}>
              + {t("新建连接器")}
            </Button>
          ) : undefined
        }
      />

      {error && <Alert type="error" showIcon closable message={error} onClose={() => setError("")} style={{ marginBottom: 16 }} />}

      <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
        {showNew && canConfigure && (
          <Card size="small" style={{ borderRadius: 4, borderStyle: "dashed", borderColor: "#c6c6c6" }}>
            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 12, marginBottom: 12 }}>
              <div>
                <div style={{ fontSize: 12, color: "#525252", marginBottom: 4 }}>{t("名称")}</div>
                <Input value={name} onChange={(e) => setName(e.target.value)} placeholder="例如：上海化工 CMMS" />
              </div>
              <div>
                <div style={{ fontSize: 12, color: "#525252", marginBottom: 4 }}>{t("类型")}</div>
                <Select
                  style={{ width: "100%" }}
                  value={type}
                  onChange={(v) => {
                    setType(v);
                    setSettingsText(v === "generic_cmms" ? '{"data_dir": ""}' : "{}");
                  }}
                  options={catalog.map((c) => ({
                    value: c.connector_type,
                    label: `${c.label}${c.asset_capable ? t("（资产源）") : ""}`,
                  }))}
                />
              </div>
            </div>
            <div style={{ fontSize: 12, color: "#525252", marginBottom: 4 }}>{t("设置（JSON；token/secret/api_key 等字段将加密存储）")}</div>
            <Input.TextArea
              value={settingsText}
              onChange={(e) => setSettingsText(e.target.value)}
              autoSize={{ minRows: 4, maxRows: 10 }}
              style={{ fontFamily: "monospace", fontSize: 12 }}
            />
            <div style={{ display: "flex", gap: 8, marginTop: 10 }}>
              <Button type="primary" loading={busy} onClick={() => void submitCreate()}>
                {busy ? t("请稍候…") : t("保存连接器")}
              </Button>
              <Button onClick={() => setShowNew(false)}>{t("取消")}</Button>
            </div>
          </Card>
        )}

        {rows.length === 0 && !showNew && (
          <Card size="small" style={{ borderRadius: 4 }}>
            <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description={<span style={{ color: "#8d8d8d" }}>{t("尚未配置连接器。")}</span>} />
          </Card>
        )}

        {rows.map((row) => {
          const meta = catalog.find((c) => c.connector_type === row.connector_type);
          const test = results[row.id];
          return (
            <Card key={row.id} size="small" style={{ borderRadius: 4 }}>
              <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 12, flexWrap: "wrap" }}>
                <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                  <span className="sa-dot" style={{ background: row.enabled ? "#24a148" : "#8d8d8d" }} />
                  <span style={{ fontWeight: 600, fontSize: 14 }}>{row.name}</span>
                  <Tag color="blue">{meta?.label ?? row.connector_type}</Tag>
                  {row.is_primary && <Tag color="green">{t("主资产源")}</Tag>}
                  {!row.enabled && <Tag>{t("已停用")}</Tag>}
                </div>
                {canConfigure && (
                  <div style={{ display: "flex", gap: 8 }}>
                    <Button size="small" onClick={() => void runTest(row.id)}>
                      {t("测试连接")}
                    </Button>
                    <Button size="small" onClick={() => void toggleEnabled(row)}>
                      {row.enabled ? t("停用") : t("启用")}
                    </Button>
                    <Button size="small" danger onClick={() => removeRow(row)}>
                      {t("删除")}
                    </Button>
                  </div>
                )}
              </div>
              <div style={{ fontSize: 12, color: "#8d8d8d", marginTop: 8 }}>
                {t("设置（机密已脱敏）")}：
                <code style={{ marginLeft: 4 }} className="sa-mono">{JSON.stringify(row.settings)}</code>
              </div>
              {test && (
                <div style={{ marginTop: 8 }}>
                  <span style={{ color: test.ok ? "#24a148" : "#da1e28", fontSize: 13 }}>
                    {test.ok ? "✓ " : "✗ "} {test.message}
                  </span>
                </div>
              )}
            </Card>
          );
        })}
      </div>
    </div>
  );
}
