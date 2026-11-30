"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Users, Copy, Check } from "lucide-react";
import { useAuth } from "@/components/AuthGate";

interface AdminUser {
  id: number;
  username: string;
  is_admin: boolean;
  is_active: boolean;
  must_change_password: boolean;
  created_at: string | null;
  garments: number;
  own_key: boolean;
  usage_today: { ai: number; tryon: number };
}

/** Admin only: everyone with an account, today's usage, password reset and disabling. */
export default function UserManagementCard() {
  const auth = useAuth();
  const [users, setUsers] = useState<AdminUser[]>([]);
  const [limits, setLimits] = useState({ ai: 0, tryon: 0 });
  const [error, setError] = useState("");
  const [busyId, setBusyId] = useState<number | null>(null);
  const [temp, setTemp] = useState<{ username: string; password: string } | null>(null);
  const [copied, setCopied] = useState(false);

  const load = useCallback(async () => {
    try {
      const resp = await fetch("/api/admin/users");
      const data = await resp.json();
      if (!resp.ok) throw new Error(data.detail || `加载失败（${resp.status}）`);
      setUsers(data.users);
      setLimits(data.limits);
    } catch (err: any) {
      setError(err.message);
    }
  }, []);

  useEffect(() => {
    if (auth?.user.is_admin) load();
  }, [auth?.user.is_admin, load]);

  if (!auth?.user.is_admin) return null;

  const act = async (u: AdminUser, kind: "reset" | "toggle") => {
    const question =
      kind === "reset"
        ? `重置 ${u.username} 的密码？TA 当前的登录会退出，需要用临时密码重新登录并设新密码。`
        : u.is_active
          ? `停用 ${u.username}？TA 会立即被退出，数据保留，之后可以重新启用。`
          : `重新启用 ${u.username}？`;
    if (!window.confirm(question)) return;
    setBusyId(u.id);
    setError("");
    try {
      const resp = await fetch(
        kind === "reset" ? `/api/admin/users/${u.id}/reset-password` : `/api/admin/users/${u.id}/active`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: kind === "reset" ? undefined : JSON.stringify({ active: !u.is_active }),
        },
      );
      const data = await resp.json().catch(() => ({}));
      if (!resp.ok) throw new Error(data.detail || `操作失败（${resp.status}）`);
      if (kind === "reset") {
        setTemp({ username: data.username, password: data.temporary_password });
        setCopied(false);
      }
      await load();
    } catch (err: any) {
      setError(err.message);
    } finally {
      setBusyId(null);
    }
  };

  const copy = async () => {
    if (!temp) return;
    await navigator.clipboard.writeText(temp.password).catch(() => {});
    setCopied(true);
  };

  return (
    <div className="bg-white border border-sand rounded-3xl p-7 shadow-sm">
      <div className="flex items-center gap-3 border-b border-sand pb-4 mb-5">
        <div className="w-10 h-10 rounded-full bg-stone border border-sand flex items-center justify-center">
          <Users className="w-5 h-5 text-terracotta" />
        </div>
        <div>
          <p className="text-[10px] tracking-[0.22em] uppercase text-warmgray">MEMBERS</p>
          <h3 className="font-serif text-xl text-charcoal">用户管理</h3>
        </div>
        <span className="ml-auto text-xs text-warmgray">{users.length} 个账号</span>
      </div>

      {temp && (
        <div className="mb-4 rounded-2xl border border-terracotta/40 bg-terracotta/5 p-4 text-xs text-charcoal">
          <p>
            {temp.username} 的临时密码（只显示这一次，请私下发给 TA）：
          </p>
          <div className="mt-2 flex items-center gap-2">
            <code className="px-3 py-1.5 rounded-lg bg-white border border-sand text-sm tracking-wider">{temp.password}</code>
            <button onClick={copy} className="inline-flex items-center gap-1 px-3 py-1.5 rounded-full border border-sand hover:bg-stone">
              {copied ? <Check className="w-3.5 h-3.5" /> : <Copy className="w-3.5 h-3.5" />}
              {copied ? "已复制" : "复制"}
            </button>
            <button onClick={() => setTemp(null)} className="ml-auto text-warmgray hover:text-charcoal">
              我已记下
            </button>
          </div>
        </div>
      )}

      {error && <p className="mb-3 text-xs text-terracotta">{error}</p>}

      <div className="overflow-x-auto">
        <table className="w-full text-xs">
          <thead>
            <tr className="text-left text-warmgray border-b border-sand">
              <th className="py-2 pr-3 font-normal">用户</th>
              <th className="py-2 pr-3 font-normal">单品</th>
              <th className="py-2 pr-3 font-normal" title="借用站点 Key 的次数（滚动 24 小时）">今日 AI / 试穿</th>
              <th className="py-2 pr-3 font-normal">注册时间</th>
              <th className="py-2 font-normal text-right">操作</th>
            </tr>
          </thead>
          <tbody>
            {users.map((u) => (
              <tr key={u.id} className={`border-b border-sand/60 ${u.is_active ? "" : "opacity-50"}`}>
                <td className="py-2.5 pr-3 text-charcoal">
                  {u.username}
                  {u.is_admin && <span className="ml-1.5 text-terracotta">管理员</span>}
                  {!u.is_active && <span className="ml-1.5 text-warmgray">已停用</span>}
                  {u.must_change_password && <span className="ml-1.5 text-warmgray">待改密码</span>}
                </td>
                <td className="py-2.5 pr-3">{u.garments}</td>
                <td className="py-2.5 pr-3">
                  {u.is_admin || u.own_key ? (
                    <span className="text-warmgray">{u.is_admin ? "不限" : "自己的 Key"}</span>
                  ) : (
                    `${u.usage_today.ai}/${limits.ai} · ${u.usage_today.tryon}/${limits.tryon}`
                  )}
                </td>
                <td className="py-2.5 pr-3 text-warmgray">{u.created_at ? u.created_at.slice(0, 10) : ""}</td>
                <td className="py-2.5 text-right whitespace-nowrap">
                  {u.id !== auth.user.id && (
                    <>
                      <button
                        disabled={busyId === u.id}
                        onClick={() => act(u, "reset")}
                        className="px-2.5 py-1 rounded-full border border-sand hover:bg-stone disabled:opacity-50"
                      >
                        重置密码
                      </button>
                      {!u.is_admin && (
                        <button
                          disabled={busyId === u.id}
                          onClick={() => act(u, "toggle")}
                          className="ml-1.5 px-2.5 py-1 rounded-full border border-sand hover:bg-stone disabled:opacity-50"
                        >
                          {u.is_active ? "停用" : "启用"}
                        </button>
                      )}
                    </>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="mt-3 text-[11px] text-warmgray">
        管理员自己忘了密码：在服务器上运行 <code>python -m backend.reset_password 用户名</code>
      </p>
    </div>
  );
}
