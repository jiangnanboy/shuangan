import type { ThemeConfig } from "antd";

/**
 * Industrial design tokens — single source of truth.
 * IBM Carbon-inspired palette: steel blues, high-contrast greys, restrained
 * status colours. Industrial consoles favour information density, clear
 * hierarchy and calm surfaces over decorative gradients.
 */
export const palette = {
  primary: "#0f62fe",
  primaryHover: "#0043ce",
  primaryActive: "#002d9c",
  success: "#24a148",
  warning: "#f1c21b",
  warningText: "#8a5a00",
  danger: "#da1e28",
  info: "#4589ff",

  text: "#161616",
  textSecondary: "#525252",
  textMuted: "#8d8d8d",
  textInverse: "#f4f4f4",

  border: "#e0e0e0",
  borderStrong: "#c6c6c6",
  bgLayout: "#f4f4f4",
  bgContainer: "#ffffff",
  bgSubtle: "#f7f8fa",
  bgRowHover: "#f0f3f7",

  /** Dark sidebar (Carbon gray-100 family) */
  siderBg: "#161616",
  siderBgElevated: "#1f1f1f",
  siderHover: "#262626",
  siderBorder: "#333333",
  siderText: "#c6c6c6",
  siderTextActive: "#ffffff",
} as const;

export const FONT_STACK =
  "'Inter', 'Segoe UI', system-ui, -apple-system, 'PingFang SC', 'Microsoft YaHei', sans-serif";

export const MONO_STACK =
  "'IBM Plex Mono', 'SFMono-Regular', 'JetBrains Mono', Consolas, 'Courier New', monospace";

/** Ant Design theme — dense, flat, enterprise. */
export const themeConfig: ThemeConfig = {
  token: {
    colorPrimary: palette.primary,
    colorInfo: palette.primary,
    colorSuccess: palette.success,
    colorError: palette.danger,
    colorWarning: palette.warning,
    colorTextBase: palette.text,
    colorBgLayout: palette.bgLayout,
    colorBgContainer: palette.bgContainer,
    colorBorder: palette.border,
    colorBorderSecondary: palette.border,
    fontFamily: FONT_STACK,
    fontSize: 14,
    borderRadius: 4,
    borderRadiusLG: 6,
    controlHeight: 34,
    controlHeightLG: 40,
    boxShadow: "0 1px 2px rgba(0, 0, 0, 0.06)",
    boxShadowSecondary: "0 4px 16px rgba(0, 0, 0, 0.08)",
    wireframe: false,
  },
  components: {
    Layout: {
      headerBg: palette.bgContainer,
      headerHeight: 56,
      headerPadding: "0 20px",
      bodyBg: palette.bgLayout,
      siderBg: palette.siderBg,
    },
    Menu: {
      // light menu (used inside content when needed)
      itemBorderRadius: 4,
      itemSelectedBg: "#e8f0fe",
      itemSelectedColor: palette.primary,
      itemHeight: 40,
      // dark menu (main sidebar)
      darkItemBg: palette.siderBg,
      darkSubMenuItemBg: palette.siderBg,
      darkItemColor: palette.siderText,
      darkItemHoverBg: palette.siderHover,
      darkItemHoverColor: palette.siderTextActive,
      darkItemSelectedBg: palette.primary,
      darkItemSelectedColor: palette.siderTextActive,
      darkGroupTitleColor: "#6f6f6f",
    },
    Table: {
      headerBg: "#f4f4f4",
      headerColor: palette.textSecondary,
      borderColor: palette.border,
      rowHoverBg: palette.bgRowHover,
      cellPaddingBlockSM: 8,
      cellPaddingBlock: 10,
    },
    Card: {
      headerBg: "transparent",
      paddingLG: 16,
    },
    Segmented: { itemSelectedBg: "#ffffff", trackBg: "#e0e4ea" },
    Button: { primaryShadow: "none", defaultShadow: "none" },
    Tabs: { horizontalMargin: "0" },
    Statistic: { contentFontSize: 26 },
    Descriptions: { labelBg: "#f7f8fa" },
  },
};

/** Tone helper shared by status tags / KPI accents. */
export type Tone = "success" | "warning" | "danger" | "info" | "neutral" | "primary";

export const toneColor: Record<Tone, string> = {
  primary: palette.primary,
  success: palette.success,
  warning: palette.warning,
  danger: palette.danger,
  info: palette.info,
  neutral: palette.textMuted,
};

export const toneDot: Record<Tone, string> = {
  primary: "#4589ff",
  success: "#24a148",
  warning: "#f1c21b",
  danger: "#da1e28",
  info: "#4589ff",
  neutral: "#8d8d8d",
};
