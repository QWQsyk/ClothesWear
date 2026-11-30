"use client";

import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import { LogOut, Loader2 } from "lucide-react";

export interface AuthUser {
  id: number;
  username: string;
  is_admin: boolean;
  must_change_password?: boolean;
}

export interface Quota {
  ai: { used: number; limit: number };
  tryon: { used: number; limit: number };
}

interface AuthCtx {
  user: AuthUser;
  quota: Quota | null;
  refresh: () => Promise<void>;
  logout: () => Promise<void>;
  /** CW_LOCAL_MODE: personal install, no login / accounts UI */
  localMode: boolean;
}

const Ctx = createContext<AuthCtx | null>(null);

export function useAuth(): AuthCtx | null {
  return useContext(Ctx);
}

const UNAUTHORIZED = "cw:unauthorized";

/** Any API call answered with 401 (session expired / logged out elsewhere) sends the user back to the login screen. */
function installFetchWatcher() {
  const w = window as any;
  if (w.__cwFetchPatched) return;
  w.__cwFetchPatched = true;
  const orig = window.fetch.bind(window);
  window.fetch = async (input: RequestInfo | URL, init?: RequestInit) => {
    const resp = await orig(input, init);
    const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
    if (resp.status === 401 && url.includes("/api/") && !url.includes("/api/auth/")) {
      window.dispatchEvent(new Event(UNAUTHORIZED));
    }
    return resp;
  };
}

export default function AuthGate({ children }: { children: React.ReactNode }) {
  const [state, setState] = useState<"loading" | "anon" | "in">("loading");
  const [user, setUser] = useState<AuthUser | null>(null);
  const [quota, setQuota] = useState<Quota | null>(null);
  const [localMode, setLocalMode] = useState(false);
  const [blocked, setBlocked] = useState("");

  const refresh = useCallback(async () => {
    try {
      const resp = await fetch("/api/auth/me");
      if (resp.status === 403) {
        const data = await resp.json().catch(() => ({}));
        setBlocked(data.detail || "无权访问");
      }
      if (!resp.ok) throw new Error();
      const data = await resp.json();
      setUser(data.user);
      setQuota(data.quota);
      setLocalMode(!!data.local_mode);
      setState("in");
    } catch {
      setUser(null);
      setState("anon");
    }
  }, []);

  const logout = useCallback(async () => {
    await fetch("/api/auth/logout", { method: "POST" });
    setUser(null);
    setState("anon");
  }, []);

  useEffect(() => {
    installFetchWatcher();
    refresh();
    const onUnauthorized = () => {
      setUser(null);
      setState("anon");
    };
    window.addEventListener(UNAUTHORIZED, onUnauthorized);
    return () => window.removeEventListener(UNAUTHORIZED, onUnauthorized);
  }, [refresh]);

  if (state === "loading") {
    return (
      <div className="min-h-screen flex items-center justify-center text-warmgray">
        <Loader2 className="w-5 h-5 animate-spin" />
      </div>
    );
  }
  if (blocked) {
    return <div className="min-h-screen flex items-center justify-center text-sm text-warmgray">{blocked}</div>;
  }
  if (state === "anon" || !user) return <AuthScreen onDone={refresh} />;
  if (user.must_change_password) return <ForcedPasswordChange user={user} onDone={refresh} onLogout={logout} />;
  // key: remount the app per account so no state leaks between users on the same browser
  return (
    <Ctx.Provider value={{ user, quota, refresh, logout, localMode }}>
      <React.Fragment key={user.id}>{children}</React.Fragment>
    </Ctx.Provider>
  );
}

