import { useEffect, useState } from "react";
import { Alert, App as AntApp, AutoComplete, Button, Card, Checkbox, Input, Select, Tag } from "antd";
import {
  ApiError,
  LlmConfigInput,
  LlmProviderMeta,
  LlmStatus,
  llmCatalog,
  llmStatus,
  saveLlmConfig,
  testLlm,
} from "../../api";
import { useI18n } from "../../i18n";
import PageHeader from "../../components/PageHeader";

const LLM_FIELD_HINTS: Record<string, { api?: string; base?: string }> = {
  ollama: { base: "http://localhost:11434" },
  openai_compat: { api: "sk-…", base: "https://api.deepseek.com" },
};

const KNOWN_ENDPOINTS: { label: string; url: string; model: string }[] = [
  { label: "DeepSeek 官方", url: "https://api.deepseek.com", model: "deepseek-chat" },
  { label: "通义千问 · DashScope", url: "https://dashscope.aliyuncs.com/compatible-mode/v1", model: "qwen-plus" },
  { label: "OpenAI 官方", url: "https://api.openai.com/v1", model: "gpt-4o-mini" },
];

const KNOWN_MODELS = ["deepseek-chat", "deepseek-reasoner", "qwen-plus", "qwen-max", "gpt-4o-mini"];

