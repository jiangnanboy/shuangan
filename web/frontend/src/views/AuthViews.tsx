import { ReactNode, useEffect, useState } from "react";
import { Alert, Button, Divider, Form, Input, Segmented, Select } from "antd";
import { LockOutlined, MailOutlined, UserOutlined } from "@ant-design/icons";
import {
  ApiError,
  RegistrationTarget,
  Tokens,
  acceptInvite,
  confirmPasswordReset,
  joinInvite,
  login,
  register,
  registrationTargets,
  requestPasswordReset,
} from "../api";
import { useI18n } from "../i18n";

/* ------------------------------- shell ---------------------------------- */

function AuthShell({ title, subtitle, children }: { title: string; subtitle?: string; children: ReactNode }) {
  const { t } = useI18n();
  return (
    <div className="sa-auth-backdrop">
      <div className="sa-auth-card">
        <div style={{ marginBottom: 20, textAlign: "center" }}>
          <div className="sa-brand-mark sa-brand-mark--lg" style={{ margin: "0 auto 16px" }}>
            SA
          </div>
          <div className="sa-auth-badge">{t("工业预测性维护控制台")}</div>
          <div style={{ fontSize: 22, fontWeight: 700, marginTop: 6 }}>{title}</div>
          {subtitle && <div style={{ fontSize: 12, color: "#8d8d8d", marginTop: 6 }}>{subtitle}</div>}
        </div>
        <div style={{ background: "#fff", border: "1px solid #e0e0e0", borderRadius: 6, padding: "24px 24px 20px" }}>
          {children}
        </div>
      </div>
    </div>
  );
}

function errText(err: unknown): string {
  return err instanceof ApiError ? err.message : String(err);
}

/* --------------------------- ResetPasswordView --------------------------- */

