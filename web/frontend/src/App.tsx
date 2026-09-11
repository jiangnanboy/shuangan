import { useState } from "react";
import { App as AntApp, ConfigProvider } from "antd";
import zhCN from "antd/locale/zh_CN";
import enUS from "antd/locale/en_US";
import { LangProvider, useI18n } from "./i18n";
import { Tokens, clearTokens, loadTokens, saveTokens } from "./api";
import { themeConfig } from "./theme";
import { AcceptInviteView, AuthView, JoinForLoggedIn, ResetPasswordView } from "./views/AuthViews";
import Console from "./views/Console";

type UrlToken = { kind: "invite" | "reset"; value: string } | null;

function Root() {
  const [tokens, setTokens] = useState<Tokens | null>(() => loadTokens());
  const [urlToken, setUrlToken] = useState<UrlToken>(() => {
    const params = new URLSearchParams(window.location.search);
    const invite = params.get("invite");
    const reset = params.get("reset");
    if (invite) return { kind: "invite", value: invite };
    if (reset) return { kind: "reset", value: reset };
    return null;
  });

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
    if (urlToken?.kind === "invite") return <JoinForLoggedIn token={urlToken.value} onDone={clearUrlToken} />;
    return <Console tokens={tokens} onLogout={handleLogout} />;
  }
  if (urlToken?.kind === "invite") {
    return <AcceptInviteView token={urlToken.value} onAuthed={(t) => { handleAuthed(t); clearUrlToken(); }} />;
  }
  if (urlToken?.kind === "reset") {
    return <ResetPasswordView token={urlToken.value} onDone={clearUrlToken} />;
  }
  return <AuthView onAuthed={handleAuthed} />;
}

function ThemedApp() {
  const { lang } = useI18n();
  return (
    <ConfigProvider theme={themeConfig} locale={lang === "en" ? enUS : zhCN}>
      <AntApp>
        <Root />
      </AntApp>
    </ConfigProvider>
  );
}

export default function App() {
  return (
    <LangProvider>
      <ThemedApp />
    </LangProvider>
  );
}