export default function LLMPanel({
  token,
  orgId,
  canConfigure,
}: {
  token: string;
  orgId: string;
  canConfigure: boolean;
}) {
  const { t } = useI18n();
  const { message } = AntApp.useApp();
  const [meta, setMeta] = useState<LlmProviderMeta[]>([]);
  const [configured, setConfigured] = useState<LlmStatus["configured"]>(null);
  const [active, setActive] = useState({ provider: "", model: "", source: "none", global: "" });
  const [provider, setProvider] = useState("ollama");
  const [model, setModel] = useState("");
  const [apiKey, setApiKey] = useState("");
  const [baseUrl, setBaseUrl] = useState("");
  const [enabled, setEnabled] = useState(false);
  const [test, setTest] = useState<{ ok: boolean; message: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const metaOf = (p: string): LlmProviderMeta | undefined => meta.find((m) => m.provider === p);
  const hints = LLM_FIELD_HINTS[provider] ?? {};

  const applyStatus = (st: LlmStatus) => {
    setConfigured(st.configured);
    setActive({ provider: st.active_provider, model: st.active_model, source: st.active_source, global: st.global_default });
    const legacyDeepseek = st.configured?.provider === "deepseek";
    setProvider(legacyDeepseek ? "openai_compat" : (st.configured?.provider ?? "ollama"));
    setModel(st.configured?.model ?? "");
    setApiKey(st.configured?.api_key ?? "");
    setBaseUrl(legacyDeepseek && !st.configured?.base_url ? "https://api.deepseek.com" : (st.configured?.base_url ?? ""));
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
    if (orgId) void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [orgId]);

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
    try {
      await saveLlmConfig(token, orgId, payload());
      await load();
      message.success("已保存：模型配置已更新，对话 Agent 将在下次会话使用新配置。");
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
    setTest({ ok: true, message: t("测试中…") });
    try {
      const res = await testLlm(token, orgId, payload());
      setTest(res);
    } catch (err) {
      setTest({ ok: false, message: err instanceof ApiError ? err.message : String(err) });
    } finally {
      setBusy(false);
    }
  };

  const activeChip =
    active.source === "org" ? (
      <Tag color="success">{t("当前生效")}：{active.model}{t("（组织配置）")}</Tag>
    ) : active.source === "global" ? (
      <Tag color="warning">{t("当前生效")}：{active.model}{t("（全局默认，组织配置可覆盖）")}</Tag>
    ) : (
      <Tag color="warning">{t("尚未配置模型——对话时将提示未接入 LLM")}</Tag>
    );

  const label = (text: string) => (
    <div style={{ fontSize: 12, color: "#525252", marginBottom: 4 }}>{text}</div>
  );

  return (
    <div style={{ maxWidth: 760 }}>
      <PageHeader title={t("模型设置")} extra={activeChip} />

      {error && <Alert type="error" showIcon closable message={error} onClose={() => setError("")} style={{ marginBottom: 12 }} />}
      {!canConfigure && <Alert type="info" showIcon style={{ marginBottom: 12 }} message={t("当前角色为只读，模型设置为只读视图。")} />}

      <Card size="small" style={{ borderRadius: 4 }}>
        <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 12, marginBottom: 12 }}>
          <div>
            {label(t("提供商"))}
            <Select
              style={{ width: "100%" }}
              value={provider}
              disabled={!canConfigure}
              onChange={(p) => {
                setProvider(p);
                setTest(null);
                if (!configured) {
                  setApiKey("");
                  setModel("");
                  setBaseUrl("");
                }
              }}
              options={meta.map((m) => ({ value: m.provider, label: m.label }))}
            />
            <div style={{ fontSize: 12, color: "#8d8d8d", marginTop: 6 }}>{metaOf(provider)?.description}</div>
          </div>
          <div>
            {label(t("模型名称"))}
            <AutoComplete
              style={{ width: "100%" }}
              value={model}
              disabled={!canConfigure}
              onChange={setModel}
              options={provider === "openai_compat" ? KNOWN_MODELS.map((m) => ({ value: m })) : []}
              placeholder={metaOf(provider)?.model_hint ? `如 ${metaOf(provider)?.model_hint}` : ""}
            />
            <div style={{ fontSize: 12, color: "#8d8d8d", marginTop: 6 }}>{t("仅填模型名，勿带提供商前缀。")}</div>
          </div>
        </div>

        {provider !== "ollama" && (
          <div style={{ marginBottom: 12 }}>
            {label(t("API Key（加密存储，绝不回显明文）"))}
            <Input.Password value={apiKey} disabled={!canConfigure} placeholder={hints.api ?? ""} onChange={(e) => setApiKey(e.target.value)} />
          </div>
        )}

        {(metaOf(provider)?.needs_base_url ?? false) && (
          <div style={{ marginBottom: 12 }}>
            {label(t("Base URL"))}
            <AutoComplete
              style={{ width: "100%" }}
              value={baseUrl}
              disabled={!canConfigure}
              onChange={setBaseUrl}
              options={KNOWN_ENDPOINTS.map((e) => ({ value: e.url, label: t(e.label) }))}
              placeholder={hints.base ?? "https://…"}
            />
            {provider === "openai_compat" && (
              <div style={{ display: "flex", gap: 6, flexWrap: "wrap", marginTop: 8 }}>
                {KNOWN_ENDPOINTS.map((e) => (
                  <Button
                    key={e.url}
                    size="small"
                    disabled={!canConfigure}
                    onClick={() => {
                      setBaseUrl(e.url);
                      if (!model.trim()) setModel(e.model);
                    }}
                  >
                    {t(e.label)}
                  </Button>
                ))}
              </div>
            )}
          </div>
        )}

        <Checkbox checked={enabled} disabled={!canConfigure} onChange={(e) => setEnabled(e.target.checked)} style={{ marginBottom: 12 }}>
          {t("启用该模型（用于本组织对话 Agent）")}
        </Checkbox>

        {test && (
          <div style={{ marginBottom: 12 }}>
            <span style={{ color: test.ok ? "#24a148" : "#da1e28", fontSize: 13 }}>
              {test.ok ? "✓ " : "✗ "} {test.message}
            </span>
          </div>
        )}

        {canConfigure && (
          <div style={{ display: "flex", gap: 10 }}>
            <Button type="primary" loading={busy} onClick={() => void save()}>
              {busy ? t("请稍候…") : t("保存配置")}
            </Button>
            <Button disabled={busy} onClick={() => void runTest()}>
              {t("测试连接")}
            </Button>
          </div>
        )}
      </Card>
    </div>
  );
}
