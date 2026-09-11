import { Tag } from "antd";
import { toneDot } from "../theme";
import { useI18n } from "../i18n";

export type StatusKind = "status" | "priority" | "criticality" | "generic";

/** Map a raw backend value to a human label + tone. */
function classify(value: string, kind: StatusKind): { label: string; tone: string; color: string } {
  const v = (value ?? "").toLowerCase();
  if (kind === "priority") {
    if (v === "high" || v === "紧急" || v === "高") return { label: "高", tone: "danger", color: "red" };
    if (v === "medium" || v === "中") return { label: "中", tone: "warning", color: "orange" };
    if (v === "low" || v === "低") return { label: "低", tone: "neutral", color: "default" };
    return { label: value || "—", tone: "neutral", color: "default" };
  }
  if (kind === "criticality") {
    if (v === "a") return { label: "A", tone: "danger", color: "red" };
    if (v === "b") return { label: "B", tone: "warning", color: "orange" };
    if (v === "c") return { label: "C", tone: "neutral", color: "default" };
    return { label: value || "—", tone: "neutral", color: "default" };
  }
  // status / generic
  switch (v) {
    case "open":
    case "running":
    case "in_progress":
    case "assigned":
    case "enabled":
      return { label: v === "running" ? "运行" : v === "enabled" ? "已启用" : v === "in_progress" ? "进行中" : v === "assigned" ? "待处理" : "未关闭", tone: "success", color: "success" };
    case "closed":
    case "completed":
    case "stopped":
    case "disabled":
    case "cancelled":
      return { label: v === "stopped" ? "停机" : v === "disabled" ? "已停用" : v === "completed" ? "已完成" : v === "cancelled" ? "已取消" : "已关闭", tone: "neutral", color: "default" };
    case "high":
    case "critical":
    case "created":
      return { label: v === "critical" ? "高危" : v === "created" ? "待处理" : "高", tone: "danger", color: "red" };
    case "medium":
    case "warning":
    case "pending":
      return { label: v === "warning" ? "注意" : v === "pending" ? "待处理" : "中", tone: "warning", color: "orange" };
    case "low":
      return { label: "低", tone: "neutral", color: "default" };
    default:
      return { label: value || "—", tone: "neutral", color: "default" };
  }
}

/** Industrial status pill: colour dot + label, uses antd Tag semantics. */
export default function StatusTag({
  value,
  kind = "generic",
  labels,
}: {
  value: string;
  kind?: StatusKind;
  /** optional explicit zh→en label dictionary handled by i18n through `t` */
  labels?: Record<string, string>;
}) {
  const { t } = useI18n();
  const c = classify(value, kind);
  const label = labels?.[c.label] ?? t(c.label);
  return (
    <Tag
      color={c.color}
      style={{ marginInlineEnd: 0, display: "inline-flex", alignItems: "center", gap: 6 }}
    >
      <span className="sa-dot" style={{ background: toneDot[c.tone as keyof typeof toneDot] }} />
      {label}
    </Tag>
  );
}