function AuthScreen({ onDone }: { onDone: () => Promise<void> }) {
  const [status, setStatus] = useState<{ has_users: boolean; registration_open: boolean; invite_required: boolean } | null>(null);
  const [mode, setMode] = useState<"login" | "register">("login");
  const [form, setForm] = useState({ username: "", password: "", password2: "", invite_code: "" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    fetch("/api/auth/status")
      .then((r) => r.json())
      .then((s) => {
        setStatus(s);
        if (!s.has_users) setMode("register");
      })
      .catch(() => setError("连不上后端服务，请确认它已经启动"));
  }, []);

  const firstRun = status && !status.has_users;

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    if (mode === "register" && form.password !== form.password2) {
      setError("两次输入的密码不一致");
      return;
    }
    setBusy(true);
    try {
      const resp = await fetch(`/api/auth/${mode}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username: form.username, password: form.password, invite_code: form.invite_code }),
      });
      const data = await resp.json().catch(() => ({}));
      if (!resp.ok) throw new Error(data.detail || `请求失败（${resp.status}）`);
      await onDone();
    } catch (err: any) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const input = "w-full px-3.5 py-2.5 rounded-xl bg-linen border border-sand text-sm text-charcoal";

  return (
    <div className="min-h-screen flex items-center justify-center px-4">
      <div className="w-full max-w-sm">
        <p className="text-[10px] tracking-[0.35em] text-warmgray uppercase">Issue No. 01 · Atelier</p>
        <h1 className="font-serif text-3xl text-charcoal mt-1">ATELIER CLOTHESWEAR</h1>
        <p className="text-sm text-warmgray mt-1">私人数字衣橱与审美造型室</p>

        <form onSubmit={submit} className="mt-8 bg-white rounded-3xl border border-sand p-6 space-y-3.5 shadow-sm">
          {firstRun ? (
            <div>
              <h2 className="font-serif text-lg text-charcoal">创建主理人账号</h2>
              <p className="text-xs text-warmgray mt-1">
                第一个账号是管理员。现在衣橱里的衣服、搭配、日历和 AI 设置都会归到这个账号下。
              </p>
            </div>
          ) : (
            <div className="flex gap-1 p-1 rounded-full bg-stone border border-sand text-xs">
              {(["login", "register"] as const).map((m) => (
                <button
                  key={m}
                  type="button"
                  disabled={m === "register" && status?.registration_open === false}
                  onClick={() => {
                    setMode(m);
                    setError("");
                  }}
                  className={`flex-1 py-1.5 rounded-full ${
                    mode === m ? "bg-charcoal text-linen" : "text-warmgray disabled:opacity-40"
                  }`}
                >
                  {m === "login" ? "登录" : "注册"}
                </button>
              ))}
            </div>
          )}

          <div>
            <label className="block text-xs text-warmgray mb-1">用户名</label>
            <input
              className={input}
              autoComplete="username"
              value={form.username}
              onChange={(e) => setForm({ ...form, username: e.target.value })}
              required
            />
          </div>
          <div>
            <label className="block text-xs text-warmgray mb-1">密码{mode === "register" && "（至少 8 位）"}</label>
            <input
              type="password"
              className={input}
              autoComplete={mode === "login" ? "current-password" : "new-password"}
              value={form.password}
              onChange={(e) => setForm({ ...form, password: e.target.value })}
              required
            />
          </div>
          {mode === "register" && (
            <div>
              <label className="block text-xs text-warmgray mb-1">再输一次密码</label>
              <input
                type="password"
                className={input}
                autoComplete="new-password"
                value={form.password2}
                onChange={(e) => setForm({ ...form, password2: e.target.value })}
                required
              />
            </div>
          )}
          {mode === "register" && status?.invite_required && (
            <div>
              <label className="block text-xs text-warmgray mb-1">邀请码</label>
              <input
                className={input}
                value={form.invite_code}
                onChange={(e) => setForm({ ...form, invite_code: e.target.value })}
                required
              />
            </div>
          )}

          {error && <p className="text-xs text-terracotta">{error}</p>}
          <button
            type="submit"
            disabled={busy}
            className="w-full py-2.5 rounded-full bg-charcoal text-linen text-sm hover:bg-mocha disabled:opacity-60"
          >
            {busy ? "请稍候…" : mode === "login" ? "登录" : firstRun ? "创建并进入" : "注册"}
          </button>
        </form>
      </div>
    </div>
  );
}

/** After an admin reset: the temporary password has to be replaced before using the app. */
function ForcedPasswordChange({ user, onDone, onLogout }: { user: AuthUser; onDone: () => Promise<void>; onLogout: () => Promise<void> }) {
  const [form, setForm] = useState({ old: "", next: "", again: "" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    if (form.next.length < 8) return setError("新密码至少 8 位");
    if (form.next !== form.again) return setError("两次输入的新密码不一致");
    setBusy(true);
    try {
      const resp = await fetch("/api/auth/password", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ old_password: form.old, new_password: form.next }),
      });
      const data = await resp.json().catch(() => ({}));
      if (!resp.ok) throw new Error(data.detail || `修改失败（${resp.status}）`);
      await onDone();
    } catch (err: any) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const input = "w-full px-3.5 py-2.5 rounded-xl bg-linen border border-sand text-sm text-charcoal";
  return (
    <div className="min-h-screen flex items-center justify-center px-4">
      <form onSubmit={submit} className="w-full max-w-sm bg-white rounded-3xl border border-sand p-6 space-y-3.5 shadow-sm">
        <div>
          <h2 className="font-serif text-lg text-charcoal">设置新密码</h2>
          <p className="text-xs text-warmgray mt-1">
            {user.username}，管理员为你重置了密码。请输入收到的临时密码，再设一个只有你知道的新密码。
          </p>
        </div>
        <input type="text" autoComplete="username" value={user.username} readOnly hidden />
        <div>
          <label className="block text-xs text-warmgray mb-1">临时密码</label>
          <input type="password" autoComplete="current-password" className={input} value={form.old}
            onChange={(e) => setForm({ ...form, old: e.target.value })} required />
        </div>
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
        {error && <p className="text-xs text-terracotta">{error}</p>}
        <button type="submit" disabled={busy}
          className="w-full py-2.5 rounded-full bg-charcoal text-linen text-sm hover:bg-mocha disabled:opacity-60">
          {busy ? "请稍候…" : "保存并进入"}
        </button>
        <button type="button" onClick={onLogout} className="w-full text-xs text-warmgray hover:text-charcoal">
          退出登录
        </button>
      </form>
    </div>
  );
}

/** Small header chip: who is logged in, today's free quota, and logout. */
export function UserChip() {
  const auth = useAuth();
  if (!auth || auth.localMode) return null;
  const { user, quota, logout } = auth;
  const tip = quota
    ? `今日站点额度：AI 推荐/识别 ${quota.ai.used}/${quota.ai.limit}，AI 试穿 ${quota.tryon.used}/${quota.tryon.limit}（填自己的 Key 不限）`
    : "管理员";
  return (
    <div className="inline-flex items-center gap-1 shrink-0 rounded-full border border-sand bg-stone pl-3 pr-1 py-1 text-xs text-charcoal" title={tip}>
      <span className="max-w-[8rem] truncate">{user.username}</span>
      {user.is_admin && <span className="text-[10px] text-terracotta">管理员</span>}
      <button
        onClick={logout}
        title="退出登录"
        className="ml-1 p-1.5 rounded-full hover:bg-sand/60 text-warmgray hover:text-charcoal"
      >
        <LogOut className="w-3.5 h-3.5" />
      </button>
    </div>
  );
}
