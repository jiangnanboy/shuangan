import type { CSSProperties, ReactNode } from "react";
import { Card, Statistic } from "antd";
import { toneColor, type Tone } from "../theme";

/** KPI tile used on the dashboard: label, big value, optional accent dot + delta. */
export default function KpiCard({
  title,
  value,
  suffix,
  tone = "primary",
  extra,
  style,
}: {
  title: string;
  value: number | string;
  suffix?: string;
  tone?: Tone;
  extra?: ReactNode;
  style?: CSSProperties;
}) {
  return (
    <Card
      size="small"
      style={{ borderRadius: 4, height: "100%", ...style }}
      styles={{ body: { padding: "16px 18px", position: "relative" } }}
    >
      <div
        style={{
          position: "absolute",
          left: 0,
          top: 14,
          bottom: 14,
          width: 3,
          background: toneColor[tone],
          borderRadius: 2,
        }}
      />
      <Statistic
        title={<span style={{ fontSize: 12, color: "#525252" }}>{title}</span>}
        value={value}
        suffix={suffix ? <span style={{ fontSize: 13, color: "#8d8d8d" }}>{suffix}</span> : undefined}
        valueStyle={{ fontSize: 26, fontWeight: 700, color: "#161616" }}
      />
      {extra && <div style={{ marginTop: 8 }}>{extra}</div>}
    </Card>
  );
}
