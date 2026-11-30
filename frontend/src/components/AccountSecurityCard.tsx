"use client";

import React, { useState } from "react";
import { KeyRound } from "lucide-react";
import { useAuth } from "@/components/AuthGate";

/** Account card in settings: who is logged in, change password. */
export default function AccountSecurityCard() {
  const auth = useAuth();
  const [form, setForm] = useState({ old: "", next: "", again: "" });
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  if (!auth) return null;

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setMsg(null);
    if (form.next.length < 8) return setMsg({ ok: false, text: "新密码至少 8 位" });
    if (form.next !== form.again) return setMsg({ ok: false, text: "两次输入的新密码不一致" });
    if (form.next === form.old) return setMsg({ ok: false, text: "新密码和原密码一样" });
    setBusy(true);
    try {
      const resp = await fetch("/api/auth/password", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ old_password: form.old, new_password: form.next }),
      });
      const data = await resp.json().catch(() => ({}));
      if (!resp.ok) throw new Error(data.detail || `修改失败（${resp.status}）`);
      setForm({ old: "", next: "", again: "" });
      setMsg({ ok: true, text: "密码已修改，其他设备上的登录已退出" });
    } catch (err: any) {
      setMsg({ ok: false, text: err.message });
    } finally {
      setBusy(false);
    }
  };

  const input = "w-full px-3.5 py-2.5 rounded-xl bg-linen border border-sand text-sm text-charcoal";

  return (
    <div className="bg-white border border-sand rounded-3xl p-7 shadow-sm">
      <div className="flex items-center gap-3 border-b border-sand pb-4 mb-5">
        <div className="w-10 h-10 rounded-full bg-stone border border-sand flex items-center justify-center">
          <KeyRound className="w-5 h-5 text-terracotta" />
        </div>
        <div>
          <p className="text-[10px] tracking-[0.22em] uppercase text-warmgray">ACCOUNT</p>
          <h3 className="font-serif text-xl text-charcoal">账号与安全</h3>
        </div>
        <span className="ml-auto text-xs text-warmgray">
          {auth.user.username}
          {auth.user.is_admin && <span className="ml-1.5 text-terracotta">管理员</span>}
        </span>
      </div>

      <form onSubmit={submit} className="space-y-3">
        {/* hidden username helps password managers update the right entry */}
        <input type="text" autoComplete="username" value={auth.user.username} readOnly hidden />
        <div>
          <label className="block text-xs text-warmgray mb-1">原密码</label>
          <input type="password" autoComplete="current-password" className={input} value={form.old}
            onChange={(e) => setForm({ ...form, old: e.target.value })} required />
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div>
            <label className="block text-xs text-warmgray mb-1">新密码（至少 8 位）</label>
            <input type="password" autoComplete="new-password" className={input} value={form.next}
              onChange={(e) => setForm({ ...form, next: e.target.value })} required />
          </div>
          <div>
            <label className="block text-xs text-warmgray mb-1">再输一次新密码</label>
            <input type="password" autoComplete="new-password" className={input} value={form.again}
              onChange={(e) => setForm({ ...form, again: e.target.value })} required />
          </div>
        </div>
        {msg && <p className={`text-xs ${msg.ok ? "text-charcoal" : "text-terracotta"}`}>{msg.text}</p>}
        <button type="submit" disabled={busy}
          className="px-5 py-2.5 rounded-full bg-charcoal text-linen text-xs font-medium hover:bg-mocha disabled:opacity-60">
          {busy ? "请稍候…" : "修改密码"}
        </button>
      </form>
    </div>
  );
}
