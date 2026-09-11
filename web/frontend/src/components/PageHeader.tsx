import type { ReactNode } from "react";

/** Standard page header: title + subtitle on the left, actions on the right. */
export default function PageHeader({
  title,
  subtitle,
  extra,
}: {
  title: ReactNode;
  subtitle?: ReactNode;
  extra?: ReactNode;
}) {
  return (
    <div
      style={{
        display: "flex",
        alignItems: "flex-end",
        justifyContent: "space-between",
        gap: 16,
        flexWrap: "wrap",
        marginBottom: 16,
      }}
    >
      <div>
        <div className="sa-page-title">{title}</div>
        {subtitle && <div className="sa-page-subtitle">{subtitle}</div>}
      </div>
      {extra && <div style={{ display: "flex", gap: 8, alignItems: "center" }}>{extra}</div>}
    </div>
  );
}
