import type { ReactNode } from "react";
import { Layout, Menu } from "antd";
import type { MenuProps } from "antd";

const { Sider, Header, Content } = Layout;

export interface ShellNavGroup {
  key: string;
  label: string;
  children: { key: string; label: string; icon?: ReactNode }[];
}

/** Main application shell: dark sidebar nav + light header + content. */
export default function AppShell({
  brand,
  brandSub,
  menuGroups,
  selectedKey,
  onSelect,
  headerLeft,
  headerRight,
  footer,
  children,
}: {
  brand: ReactNode;
  brandSub?: ReactNode;
  menuGroups: ShellNavGroup[];
  selectedKey: string;
  onSelect: (key: string) => void;
  headerLeft: ReactNode;
  headerRight: ReactNode;
  footer?: ReactNode;
  children: ReactNode;
}) {
  const items: MenuProps["items"] = menuGroups.map((g) => ({
    key: g.key,
    type: "group" as const,
    label: g.label,
    children: g.children.map((c) => ({ key: c.key, icon: c.icon, label: c.label })),
  }));

  return (
    <Layout style={{ minHeight: "100vh" }}>
      <Sider width={224} className="sa-sider" trigger={null}>
        <div className="sa-sider-brand">
          <span className="sa-brand-mark">SA</span>
          <div style={{ lineHeight: 1.2 }}>
            {brand}
            {brandSub && <small>{brandSub}</small>}
          </div>
        </div>
        <div style={{ flex: 1, overflowY: "auto", padding: "8px 8px 0", minHeight: 0 }}>
          <Menu
            theme="dark"
            mode="inline"
            items={items}
            selectedKeys={[selectedKey]}
            onClick={(e) => onSelect(e.key)}
            style={{ background: "#161616", borderInlineEnd: 0 }}
          />
        </div>
        {footer && <div className="sa-sider-footer">{footer}</div>}
      </Sider>
      <Layout style={{ minWidth: 0 }}>
        <Header className="sa-header">
          <div style={{ display: "flex", alignItems: "center", minWidth: 0 }}>{headerLeft}</div>
          <div style={{ display: "flex", alignItems: "center", gap: 8, flex: "none" }}>{headerRight}</div>
        </Header>
        <Content className="sa-content">{children}</Content>
      </Layout>
    </Layout>
  );
}
