import type { RoleKey } from "./api";

const MEMBER_LABELS: Record<string, string> = {
  owner: "所有者",
  admin: "管理员",
  member: "成员",
  viewer: "只读",
};

/** Compact role name used in the top bar / org switcher. */
export function memberLabel(role: string): string {
  return MEMBER_LABELS[role] ?? role;
}

export const ROLE_RANK: Record<string, number> = { viewer: 0, member: 1, admin: 2, owner: 3 };

export const ROLE_OPTIONS: { key: RoleKey; label: string }[] = [
  { key: "owner", label: "管理员（创建者）" },
  { key: "admin", label: "管理员" },
  { key: "member", label: "成员" },
  { key: "viewer", label: "只读" },
];

/** Friendly role name for the admin panel (owner = 管理员（创建者）). */
export function roleLabel(role: string): string {
  return ROLE_OPTIONS.find((r) => r.key === role)?.label ?? memberLabel(role);
}