export function ResetPasswordView({ token, onDone }: { token: string; onDone: () => void }) {
  const { t } = useI18n();
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);
  const [error, setError] = useState("");

  const submit = async () => {
    setBusy(true);
    setError("");
    try {
      const res = await confirmPasswordReset(token, password);
      setDone(res.ok);
      if (!res.ok) setError(res.message);
    } catch (err) {
      setError(errText(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <AuthShell title={t("设置新密码")}>
      {done ? (
        <>
          <Alert type="success" showIcon style={{ marginBottom: 16 }} message={t("密码已重置，请用新密码登录。")} />
          <Button type="primary" block size="large" onClick={onDone}>
            {t("去登录")}
          </Button>
        </>
      ) : (
        <Form layout="vertical" requiredMark={false} onFinish={submit}>
          {error && <Alert type="error" showIcon style={{ marginBottom: 16 }} message={error} />}
          <Form.Item label={t("新密码（至少 8 位）")} style={{ marginBottom: 18 }}>
            <Input.Password
              size="large"
              required
              minLength={8}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              prefix={<LockOutlined style={{ color: "#8d8d8d" }} />}
              placeholder="≥ 8"
            />
          </Form.Item>
          <Button type="primary" block size="large" htmlType="submit" loading={busy}>
            {busy ? t("请稍候…") : t("保存新密码")}
          </Button>
        </Form>
      )}
    </AuthShell>
  );
}

/* --------------------------- AcceptInviteView ---------------------------- */

export function AcceptInviteView({ token, onAuthed }: { token: string; onAuthed: (t: Tokens) => void }) {
  const { t } = useI18n();
  const [fullName, setFullName] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const submit = async () => {
    setBusy(true);
    setError("");
    try {
      onAuthed(await acceptInvite(token, fullName || "新成员", password));
    } catch (err) {
      setError(errText(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <AuthShell title={t("接受组织邀请")} subtitle={t("创建账号后将自动加入该组织")}>
      <Form layout="vertical" requiredMark={false} onFinish={submit}>
        {error && <Alert type="error" showIcon style={{ marginBottom: 16 }} message={error} />}
        <Form.Item label={t("姓名")} style={{ marginBottom: 14 }}>
          <Input size="large" value={fullName} onChange={(e) => setFullName(e.target.value)} prefix={<UserOutlined style={{ color: "#8d8d8d" }} />} placeholder={t("显示名称")} />
        </Form.Item>
        <Form.Item label={t("密码（至少 8 位）")} style={{ marginBottom: 18 }}>
          <Input.Password size="large" required minLength={8} value={password} onChange={(e) => setPassword(e.target.value)} prefix={<LockOutlined style={{ color: "#8d8d8d" }} />} placeholder="≥ 8" />
        </Form.Item>
        <Button type="primary" block size="large" htmlType="submit" loading={busy}>
          {busy ? t("请稍候…") : t("接受邀请并加入")}
        </Button>
      </Form>
    </AuthShell>
  );
}

/* --------------------------- JoinForLoggedIn ---------------------------- */

export function JoinForLoggedIn({ token, onDone }: { token: string; onDone: () => void }) {
  const { t } = useI18n();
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
          setError(errText(err));
        }
      });
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return (
    <AuthShell title={t("加入组织")}>
      {busy ? (
        <div style={{ color: "#8d8d8d", fontSize: 13, textAlign: "center" }}>{t("正在将当前账号加入组织…")}</div>
      ) : (
        <>
          <Alert type="error" showIcon style={{ marginBottom: 16 }} message={error || "加入失败"} />
          <Button type="primary" block size="large" onClick={onDone}>
            {t("返回控制台")}
          </Button>
        </>
      )}
    </AuthShell>
  );
}

/* -------------------------------- AuthView ------------------------------ */

type AuthPanel = "login" | "register" | "forgot";

export function AuthView({ onAuthed }: { onAuthed: (t: Tokens) => void }) {
  const { t } = useI18n();
  const [panel, setPanel] = useState<AuthPanel>("register");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [fullName, setFullName] = useState("");
  const [orgName, setOrgName] = useState("");
  const [targets, setTargets] = useState<RegistrationTarget[]>([]);
  const [joinOrgId, setJoinOrgId] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [forgotDone, setForgotDone] = useState("");

  useEffect(() => {
    registrationTargets()
      .then((rows) => {
        setTargets(rows);
        if (rows.length === 1) setJoinOrgId(rows[0].organization_id);
      })
      .catch(() => undefined);
  }, []);

  const joiningOrg = Boolean(joinOrgId);

  const switchPanel = (next: AuthPanel) => {
    setPanel(next);
    setError("");
    setForgotDone("");
  };

  const submit = async () => {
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
      const tok = await register(
        joiningOrg
          ? { email, password, full_name: fullName || "新用户", organization_id: joinOrgId }
          : { email, password, full_name: fullName || "新用户", organization_name: orgName.trim() || fullName.trim() || "我的组织" },
      );
      onAuthed(tok);
    } catch (err) {
      setError(errText(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <AuthShell title={t("双安控制台")} subtitle={t("登录到您的组织控制台")}>
      {panel !== "forgot" && (
        <Segmented
          block
          size="large"
          value={panel}
          onChange={(v) => switchPanel(v as AuthPanel)}
          options={[
            { label: t("注册"), value: "register" },
            { label: t("登录"), value: "login" },
          ]}
          style={{ marginBottom: 20 }}
        />
      )}

      <Form layout="vertical" requiredMark={false} onFinish={submit}>
        {panel === "forgot" ? (
          <>
            <div style={{ fontSize: 12, color: "#8d8d8d", marginBottom: 16 }}>{t("输入账号邮箱，我们会发送密码重置邮件")}</div>
            {forgotDone && <Alert type="success" showIcon style={{ marginBottom: 16 }} message={forgotDone} />}
            {error && <Alert type="error" showIcon style={{ marginBottom: 16 }} message={error} />}
            <Form.Item label={t("邮箱")} style={{ marginBottom: 18 }}>
              <Input size="large" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} prefix={<MailOutlined style={{ color: "#8d8d8d" }} />} placeholder="you@company.com" />
            </Form.Item>
            <Button type="primary" block size="large" htmlType="submit" loading={busy}>
              {busy ? t("请稍候…") : t("发送重置邮件")}
            </Button>
            <Divider plain style={{ margin: "16px 0 10px" }} />
            <div style={{ textAlign: "center" }}>
              <Button type="link" onClick={() => switchPanel("login")}>
                {t("返回登录")}
              </Button>
            </div>
          </>
        ) : (
          <>
            {panel === "register" && targets.length > 0 && (
              <Form.Item label={t("加入的组织（开放注册）")} style={{ marginBottom: 14 }}>
                <Select
                  size="large"
                  value={joinOrgId}
                  onChange={setJoinOrgId}
                  options={[{ value: "", label: t("创建新组织") }, ...targets.map((x) => ({ value: x.organization_id, label: x.name }))]}
                />
              </Form.Item>
            )}
            {panel === "register" && !joiningOrg && (
              <Form.Item label={t("组织名称")} style={{ marginBottom: 14 }}>
                <Input size="large" value={orgName} onChange={(e) => setOrgName(e.target.value)} placeholder="例如：上海化工一厂" />
              </Form.Item>
            )}
            <Form.Item label={t("姓名")} style={{ marginBottom: 14 }}>
              <Input size="large" value={fullName} onChange={(e) => setFullName(e.target.value)} prefix={<UserOutlined style={{ color: "#8d8d8d" }} />} placeholder={t("显示名称")} />
            </Form.Item>
            <Form.Item label={t("邮箱")} style={{ marginBottom: 14 }}>
              <Input size="large" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} prefix={<MailOutlined style={{ color: "#8d8d8d" }} />} placeholder="you@company.com" />
            </Form.Item>
            <Form.Item label={t("密码（至少 8 位）")} style={{ marginBottom: 14 }}>
              <Input.Password size="large" required minLength={8} value={password} onChange={(e) => setPassword(e.target.value)} prefix={<LockOutlined style={{ color: "#8d8d8d" }} />} placeholder="≥ 8" />
            </Form.Item>
            {panel === "login" && (
              <div style={{ textAlign: "right", marginBottom: 10 }}>
                <Button type="link" size="small" onClick={() => switchPanel("forgot")}>
                  {t("忘记密码？")}
                </Button>
              </div>
            )}
            {error && <Alert type="error" showIcon style={{ marginBottom: 16 }} message={error} />}
            <Button type="primary" block size="large" htmlType="submit" loading={busy}>
              {busy ? t("请稍候…") : panel === "login" ? t("登录") : joiningOrg ? t("注册并加入") : t("创建组织并开始")}
            </Button>
          </>
        )}
      </Form>
    </AuthShell>
  );
}
