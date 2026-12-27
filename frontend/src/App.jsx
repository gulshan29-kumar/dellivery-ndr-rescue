import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Activity, AlertCircle, ArrowLeft, ArrowUpRight, Bell, Bot, Check,
  CheckCheck, ChevronRight, CloudDownload, Code2, Copy, Eye, EyeOff,
  Headphones, Info, LayoutDashboard, LoaderCircle, LogOut, MapPin,
  MessageCircle, Mic, PackageCheck, PanelRight, PhoneCall, Plus, RefreshCw,
  RotateCcw, Search, Send, Settings2, ShieldCheck, SlidersHorizontal,
  Sparkles, SquarePen, Tag, UserRound, UserRoundCheck, X, Zap,
} from "lucide-react";
import {
  ACTIONS, ACTIVE_SET, LANG_LABEL, LANG_SHORT, LANGUAGES, OPS_SET,
  QUICK_SCENARIOS, REASON_LABEL, REASONS, RESCUED_SET, SAMPLE_REPLIES,
  STATUS_LABEL, STATUS_TONE, cx, initials, nextValidIstDate, safeError,
  shortTime,
} from "./constants";

async function api(path, options = {}) {
  const response = await fetch(path, {
    credentials: "same-origin",
    ...options,
    headers: {
      ...(options.body ? { "Content-Type": "application/json" } : {}),
      ...options.headers,
    },
  });
  const data = response.status === 204 ? null : await response.json().catch(() => ({}));
  if (!response.ok) {
    if (response.status === 401) window.dispatchEvent(new Event("ops:unauthorized"));
    throw new Error(data?.detail || `Request failed (${response.status})`);
  }
  return data;
}

function Button({ children, variant = "secondary", size = "md", className, icon: Icon, ...props }) {
  const variants = {
    primary: "bg-ink text-paper hover:bg-[#2A2824] shadow-lift active:scale-[.985]",
    signal: "bg-signal text-white hover:bg-signal-dark shadow-lift active:scale-[.985]",
    pine: "bg-pine text-white hover:bg-pine-dark shadow-lift active:scale-[.985]",
    secondary: "border border-rule bg-ivory text-ink hover:border-ink/30 hover:bg-white shadow-[0_1px_0_rgba(23,22,20,.03)]",
    quiet: "text-ink-muted hover:bg-linen hover:text-ink",
    danger: "border border-[#E7C2B6] bg-signal-soft text-[#9A2F14] hover:bg-[#F7DDD4]",
  };
  const sizes = {
    xs: "h-7 px-2.5 text-[11px] rounded-full gap-1.5",
    sm: "h-9 px-3.5 text-xs rounded-full gap-1.5",
    md: "h-10 px-4 text-sm rounded-full gap-2",
    lg: "h-12 px-5 text-sm rounded-full gap-2",
  };
  return (
    <button
      className={cx(
        "inline-flex shrink-0 items-center justify-center font-medium tracking-[-0.01em] transition focus:outline-none focus-visible:ring-2 focus-visible:ring-signal/40 focus-visible:ring-offset-2 focus-visible:ring-offset-paper disabled:cursor-not-allowed disabled:opacity-45",
        variants[variant],
        sizes[size],
        className,
      )}
      {...props}
    >
      {Icon && <Icon size={size === "xs" ? 12 : size === "sm" ? 14 : 15} strokeWidth={2} />}
      {children}
    </button>
  );
}

function Field({ label, className, rightSlot, ...props }) {
  return (
    <label className={cx("block space-y-1.5", className)}>
      <span className="font-mono text-[10px] font-medium uppercase tracking-[.14em] text-ink-muted">{label}</span>
      <div className="relative">
        <input
          className={cx(
            "w-full rounded-xl border border-rule bg-ivory px-3.5 py-2.5 text-sm text-ink outline-none transition placeholder:text-ink-faint focus:border-ink focus:bg-white focus:ring-4 focus:ring-ink/5",
            rightSlot && "pr-10",
          )}
          {...props}
        />
        {rightSlot}
      </div>
    </label>
  );
}

function SelectField({ label, children, className, ...props }) {
  return (
    <label className={cx("block space-y-1.5", className)}>
      <span className="font-mono text-[10px] font-medium uppercase tracking-[.14em] text-ink-muted">{label}</span>
      <select
        className="w-full rounded-xl border border-rule bg-ivory px-3.5 py-2.5 text-sm text-ink outline-none transition focus:border-ink focus:bg-white focus:ring-4 focus:ring-ink/5"
        {...props}
      >
        {children}
      </select>
    </label>
  );
}

function StatusStamp({ status, size = "sm" }) {
  const tone = STATUS_TONE[status] || {
    pill: "bg-[#EAEFF8] text-[#24325B] border-[#C6D2EA]",
    dot: "bg-[#2B3A67]",
  };
  return (
    <span
      className={cx(
        "inline-flex max-w-full items-center gap-1.5 rounded-full border font-mono uppercase tracking-[.08em]",
        size === "xs" ? "px-2 py-0.5 text-[9.5px]" : "px-2.5 py-1 text-[10px]",
        tone.pill,
      )}
    >
      <span className={cx("h-1.5 w-1.5 shrink-0 rounded-full", tone.dot)} />
      <span className="truncate font-medium">{STATUS_LABEL[status] || status || "New"}</span>
    </span>
  );
}

function Monogram({ name, tone = "ink", size = "md" }) {
  const tones = {
    ink: "bg-[#E9E4DA] text-ink border-[#D7D0C3]",
    pine: "bg-pine-soft text-pine-dark border-[#C2DBCE]",
    signal: "bg-signal-soft text-[#9A2F14] border-[#ECC1B4]",
    ochre: "bg-ochre-soft text-[#835408] border-[#E7CFA2]",
    cobalt: "bg-cobalt-soft text-cobalt border-[#C6D2EA]",
  };
  const sizes = {
    sm: "h-8 w-8 rounded-lg text-[10px]",
    md: "h-10 w-10 rounded-xl text-[11px]",
    lg: "h-12 w-12 rounded-2xl text-xs",
  };
  return (
    <div
      className={cx(
        "grid shrink-0 place-items-center border font-mono font-semibold tracking-wide",
        tones[tone] || tones.ink,
        sizes[size],
      )}
    >
      {initials(name)}
    </div>
  );
}

function BrandSeal({ light = false }) {
  return (
    <div className="flex items-center gap-3">
      <div
        className={cx(
          "relative grid h-9 w-9 place-items-center rounded-xl border font-serif text-[21px] leading-none",
          light
            ? "border-white/20 bg-white/10 text-paper"
            : "border-ink bg-ink text-paper",
        )}
      >
        <span className="-mt-0.5 italic">d</span>
        <span className="absolute -right-0.5 -top-0.5 h-2.5 w-2.5 rounded-full border-2 border-paper bg-signal" style={light ? { borderColor: "#141311" } : undefined} />
      </div>
      <div className="leading-none">
        <div className={cx("font-serif text-[22px] tracking-[-0.02em]", light ? "text-paper" : "text-ink")}>
          dellivery
        </div>
        <div className={cx("mt-0.5 font-mono text-[9px] uppercase tracking-[.22em]", light ? "text-paper/50" : "text-ink-faint")}>
          Dispatch Studio
        </div>
      </div>
    </div>
  );
}

function RouteArtwork() {
  return (
    <svg
      viewBox="0 0 460 220"
      className="h-auto w-full max-w-[440px] opacity-90"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      aria-hidden="true"
    >
      {/* Registration ticks */}
      <path d="M12 24V12H24M436 12H448V24M448 196V208H436M24 208H12V196" stroke="#F6F4EF" strokeOpacity="0.18" strokeWidth="1.2" />
      {/* Subtle coordinate lines */}
      <line x1="28" y1="158" x2="432" y2="158" stroke="#F6F4EF" strokeOpacity="0.08" strokeDasharray="3 5" />
      <line x1="28" y1="74" x2="432" y2="74" stroke="#F6F4EF" strokeOpacity="0.06" strokeDasharray="3 5" />
      {/* Failed attempt arc */}
      <path
        d="M54 158 C 110 158, 128 74, 198 74"
        stroke="#D94E28"
        strokeOpacity="0.7"
        strokeWidth="2"
        strokeDasharray="5 5"
      />
      {/* Rescued return-to-door trajectory */}
      <path
        d="M198 74 C 258 74, 272 152, 336 116 C 362 101, 382 88, 404 74"
        stroke="#7EC4A5"
        strokeWidth="2.4"
        className="route-dash"
      />
      {/* Origin pin */}
      <circle cx="54" cy="158" r="10" fill="#141311" stroke="#F6F4EF" strokeOpacity="0.45" strokeWidth="1.5" />
      <circle cx="54" cy="158" r="3" fill="#F6F4EF" />
      <text x="54" y="185" textAnchor="middle" fill="#F6F4EF" fillOpacity="0.55" fontSize="9" fontFamily="JetBrains Mono, monospace" letterSpacing="1.4">HUB</text>
      {/* NDR miss node */}
      <circle cx="198" cy="74" r="15" fill="#D94E28" fillOpacity="0.16" />
      <circle cx="198" cy="74" r="9" fill="#D94E28" />
      <path d="M194.5 70.5L201.5 77.5M201.5 70.5L194.5 77.5" stroke="#FCFBF8" strokeWidth="1.8" strokeLinecap="round" />
      <text x="198" y="49" textAnchor="middle" fill="#F29E87" fontSize="9" fontFamily="JetBrains Mono, monospace" letterSpacing="1.4">NDR · 14:22</text>
      {/* AI conversation waypoint */}
      <rect x="275" y="116" width="84" height="28" rx="14" fill="#1E5C45" fillOpacity="0.28" stroke="#7EC4A5" strokeOpacity="0.6" strokeWidth="1.2" />
      <text x="317" y="133" textAnchor="middle" fill="#CBE7DA" fontSize="8.5" fontFamily="JetBrains Mono, monospace" letterSpacing="1">AI · RESCUED</text>
      {/* Delivered destination node */}
      <circle cx="404" cy="74" r="18" fill="#1E5C45" fillOpacity="0.28" />
      <circle cx="404" cy="74" r="10.5" fill="#2A7A5B" />
      <path d="M399.5 74L402.7 77.2L409 70.8" stroke="#FCFBF8" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
      <text x="404" y="48" textAnchor="middle" fill="#A9DCC5" fontSize="9" fontFamily="JetBrains Mono, monospace" letterSpacing="1.4">DELIVERED</text>
      {/* Corner datum label */}
      <text x="28" y="34" fill="#F6F4EF" fillOpacity="0.32" fontSize="8" fontFamily="JetBrains Mono, monospace" letterSpacing="1.6">ROUTE RECOVERY / IST · 28.61°N 77.20°E</text>
    </svg>
  );
}

function CopyButton({ value, onCopy, label = "Copy", className }) {
  const [copied, setCopied] = useState(false);
  async function handleCopy(event) {
    event.stopPropagation();
    if (!value) return;
    try {
      await navigator.clipboard.writeText(value);
      setCopied(true);
      onCopy?.();
      window.setTimeout(() => setCopied(false), 1600);
    } catch {
      // clipboard blocked
    }
  }
  return (
    <button
      type="button"
      onClick={handleCopy}
      title={copied ? "Copied" : label}
      className={cx(
        "inline-flex items-center gap-1 rounded-md px-1 py-0.5 text-[10px] font-medium text-ink-faint transition hover:bg-linen hover:text-ink",
        className,
      )}
    >
      {copied ? <Check size={11} className="text-pine" /> : <Copy size={11} />}
    </button>
  );
}

function LoginScreen({ onLogin }) {
  const [email, setEmail] = useState("ops@dellivery.in");
  const [password, setPassword] = useState("dellivery123");
  const [showPassword, setShowPassword] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function submit(values, isDemo = false) {
    setBusy(true);
    setError("");
    try {
      await api(isDemo ? "/api/ops/auth/demo" : "/api/ops/auth/login", {
        method: "POST",
        ...(isDemo ? {} : { body: JSON.stringify(values) }),
      });
      onLogin();
    } catch (err) {
      setError(safeError(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="grid min-h-screen bg-paper lg:grid-cols-[1.12fr_.88fr]">
      <section className="poster-grid relative hidden overflow-hidden bg-[#141311] p-12 text-paper lg:flex lg:flex-col lg:justify-between xl:p-14">
        <div className="pointer-events-none absolute -right-32 -top-32 h-[420px] w-[420px] rounded-full bg-signal/20 blur-[110px]" />
        <div className="pointer-events-none absolute -bottom-24 left-12 h-[340px] w-[340px] rounded-full bg-pine/25 blur-[100px]" />

        <div className="relative flex items-center justify-between">
          <BrandSeal light />
          <span className="rounded-full border border-white/15 px-3 py-1 font-mono text-[10px] uppercase tracking-[.16em] text-paper/65">
            Pilot v1.1 · India
          </span>
        </div>

        <div className="relative my-auto space-y-8 py-8">
          <div className="max-w-xl animate-in-slow">
            <p className="mb-4 font-mono text-[11px] uppercase tracking-[.22em] text-[#E8A08C]">
              Last-Mile Recovery Console
            </p>
            <h1 className="font-serif text-[clamp(3.2rem,5vw,4.6rem)] leading-[0.98] tracking-[-0.02em] text-paper">
              Every missed drop<br />
              deserves a <em className="text-[#8CD0B1]">second chance.</em>
            </h1>
            <p className="mt-5 max-w-md text-[15px] leading-7 text-paper/65">
              A calm, multilingual dispatch studio connecting WhatsApp customers, AI reasoning, and human operators on one auditable ledger.
            </p>
          </div>
          <RouteArtwork />
        </div>

        <div className="relative grid grid-cols-3 border-t border-white/12 pt-6">
          {[
            ["01", "4 Languages", "EN · Hinglish · Hindi · Tamil"],
            ["02", "< 24% RTO", "Deterministic safety gates"],
            ["03", "₹175 Saved", "Per rescued D2C shipment"],
          ].map(([num, title, sub]) => (
            <div key={num} className="pr-4">
              <div className="font-mono text-[10px] text-paper/35">{num}</div>
              <div className="mt-1 font-serif text-2xl leading-none text-paper">{title}</div>
              <div className="mt-1.5 text-xs text-paper/50">{sub}</div>
            </div>
          ))}
        </div>
      </section>

      <main className="flex flex-col justify-between px-6 py-10 sm:px-12 lg:px-16">
        <div className="flex items-center justify-between lg:justify-end">
          <div className="lg:hidden"><BrandSeal /></div>
          <span className="inline-flex items-center gap-2 font-mono text-[10px] uppercase tracking-[.16em] text-ink-muted">
            <span className="h-1.5 w-1.5 rounded-full bg-pine" />
            Sandbox Ready
          </span>
        </div>

        <div className="mx-auto my-auto w-full max-w-[400px] py-10 animate-in">
          <p className="font-mono text-[10px] uppercase tracking-[.2em] text-signal">Operator Access</p>
          <h2 className="mt-2 font-serif text-[44px] leading-[1.02] tracking-[-0.02em] text-ink">
            Step into the <em>studio</em>
          </h2>
          <p className="mt-3 text-sm leading-6 text-ink-muted">
            Enter immediately with the configured demo workspace, or sign in with your operator credentials.
          </p>

          <div className="mt-7">
            <Button
              variant="signal"
              size="lg"
              className="w-full"
              icon={Zap}
              disabled={busy}
              onClick={() => submit({}, true)}
            >
              {busy ? "Opening Dispatch Studio…" : "Enter Demo Workspace"}
            </Button>
          </div>

          <div className="my-7 flex items-center gap-3">
            <div className="h-px flex-1 bg-rule" />
            <span className="font-mono text-[10px] uppercase tracking-[.16em] text-ink-faint">or credentials</span>
            <div className="h-px flex-1 bg-rule" />
          </div>

          {error && (
            <div className="mb-4 flex items-start gap-2 rounded-xl border border-[#ECC1B4] bg-signal-soft p-3 text-xs font-medium text-[#9A2F14]">
              <AlertCircle size={15} className="mt-0.5 shrink-0" />
              <span>{error}</span>
            </div>
          )}

          <form
            className="space-y-4"
            onSubmit={(event) => {
              event.preventDefault();
              submit({ email, password });
            }}
          >
            <Field
              label="Work Email"
              type="email"
              autoComplete="username"
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              required
            />
            <Field
              label="Password"
              type={showPassword ? "text" : "password"}
              autoComplete="current-password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              required
              rightSlot={
                <button
                  type="button"
                  onClick={() => setShowPassword((prev) => !prev)}
                  className="absolute right-2.5 top-1/2 -translate-y-1/2 rounded-lg p-1 text-ink-faint hover:bg-linen hover:text-ink"
                  aria-label={showPassword ? "Hide password" : "Show password"}
                >
                  {showPassword ? <EyeOff size={15} /> : <Eye size={15} />}
                </button>
              }
            />
            <div className="flex items-center justify-between rounded-xl border border-dashed border-rule bg-ivory/70 px-3.5 py-2.5 font-mono text-[11px] text-ink-muted">
              <span>ops@dellivery.in</span>
              <span className="text-ink-faint">dellivery123</span>
            </div>
            <Button variant="primary" size="lg" className="w-full" disabled={busy}>
              {busy ? <LoaderCircle className="animate-spin" size={16} /> : <ArrowUpRight size={16} />}
              Sign In
            </Button>
          </form>
        </div>

        <div className="flex items-center gap-2 border-t border-rule pt-5 text-[11px] text-ink-muted">
          <ShieldCheck size={14} className="shrink-0 text-pine" />
          PII redaction and idempotent TMS writes active. No real customer calls or messages leave this sandbox.
        </div>
      </main>
    </div>
  );
}

function ToastStack({ toasts, onDismiss }) {
  if (!toasts.length) return null;
  return (
    <div className="pointer-events-none fixed bottom-5 right-5 z-[80] flex max-w-sm flex-col gap-2">
      {toasts.map((toast) => (
        <div
          key={toast.id}
          className={cx(
            "pointer-events-auto flex items-start gap-2.5 rounded-2xl border px-4 py-3 text-xs font-medium shadow-modal animate-in",
            toast.tone === "error"
              ? "border-[#D94E28] bg-[#2D140E] text-[#FCE6DF]"
              : "border-white/10 bg-ink text-paper",
          )}
        >
          {toast.tone === "error" ? (
            <AlertCircle size={15} className="mt-0.5 shrink-0 text-[#F29E87]" />
          ) : toast.tone === "info" ? (
            <Info size={15} className="mt-0.5 shrink-0 text-[#A7BBE0]" />
          ) : (
            <Check size={15} className="mt-0.5 shrink-0 text-[#7EC4A5]" />
          )}
          <span className="flex-1 leading-5">{toast.message}</span>
          <button
            onClick={() => onDismiss(toast.id)}
            className="rounded-md p-0.5 text-paper/50 hover:bg-white/10 hover:text-paper"
            aria-label="Dismiss"
          >
            <X size={13} />
          </button>
        </div>
      ))}
    </div>
  );
}

function App() {
  const [authenticated, setAuthenticated] = useState(null);
  const [tab, setTab] = useState("console");
  const [consolePanelTab, setConsolePanelTab] = useState("chat");
  const [conversations, setConversations] = useState([]);
  const [selectedId, setSelectedId] = useState(null);
  const selectedIdRef = useRef(null);
  const [detail, setDetail] = useState(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [metrics, setMetrics] = useState(null);
  const [brands, setBrands] = useState([]);
  const [filters, setFilters] = useState({ status: "", reason_code: "", language: "", brand: "", awb: "" });
  const [quickFilter, setQuickFilter] = useState("all");
  const [loading, setLoading] = useState(false);
  const [syncing, setSyncing] = useState(false);
  const [autoRefresh, setAutoRefresh] = useState(false);
  const [error, setError] = useState("");
  const [toasts, setToasts] = useState([]);
  const [brandModal, setBrandModal] = useState(false);
  const [actionModal, setActionModal] = useState(false);
  const [voiceModal, setVoiceModal] = useState(false);
  const [newNdrModal, setNewNdrModal] = useState(false);
  const [lastVoiceId, setLastVoiceId] = useState(null);
  const [mobileDetailOpen, setMobileDetailOpen] = useState(false);

  useEffect(() => {
    selectedIdRef.current = selectedId;
  }, [selectedId]);

  const notify = useCallback((message, tone = "success") => {
    const id = `${Date.now()}-${Math.random()}`;
    setToasts((prev) => [...prev.slice(-3), { id, message, tone }]);
    window.setTimeout(() => {
      setToasts((prev) => prev.filter((item) => item.id !== id));
    }, tone === "error" ? 5000 : 3200);
  }, []);

  const dismissToast = useCallback((id) => {
    setToasts((prev) => prev.filter((item) => item.id !== id));
  }, []);

  useEffect(() => {
    const unauthorized = () => setAuthenticated(false);
    window.addEventListener("ops:unauthorized", unauthorized);
    api("/api/ops/auth/me")
      .then((user) => setAuthenticated(Boolean(user.authenticated)))
      .catch(() => setAuthenticated(false));
    return () => window.removeEventListener("ops:unauthorized", unauthorized);
  }, []);

  const loadData = useCallback(async ({ selectFirst = false, silent = false } = {}) => {
    if (!silent) setLoading(true);
    setError("");
    try {
      const params = new URLSearchParams(Object.entries(filters).filter(([, value]) => value));
      const [list, stats, config] = await Promise.all([
        api(`/api/ops/conversations${params.size ? `?${params}` : ""}`),
        api("/api/ops/metrics"),
        api("/api/ops/brands"),
      ]);
      const rows = list.conversations || [];
      setConversations(rows);
      setMetrics(stats);
      setBrands(config.brands || []);
      const currentId = selectedIdRef.current;
      if (selectFirst && rows.length) {
        setSelectedId(rows[0].id);
      } else if (currentId && !rows.some((row) => row.id === currentId)) {
        setSelectedId(rows[0]?.id || null);
      } else if (!currentId && rows.length) {
        setSelectedId(rows[0].id);
      }
    } catch (err) {
      setError(safeError(err));
    } finally {
      if (!silent) setLoading(false);
    }
  }, [filters]);

  const loadDetail = useCallback(async (id = selectedIdRef.current, { silent = false } = {}) => {
    if (!id) {
      setDetail(null);
      return;
    }
    if (!silent) setDetailLoading(true);
    try {
      const payload = await api(`/api/ops/conversations/${id}`);
      if (selectedIdRef.current === id) setDetail(payload);
    } catch (err) {
      notify(safeError(err), "error");
    } finally {
      if (!silent) setDetailLoading(false);
    }
  }, [notify]);

  useEffect(() => {
    if (authenticated) loadData();
  }, [authenticated, loadData]);

  useEffect(() => {
    if (authenticated && selectedId) loadDetail(selectedId);
    else if (!selectedId) setDetail(null);
  }, [authenticated, selectedId, loadDetail]);

  useEffect(() => {
    if (!authenticated || !autoRefresh) return undefined;
    const timer = window.setInterval(() => {
      loadData({ silent: true });
      if (selectedIdRef.current) loadDetail(selectedIdRef.current, { silent: true });
    }, 15000);
    return () => window.clearInterval(timer);
  }, [authenticated, autoRefresh, loadData, loadDetail]);

  useEffect(() => {
    function onKeyDown(event) {
      if (event.key === "Escape") {
        setBrandModal(false);
        setActionModal(false);
        setVoiceModal(false);
        setNewNdrModal(false);
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  const filteredConversations = useMemo(() => {
    if (quickFilter === "active") return conversations.filter((row) => ACTIVE_SET.has(row.status));
    if (quickFilter === "ops") return conversations.filter((row) => OPS_SET.has(row.status) || row.human_takeover);
    if (quickFilter === "rescued") return conversations.filter((row) => RESCUED_SET.has(row.status));
    if (quickFilter === "rto") return conversations.filter((row) => row.status === "RTO_CONFIRMED");
    return conversations;
  }, [conversations, quickFilter]);

  const queueCounts = useMemo(() => ({
    all: conversations.length,
    active: conversations.filter((row) => ACTIVE_SET.has(row.status)).length,
    ops: conversations.filter((row) => OPS_SET.has(row.status) || row.human_takeover).length,
    rescued: conversations.filter((row) => RESCUED_SET.has(row.status)).length,
    rto: conversations.filter((row) => row.status === "RTO_CONFIRMED").length,
  }), [conversations]);

  async function logout() {
    await api("/api/ops/auth/logout", { method: "POST" }).catch(() => {});
    setAuthenticated(false);
  }

  async function refresh() {
    await Promise.all([
      loadData(),
      selectedIdRef.current ? loadDetail(selectedIdRef.current, { silent: true }) : Promise.resolve(),
    ]);
  }

  async function syncTms() {
    setSyncing(true);
    setError("");
    try {
      const result = await api("/api/ops/sync-tms", { method: "POST" });
      notify(`TMS synced — ${result.created} new, ${result.existing} existing`);
      await loadData({ selectFirst: true });
    } catch (err) {
      notify(safeError(err), "error");
    } finally {
      setSyncing(false);
    }
  }

  async function createSandboxShipment(payload) {
    const result = await api("/api/ops/simulator/sandbox", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    setSelectedId(result.conversation_id);
    setMobileDetailOpen(true);
    notify(`Sandbox NDR ${result.awb} opened`);
    await loadData();
    await loadDetail(result.conversation_id);
    return result;
  }

  async function toggleTakeover() {
    if (!selectedId) return;
    const enabling = !detail?.conversation?.human_takeover;
    try {
      await api(`/api/ops/conversations/${selectedId}/takeover`, {
        method: "POST",
        body: JSON.stringify({ enabled: enabling }),
      });
      notify(enabling ? "Human takeover engaged — AI paused" : "AI assistant resumed");
      await refresh();
    } catch (err) {
      notify(safeError(err), "error");
    }
  }

  async function triggerReminder(id = selectedId) {
    if (!id) return null;
    try {
      const result = await api(`/api/ops/conversations/${id}/remind`, { method: "POST" });
      const text = result.messages?.[0]?.text;
      notify(text ? "Follow-up reminder dispatched" : "No reminder sent (paused or complete)", text ? "success" : "info");
      await refresh();
      return text;
    } catch (err) {
      notify(safeError(err), "error");
      return null;
    }
  }

  async function triggerVoice(id = selectedId) {
    if (!id) return;
    try {
      await api(`/api/ops/conversations/${id}/voice-fallback`, { method: "POST" });
      setLastVoiceId(id);
      setVoiceModal(true);
      await loadDetail(id, { silent: true });
    } catch (err) {
      notify(safeError(err), "error");
    }
  }

  function handleSelectConversation(id) {
    setSelectedId(id);
    setMobileDetailOpen(true);
  }

  if (authenticated === null) {
    return (
      <div className="grid min-h-screen place-items-center bg-paper">
        <div className="flex flex-col items-center gap-3">
          <LoaderCircle className="animate-spin text-ink" size={22} />
          <span className="font-mono text-[10px] uppercase tracking-[.2em] text-ink-muted">Opening Studio</span>
        </div>
      </div>
    );
  }
  if (!authenticated) return <LoginScreen onLogin={() => setAuthenticated(true)} />;

  return (
    <div className="min-h-screen">
      <header className="sticky top-0 z-30 border-b border-rule bg-paper/85 backdrop-blur-md">
        <div className="mx-auto flex h-[68px] max-w-[1640px] items-center justify-between gap-4 px-4 lg:px-7">
          <div className="flex items-center gap-6">
            <BrandSeal />
            <div className="hidden items-center rounded-full border border-rule bg-linen/70 p-1 md:flex">
              <SegmentedTab active={tab === "console"} icon={LayoutDashboard} onClick={() => setTab("console")}>
                Ops Console
              </SegmentedTab>
              <SegmentedTab active={tab === "simulator"} icon={MessageCircle} onClick={() => setTab("simulator")}>
                Simulator
              </SegmentedTab>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => setAutoRefresh((prev) => !prev)}
              title="Toggle 15-second live polling"
              className={cx(
                "hidden items-center gap-2 rounded-full border px-3 py-1.5 font-mono text-[10px] uppercase tracking-[.12em] transition sm:inline-flex",
                autoRefresh
                  ? "border-[#B8D7C8] bg-pine-soft text-pine-dark"
                  : "border-rule bg-ivory text-ink-muted hover:border-ink/30",
              )}
            >
              <span className={cx("h-1.5 w-1.5 rounded-full", autoRefresh ? "animate-pulse bg-pine" : "bg-ink-faint")} />
              {autoRefresh ? "Live · 15s" : "Manual"}
            </button>
            <button
              title="Refresh workspace"
              onClick={refresh}
              className="grid h-9 w-9 place-items-center rounded-full border border-rule bg-ivory text-ink-soft transition hover:border-ink/30 hover:text-ink"
            >
              <RefreshCw size={15} className={loading ? "animate-spin" : ""} />
            </button>
            <button
              title="Brand voice & policies"
              onClick={() => setBrandModal(true)}
              className="grid h-9 w-9 place-items-center rounded-full border border-rule bg-ivory text-ink-soft transition hover:border-ink/30 hover:text-ink"
            >
              <Settings2 size={15} />
            </button>
            <button
              title="Sign out"
              onClick={logout}
              className="grid h-9 w-9 place-items-center rounded-full border border-rule bg-ivory text-ink-soft transition hover:border-[#ECC1B4] hover:bg-signal-soft hover:text-signal-dark"
            >
              <LogOut size={15} />
            </button>
          </div>
        </div>

        <div className="flex border-t border-rule px-4 py-2 md:hidden">
          <div className="grid w-full grid-cols-2 rounded-full border border-rule bg-linen/70 p-1">
            <SegmentedTab active={tab === "console"} icon={LayoutDashboard} onClick={() => setTab("console")}>
              Ops Console
            </SegmentedTab>
            <SegmentedTab active={tab === "simulator"} icon={MessageCircle} onClick={() => setTab("simulator")}>
              Simulator
            </SegmentedTab>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-[1640px] px-4 py-5 lg:px-7 lg:py-6">
        {error && (
          <div className="mb-4 flex items-center justify-between gap-3 rounded-2xl border border-[#ECC1B4] bg-signal-soft px-4 py-3 text-xs font-medium text-[#9A2F14]">
            <span className="flex items-center gap-2"><AlertCircle size={15} className="shrink-0" />{error}</span>
            <button onClick={() => setError("")} className="rounded-md p-1 hover:bg-white/60"><X size={14} /></button>
          </div>
        )}

        {tab === "console" ? (
          <OpsConsole
            conversations={filteredConversations}
            totalCount={conversations.length}
            queueCounts={queueCounts}
            quickFilter={quickFilter}
            onQuickFilter={setQuickFilter}
            brands={brands}
            selectedId={selectedId}
            onSelect={handleSelectConversation}
            detail={detail}
            detailLoading={detailLoading}
            metrics={metrics}
            filters={filters}
            onFilters={setFilters}
            panelTab={consolePanelTab}
            onPanelTab={setConsolePanelTab}
            onSync={syncTms}
            syncing={syncing}
            loading={loading}
            onTakeover={toggleTakeover}
            onReply={async (text) => {
              await api(`/api/ops/conversations/${selectedId}/ops-reply`, {
                method: "POST",
                body: JSON.stringify({ text }),
              });
              notify("Ops reply recorded");
              await refresh();
            }}
            onManualAction={() => setActionModal(true)}
            onVoice={() => triggerVoice(selectedId)}
            onReminder={() => triggerReminder(selectedId)}
            onNewSandbox={() => setNewNdrModal(true)}
            onOpenSimulator={() => {
              setTab("simulator");
              setMobileDetailOpen(true);
            }}
            onBrands={() => setBrandModal(true)}
            onNotify={notify}
            mobileDetailOpen={mobileDetailOpen}
            onMobileBack={() => setMobileDetailOpen(false)}
          />
        ) : (
          <Simulator
            conversations={conversations}
            selectedId={selectedId}
            onSelect={handleSelectConversation}
            detail={detail}
            detailLoading={detailLoading}
            onRefresh={refresh}
            onNewSandbox={() => setNewNdrModal(true)}
            onQuickScenario={async (scenario) => {
              try {
                await createSandboxShipment({
                  reason_code: scenario.reason_code,
                  language: scenario.language,
                  customer_name: scenario.customer_name,
                });
              } catch (err) {
                notify(safeError(err), "error");
              }
            }}
            onOpenAwb={async (awb) => {
              const result = await api("/api/ops/simulator/conversations", {
                method: "POST",
                body: JSON.stringify({ awb }),
              });
              setSelectedId(result.conversation_id);
              setMobileDetailOpen(true);
              notify(`Opened ${awb}`);
              await loadData();
              await loadDetail(result.conversation_id);
            }}
            onSend={async (text) => {
              const result = await api(`/api/ops/simulator/conversations/${selectedId}/messages`, {
                method: "POST",
                body: JSON.stringify({ text }),
              });
              await refresh();
              return result.reply;
            }}
            onReminder={() => triggerReminder(selectedId)}
            onVoice={() => triggerVoice(selectedId)}
            onViewInConsole={(nextTab = "chat") => {
              setConsolePanelTab(nextTab);
              setTab("console");
              setMobileDetailOpen(true);
            }}
            onNotify={notify}
            mobileDetailOpen={mobileDetailOpen}
            onMobileBack={() => setMobileDetailOpen(false)}
          />
        )}
      </main>

      {newNdrModal && (
        <NewSandboxModal
          onClose={() => setNewNdrModal(false)}
          onCreate={async (payload) => {
            await createSandboxShipment(payload);
            setNewNdrModal(false);
            setTab("simulator");
          }}
        />
      )}
      {brandModal && (
        <BrandModal
          brands={brands}
          onClose={() => setBrandModal(false)}
          onSaved={async () => {
            setBrandModal(false);
            await loadData();
            notify("Brand policies updated");
          }}
        />
      )}
      {actionModal && selectedId && (
        <ManualActionModal
          conversation={detail?.conversation}
          onClose={() => setActionModal(false)}
          onSubmit={async (payload) => {
            await api(`/api/ops/conversations/${selectedId}/manual-action`, {
              method: "POST",
              body: JSON.stringify(payload),
            });
            setActionModal(false);
            notify("Manual TMS override applied");
            await refresh();
          }}
        />
      )}
      {voiceModal && lastVoiceId && (
        <VoiceModal
          conversation={detail?.conversation}
          onClose={() => setVoiceModal(false)}
          onAnswer={async (text) => {
            const result = await api(`/api/ops/voice-answer/${lastVoiceId}`, {
              method: "POST",
              body: JSON.stringify({ text }),
            });
            if (result.reply && "speechSynthesis" in window) {
              const utterance = new SpeechSynthesisUtterance(result.reply);
              utterance.lang = { en: "en-IN", hinglish: "hi-IN", hi: "hi-IN", ta: "ta-IN" }[detail?.conversation?.language] || "en-IN";
              window.speechSynthesis.speak(utterance);
            }
            notify(
              result.reply ? "Voice reply processed by agent" : "No reply: paused or complete",
              result.reply ? "success" : "info",
            );
            setVoiceModal(false);
            await refresh();
          }}
        />
      )}

      <ToastStack toasts={toasts} onDismiss={dismissToast} />
    </div>
  );
}

function SegmentedTab({ active, icon: Icon, children, onClick }) {
  return (
    <button
      onClick={onClick}
      className={cx(
        "inline-flex items-center justify-center gap-2 rounded-full px-4 py-1.5 text-xs font-semibold transition",
        active
          ? "bg-ink text-paper shadow-sm"
          : "text-ink-muted hover:text-ink",
      )}
    >
      <Icon size={14} />
      {children}
    </button>
  );
}

function MetricLedger({ metrics }) {
  const rescuedPct = Number(metrics?.rescued_percent ?? 0);
  const hero = [
    {
      label: "Rescue Rate",
      value: `${rescuedPct}%`,
      sub: `${metrics?.rescued ?? 0} of ${metrics?.contacted ?? 0} shipments`,
      accent: "text-pine",
      bar: true,
    },
    {
      label: "Value Saved",
      value: `₹${Number(metrics?.estimated_inr_saved || 0).toLocaleString("en-IN")}`,
      sub: "at ₹175 per rescued order",
      accent: "text-ink",
    },
    {
      label: "Active & Contacted",
      value: metrics?.contacted ?? "0",
      sub: `${metrics?.resolved ?? 0} resolved outcomes`,
      accent: "text-ink",
    },
    {
      label: "RTO Confirmed",
      value: metrics?.rto_confirmed ?? "0",
      sub: "returned to origin",
      accent: Number(metrics?.rto_confirmed) > 0 ? "text-signal" : "text-ink",
    },
  ];
  const secondary = [
    ["Median resolve", metrics?.median_time_to_resolve || "—"],
    ["Human takeover", `${metrics?.human_takeover_percent ?? 0}%`],
    ["LLM cost / rescue", `₹${Number(metrics?.avg_inr_llm_cost_per_rescued_shipment || 0).toFixed(2)}`],
  ];

  return (
    <section className="overflow-hidden rounded-2xl border border-rule bg-ivory shadow-paper">
      <div className="grid grid-cols-2 divide-x divide-y divide-rule md:grid-cols-4 md:divide-y-0">
        {hero.map((item) => (
          <div key={item.label} className="p-4 sm:px-5 sm:py-4">
            <div className="font-mono text-[10px] uppercase tracking-[.16em] text-ink-faint">{item.label}</div>
            <div className={cx("mt-1.5 font-serif text-[36px] leading-none tracking-[-0.02em] tabular-nums sm:text-[42px]", item.accent)}>
              {item.value}
            </div>
            {item.bar && (
              <div className="mt-2.5 h-1 w-full overflow-hidden rounded-full bg-linen">
                <div
                  className="h-full rounded-full bg-pine transition-all duration-700"
                  style={{ width: `${Math.min(100, Math.max(0, rescuedPct))}%` }}
                />
              </div>
            )}
            <div className="mt-1.5 text-[11px] text-ink-muted">{item.sub}</div>
          </div>
        ))}
      </div>
      <div className="flex flex-wrap items-center justify-between gap-3 border-t border-dashed border-rule bg-paper/60 px-5 py-2">
        <div className="flex flex-wrap items-center gap-x-6 gap-y-1">
          {secondary.map(([label, value]) => (
            <div key={label} className="flex items-center gap-2 text-xs">
              <span className="font-mono text-[10px] uppercase tracking-[.12em] text-ink-faint">{label}</span>
              <span className="font-mono text-[11px] font-semibold text-ink tabular-nums">{value}</span>
            </div>
          ))}
        </div>
        <span className="hidden font-mono text-[10px] uppercase tracking-[.14em] text-ink-faint sm:inline">
          All times IST
        </span>
      </div>
    </section>
  );
}

function OpsConsole({
  conversations, totalCount, queueCounts, quickFilter, onQuickFilter,
  brands, selectedId, onSelect, detail, detailLoading, metrics, filters,
  onFilters, panelTab, onPanelTab, onSync, syncing, loading, onTakeover,
  onReply, onManualAction, onVoice, onReminder, onNewSandbox,
  onOpenSimulator, onBrands, onNotify, mobileDetailOpen, onMobileBack,
}) {
  const [showFilters, setShowFilters] = useState(false);
  const [showInspector, setShowInspector] = useState(true);
  const searchRef = useRef(null);
  const selected = detail?.conversation;
  const activeFilterCount = ["status", "reason_code", "language", "brand"].filter((k) => Boolean(filters[k])).length;

  useEffect(() => {
    function focusSearch(event) {
      if (event.key === "/" && !["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement?.tagName)) {
        event.preventDefault();
        searchRef.current?.focus();
      }
    }
    window.addEventListener("keydown", focusSearch);
    return () => window.removeEventListener("keydown", focusSearch);
  }, []);

  const clearFilters = () => {
    onFilters({ status: "", reason_code: "", language: "", brand: "", awb: "" });
    onQuickFilter("all");
  };

  return (
    <div className="animate-in space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <div className="font-mono text-[10px] uppercase tracking-[.2em] text-signal">Control Desk</div>
          <h1 className="mt-1 font-serif text-[36px] leading-[1.02] tracking-[-0.02em] text-ink sm:text-[42px]">
            Live Ops <em>Manifest</em>
          </h1>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button variant="secondary" size="sm" icon={Plus} onClick={onNewSandbox}>New test NDR</Button>
          <Button variant="secondary" size="sm" icon={Settings2} onClick={onBrands} className="hidden sm:inline-flex">Brands</Button>
          <Button variant="primary" size="sm" icon={CloudDownload} onClick={onSync} disabled={syncing}>
            {syncing ? "Syncing…" : "Sync TMS"}
          </Button>
        </div>
      </div>

      <MetricLedger metrics={metrics} />

      {totalCount === 0 && !loading && (
        <QuickStartStrip onSync={onSync} syncing={syncing} onNewSandbox={onNewSandbox} onOpenSimulator={onOpenSimulator} />
      )}

      <section
        className={cx(
          "grid overflow-hidden rounded-2xl border border-rule bg-ivory shadow-paper",
          "lg:h-[calc(100vh-300px)] lg:min-h-[580px]",
          showInspector && selected
            ? "lg:grid-cols-[324px_minmax(0,1fr)] 2xl:grid-cols-[336px_minmax(0,1fr)_292px]"
            : "lg:grid-cols-[324px_minmax(0,1fr)]",
        )}
      >
        <aside
          className={cx(
            "min-h-0 flex-col border-b border-rule lg:flex lg:border-b-0 lg:border-r",
            mobileDetailOpen ? "hidden" : "flex",
          )}
        >
          <div className="space-y-3 border-b border-rule p-4">
            <div className="flex items-center justify-between">
              <div className="flex items-baseline gap-2">
                <h2 className="font-serif text-xl leading-none text-ink">Shipments</h2>
                <span className="font-mono text-[11px] text-ink-faint tabular-nums">({conversations.length})</span>
              </div>
              <div className="flex items-center gap-1">
                {(activeFilterCount > 0 || filters.awb || quickFilter !== "all") && (
                  <button
                    onClick={clearFilters}
                    className="inline-flex items-center gap-1 rounded-full px-2 py-0.5 font-mono text-[10px] uppercase tracking-wide text-signal hover:bg-signal-soft"
                  >
                    <RotateCcw size={10} /> Reset
                  </button>
                )}
                <button
                  onClick={() => setShowFilters((prev) => !prev)}
                  className={cx(
                    "inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 font-mono text-[10px] uppercase tracking-wide transition",
                    showFilters || activeFilterCount > 0
                      ? "border-ink bg-ink text-paper"
                      : "border-rule text-ink-muted hover:border-ink/30",
                  )}
                >
                  <SlidersHorizontal size={10} />
                  Filter{activeFilterCount > 0 ? ` ${activeFilterCount}` : ""}
                </button>
              </div>
            </div>

            <div className="relative">
              <Search className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-ink-faint" size={14} />
              <input
                ref={searchRef}
                value={filters.awb}
                onChange={(event) => onFilters({ ...filters, awb: event.target.value })}
                placeholder="Search AWB…  (/)"
                className="w-full rounded-xl border border-rule bg-paper/70 py-2 pl-9 pr-8 font-mono text-xs text-ink outline-none transition placeholder:text-ink-faint focus:border-ink focus:bg-white"
              />
              {filters.awb && (
                <button
                  onClick={() => onFilters({ ...filters, awb: "" })}
                  className="absolute right-2 top-1/2 -translate-y-1/2 rounded-md p-1 text-ink-faint hover:text-ink"
                >
                  <X size={12} />
                </button>
              )}
            </div>

            <div className="flex flex-wrap gap-1.5">
              {[
                ["all", "All", queueCounts.all],
                ["active", "Active", queueCounts.active],
                ["ops", "Ops", queueCounts.ops],
                ["rescued", "Rescued", queueCounts.rescued],
                ["rto", "RTO", queueCounts.rto],
              ].map(([id, label, count]) => (
                <button
                  key={id}
                  onClick={() => onQuickFilter(id)}
                  className={cx(
                    "inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[11px] font-medium transition tabular-nums",
                    quickFilter === id
                      ? "border-ink bg-ink text-paper"
                      : "border-rule bg-paper/50 text-ink-muted hover:border-ink/30 hover:text-ink",
                  )}
                >
                  {label}
                  <span className={cx("font-mono text-[10px]", quickFilter === id ? "text-paper/65" : "text-ink-faint")}>{count}</span>
                </button>
              ))}
            </div>

            {showFilters && (
              <div className="grid grid-cols-2 gap-2 pt-1 animate-in">
                <select value={filters.status} onChange={(event) => onFilters({ ...filters, status: event.target.value })} className="min-w-0 rounded-lg border border-rule bg-ivory px-2 py-1.5 text-xs text-ink-soft outline-none focus:border-ink">
                  <option value="">All statuses</option>
                  {Object.entries(STATUS_LABEL).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
                </select>
                <select value={filters.reason_code} onChange={(event) => onFilters({ ...filters, reason_code: event.target.value })} className="min-w-0 rounded-lg border border-rule bg-ivory px-2 py-1.5 text-xs text-ink-soft outline-none focus:border-ink">
                  <option value="">All reasons</option>
                  {REASONS.map((reason) => <option key={reason} value={reason}>{REASON_LABEL[reason]}</option>)}
                </select>
                <select value={filters.language} onChange={(event) => onFilters({ ...filters, language: event.target.value })} className="min-w-0 rounded-lg border border-rule bg-ivory px-2 py-1.5 text-xs text-ink-soft outline-none focus:border-ink">
                  <option value="">All languages</option>
                  {LANGUAGES.map((language) => <option key={language} value={language}>{LANG_LABEL[language]}</option>)}
                </select>
                <select value={filters.brand} onChange={(event) => onFilters({ ...filters, brand: event.target.value })} className="min-w-0 rounded-lg border border-rule bg-ivory px-2 py-1.5 text-xs text-ink-soft outline-none focus:border-ink">
                  <option value="">All brands</option>
                  {brands.map((item) => <option key={item.brand} value={item.brand}>{item.brand}</option>)}
                </select>
              </div>
            )}
          </div>

          <div className="scrollbar-soft min-h-[260px] flex-1 divide-y divide-rule/70 overflow-y-auto">
            {conversations.length === 0 ? (
              <EmptyQueue onSync={onSync} onNewSandbox={onNewSandbox} filtered={totalCount > 0} onClear={clearFilters} />
            ) : (
              conversations.map((conversation, index) => (
                <ShipmentRow
                  key={conversation.id}
                  conversation={conversation}
                  active={selectedId === conversation.id}
                  index={index}
                  onClick={() => onSelect(conversation.id)}
                />
              ))
            )}
          </div>
        </aside>

        <section
          className={cx(
            "min-h-[540px] min-w-0 flex-col lg:flex lg:min-h-0",
            mobileDetailOpen ? "flex" : "hidden",
          )}
        >
          {!selected ? (
            <EmptyDetail onSync={onSync} onNewSandbox={onNewSandbox} />
          ) : (
            <>
              <div className="flex flex-wrap items-center justify-between gap-3 border-b border-rule bg-ivory px-4 py-3.5 sm:px-6">
                <div className="flex min-w-0 items-center gap-3">
                  <button
                    onClick={onMobileBack}
                    className="grid h-8 w-8 shrink-0 place-items-center rounded-full border border-rule text-ink lg:hidden"
                    aria-label="Back to queue"
                  >
                    <ArrowLeft size={14} />
                  </button>
                  <Monogram name={selected.customer_name || selected.awb} tone={selected.human_takeover ? "ochre" : "pine"} />
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <h2 className="truncate font-serif text-[23px] leading-none text-ink">
                        {selected.customer_name || "Customer"}
                      </h2>
                      <span className="inline-flex items-center gap-0.5 rounded-md border border-rule bg-paper px-1.5 py-0.5 font-mono text-[10px] text-ink-soft">
                        {selected.awb}
                        <CopyButton value={selected.awb} onCopy={() => onNotify("AWB copied", "info")} />
                      </span>
                    </div>
                    <div className="mt-1 flex flex-wrap items-center gap-2 text-[11px] text-ink-muted">
                      <span>{selected.brand || "Unknown brand"}</span>
                      <span className="text-rule">/</span>
                      <span>{REASON_LABEL[selected.reason_code] || selected.reason_code}</span>
                      <span className="text-rule">/</span>
                      <span className="font-mono text-[10px] uppercase">{LANG_LABEL[selected.language] || selected.language}</span>
                    </div>
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  <StatusStamp status={selected.status} />
                  <Button
                    variant={selected.human_takeover ? "danger" : "secondary"}
                    size="xs"
                    icon={selected.human_takeover ? Bot : UserRoundCheck}
                    onClick={onTakeover}
                  >
                    {selected.human_takeover ? "Resume AI" : "Take over"}
                  </Button>
                  <button
                    onClick={() => setShowInspector((prev) => !prev)}
                    title={showInspector ? "Hide waybill" : "Show waybill"}
                    className={cx(
                      "hidden h-7 w-7 place-items-center rounded-full border transition 2xl:grid",
                      showInspector
                        ? "border-ink bg-ink text-paper"
                        : "border-rule text-ink-muted hover:border-ink/30",
                    )}
                  >
                    <PanelRight size={13} />
                  </button>
                </div>
              </div>

              <div className="flex items-center justify-between border-b border-rule bg-paper/40 px-4 sm:px-6">
                <div className="flex gap-1">
                  <DetailTab active={panelTab === "chat"} onClick={() => onPanelTab("chat")} icon={MessageCircle} count={detail?.messages?.length || 0}>
                    Transcript
                  </DetailTab>
                  <DetailTab active={panelTab === "timeline"} onClick={() => onPanelTab("timeline")} icon={Activity} count={detail?.shipment_events?.length || 0}>
                    Audit Log
                  </DetailTab>
                  <DetailTab active={panelTab === "writes"} onClick={() => onPanelTab("writes")} icon={Code2} count={detail?.writeback_ledger?.length || 0}>
                    Writebacks
                  </DetailTab>
                </div>
                <div className="hidden items-center gap-2.5 sm:flex">
                  {detailLoading && <LoaderCircle size={13} className="animate-spin text-ink-muted" />}
                  <button
                    onClick={onOpenSimulator}
                    className="inline-flex items-center gap-1.5 font-mono text-[10px] uppercase tracking-[.12em] text-pine transition hover:underline"
                  >
                    Open in Simulator <ArrowUpRight size={12} />
                  </button>
                </div>
              </div>

              {panelTab === "chat" ? (
                <ChatPanel
                  detail={detail}
                  onReply={onReply}
                  onManualAction={onManualAction}
                  onVoice={onVoice}
                  onReminder={onReminder}
                  onNotify={onNotify}
                />
              ) : panelTab === "timeline" ? (
                <TimelinePanel events={detail?.shipment_events || []} />
              ) : (
                <LedgerPanel rows={detail?.writeback_ledger || []} onNotify={onNotify} />
              )}
            </>
          )}
        </section>

        {showInspector && selected && (
          <WaybillInspector
            detail={detail}
            onTakeover={onTakeover}
            onManualAction={onManualAction}
            onReminder={onReminder}
            onVoice={onVoice}
            onOpenSimulator={onOpenSimulator}
            onNotify={onNotify}
          />
        )}
      </section>
    </div>
  );
}

function QuickStartStrip({ onSync, syncing, onNewSandbox, onOpenSimulator }) {
  return (
    <div className="rounded-2xl border border-dashed border-ink/25 bg-ivory p-5 shadow-lift">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <div className="font-mono text-[10px] uppercase tracking-[.2em] text-signal">First Run Guide</div>
          <h2 className="mt-1 font-serif text-2xl text-ink">Ready when you are — pick how to start.</h2>
          <p className="mt-0.5 text-xs text-ink-muted">Sync real open NDRs from TMS or spin up a live multilingual sandbox shipment.</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button variant="primary" size="sm" icon={CloudDownload} onClick={onSync} disabled={syncing}>
            {syncing ? "Syncing…" : "01 · Sync TMS"}
          </Button>
          <Button variant="secondary" size="sm" icon={Plus} onClick={onNewSandbox}>
            02 · Sandbox NDR
          </Button>
          <Button variant="pine" size="sm" icon={MessageCircle} onClick={onOpenSimulator}>
            03 · Open Simulator
          </Button>
        </div>
      </div>
    </div>
  );
}

function WaybillInspector({ detail, onTakeover, onManualAction, onReminder, onVoice, onOpenSimulator, onNotify }) {
  const c = detail?.conversation;
  if (!c) return null;
  const totalTokens = (detail?.messages || []).reduce(
    (sum, m) => sum + (m.prompt_tokens || 0) + (m.completion_tokens || 0),
    0,
  );
  return (
    <aside className="hidden min-h-0 flex-col overflow-y-auto border-l border-rule bg-paper/55 p-4 scrollbar-soft 2xl:flex">
      <div className="flex items-center justify-between">
        <span className="font-mono text-[10px] uppercase tracking-[.18em] text-ink-muted">Waybill</span>
        <span className="font-mono text-[10px] text-ink-faint">#{c.id}</span>
      </div>

      <div className="mt-3 overflow-hidden rounded-2xl border border-rule bg-ivory shadow-lift">
        <div className="bg-ink px-4 py-3 text-paper">
          <div className="font-mono text-[9px] uppercase tracking-[.2em] text-paper/55">Air Waybill No.</div>
          <div className="mt-1 flex items-center justify-between gap-2 font-mono text-xs font-medium">
            <span className="truncate">{c.awb}</span>
            <CopyButton value={c.awb} onCopy={() => onNotify("AWB copied", "info")} className="text-paper/60 hover:bg-white/10 hover:text-paper" />
          </div>
        </div>

        <div className="divide-y divide-dashed divide-rule px-4 py-1">
          <dl className="space-y-2.5 py-3 text-xs">
            {[
              ["Brand", c.brand || "—"],
              ["City", c.city || "—"],
              ["Reason", REASON_LABEL[c.reason_code] || c.reason_code],
              ["Language", LANG_LABEL[c.language] || c.language],
              ["NDR Ref", c.ndr_id || "—"],
            ].map(([label, value]) => (
              <div key={label} className="flex items-center justify-between gap-2">
                <dt className="font-mono text-[10px] uppercase tracking-[.1em] text-ink-faint">{label}</dt>
                <dd className="truncate font-medium text-ink">{value}</dd>
              </div>
            ))}
          </dl>
          <dl className="space-y-2.5 py-3 text-xs">
            {[
              ["Controller", c.human_takeover ? "Human Ops" : "AI Agent"],
              ["Tokens", totalTokens.toLocaleString("en-IN")],
              ["Writebacks", `${detail?.writeback_ledger?.length || 0}`],
            ].map(([label, value]) => (
              <div key={label} className="flex items-center justify-between gap-2">
                <dt className="font-mono text-[10px] uppercase tracking-[.1em] text-ink-faint">{label}</dt>
                <dd className="font-mono text-[11px] font-medium text-ink tabular-nums">{value}</dd>
              </div>
            ))}
          </dl>
        </div>
      </div>

      <div className="mt-5 font-mono text-[10px] uppercase tracking-[.18em] text-ink-muted">Dispatch Actions</div>
      <div className="mt-2.5 space-y-1.5">
        <ActionTile icon={MessageCircle} label="Test as customer" helper="Switch to Simulator" onClick={onOpenSimulator} accent="pine" />
        <ActionTile icon={SquarePen} label="TMS override" helper="Slot, address, or RTO" onClick={onManualAction} />
        <ActionTile icon={Bell} label="Send reminder" helper="Follow-up nudge" onClick={onReminder} />
        <ActionTile icon={PhoneCall} label="Voice fallback" helper="Simulated demo call" onClick={onVoice} />
        <ActionTile
          icon={c.human_takeover ? Bot : UserRoundCheck}
          label={c.human_takeover ? "Resume AI agent" : "Take over chat"}
          helper={c.human_takeover ? "Return to autopilot" : "Pause automation"}
          onClick={onTakeover}
          accent={c.human_takeover ? "ochre" : undefined}
        />
      </div>
    </aside>
  );
}

function ActionTile({ icon: Icon, label, helper, onClick, accent }) {
  return (
    <button
      onClick={onClick}
      className={cx(
        "flex w-full items-center gap-3 rounded-xl border px-3 py-2.5 text-left transition",
        accent === "pine"
          ? "border-[#B8D7C8] bg-pine-soft/75 hover:bg-pine-soft"
          : accent === "ochre"
            ? "border-[#E7CFA2] bg-ochre-soft/75 hover:bg-ochre-soft"
            : "border-rule bg-ivory hover:border-ink/30 hover:bg-white",
      )}
    >
      <Icon
        size={15}
        className={cx(
          "shrink-0",
          accent === "pine" ? "text-pine" : accent === "ochre" ? "text-ochre" : "text-ink-soft",
        )}
      />
      <span className="min-w-0 flex-1">
        <span className="block truncate text-xs font-semibold text-ink">{label}</span>
        <span className="block truncate text-[10px] text-ink-muted">{helper}</span>
      </span>
      <ChevronRight size={13} className="shrink-0 text-ink-faint" />
    </button>
  );
}

function ShipmentRow({ conversation, active, index, onClick }) {
  const tones = ["ink", "pine", "cobalt", "ochre", "signal"];
  return (
    <button
      onClick={onClick}
      className={cx(
        "relative flex w-full items-start gap-3 px-4 py-3.5 text-left transition",
        active ? "bg-paper" : "hover:bg-paper/55",
      )}
    >
      {active && <span className="absolute inset-y-0 left-0 w-[3px] bg-signal" />}
      <Monogram name={conversation.customer_name || conversation.awb} tone={tones[index % tones.length]} size="sm" />
      <span className="min-w-0 flex-1">
        <span className="flex items-center justify-between gap-2">
          <span className="truncate text-[13px] font-semibold text-ink">
            {conversation.customer_name || conversation.awb}
          </span>
          <span className="shrink-0 font-mono text-[10px] text-ink-faint tabular-nums">{shortTime(conversation.updated_at)}</span>
        </span>
        <span className="mt-0.5 flex items-center gap-1.5 text-[11px] text-ink-muted">
          <span className="truncate font-mono text-[10px]">{conversation.awb}</span>
          {conversation.city && <span className="truncate">· {conversation.city}</span>}
        </span>
        <span className="mt-2 flex flex-wrap items-center gap-1.5">
          <StatusStamp status={conversation.status} size="xs" />
          <span className="rounded-full border border-rule bg-ivory px-1.5 py-0.5 font-mono text-[9.5px] text-ink-muted">
            {LANG_SHORT[conversation.language] || conversation.language}
          </span>
        </span>
      </span>
    </button>
  );
}

function DetailTab({ active, onClick, icon: Icon, count, children }) {
  return (
    <button
      onClick={onClick}
      className={cx(
        "inline-flex h-11 items-center gap-1.5 border-b-2 px-3 text-xs font-medium transition",
        active
          ? "border-signal text-ink"
          : "border-transparent text-ink-muted hover:text-ink",
      )}
    >
      <Icon size={13} />
      <span>{children}</span>
      {typeof count === "number" && (
        <span className={cx("font-mono text-[10px] tabular-nums", active ? "text-signal" : "text-ink-faint")}>
          {count}
        </span>
      )}
    </button>
  );
}

function ChatPanel({ detail, onReply, onManualAction, onVoice, onReminder, onNotify }) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const bottomRef = useRef(null);
  const messages = detail?.messages || [];
  const takeover = Boolean(detail?.conversation?.human_takeover);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages.length, detail?.conversation?.id]);

  async function send(event) {
    event.preventDefault();
    if (!text.trim() || busy) return;
    setBusy(true);
    const value = text.trim();
    setText("");
    try {
      await onReply(value);
    } catch (err) {
      setText(value);
      onNotify(safeError(err), "error");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      {takeover && (
        <div className="flex items-center gap-2 border-b border-[#E7CFA2] bg-ochre-soft px-5 py-2 text-xs font-medium text-[#7A4E08]">
          <Headphones size={13} />
          Human takeover engaged — automated AI replies are paused for this shipment.
        </div>
      )}
      <div className="drafting-canvas scrollbar-soft flex-1 space-y-4 overflow-y-auto px-4 py-5 sm:px-7">
        {messages.length === 0 ? (
          <div className="grid h-full min-h-48 place-items-center text-center">
            <div className="rounded-2xl border border-rule bg-ivory px-7 py-6 shadow-lift">
              <MessageCircle size={20} className="mx-auto text-ink-faint" />
              <p className="mt-2 font-serif text-xl text-ink">No messages yet</p>
              <p className="mt-0.5 text-xs text-ink-muted">Open the Simulator to begin this conversation.</p>
            </div>
          </div>
        ) : (
          messages.map((message) => <MessageBubble key={message.id} message={message} />)
        )}
        <div ref={bottomRef} />
      </div>
      <div className="border-t border-rule bg-ivory p-4">
        <div className="mb-2.5 flex flex-wrap items-center gap-1.5">
          <Button size="xs" icon={SquarePen} onClick={onManualAction}>TMS Override</Button>
          <Button size="xs" icon={Bell} onClick={onReminder}>Send Reminder</Button>
          <Button size="xs" icon={PhoneCall} onClick={onVoice}>Voice Call</Button>
        </div>
        <form onSubmit={send} className="flex items-end gap-2 rounded-2xl border border-rule bg-paper/80 p-1.5 transition focus-within:border-ink focus-within:bg-white">
          <textarea
            rows={1}
            value={text}
            onChange={(event) => setText(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter" && !event.shiftKey) {
                event.preventDefault();
                send(event);
              }
            }}
            placeholder="Write a manual ops reply… (Enter to send)"
            className="max-h-28 min-h-9 flex-1 resize-none bg-transparent px-3 py-2 text-sm text-ink outline-none placeholder:text-ink-faint"
          />
          <button
            disabled={!text.trim() || busy}
            className="grid h-9 w-9 shrink-0 place-items-center rounded-full bg-ink text-paper transition hover:bg-signal disabled:opacity-35"
            aria-label="Send reply"
          >
            {busy ? <LoaderCircle className="animate-spin" size={15} /> : <Send size={14} />}
          </button>
        </form>
      </div>
    </div>
  );
}

function MessageBubble({ message }) {
  const customer = message.role === "customer";
  const ops = message.role === "ops";
  const tokens = (message.prompt_tokens || 0) + (message.completion_tokens || 0);
  return (
    <div className={cx("flex animate-in", customer ? "justify-start" : "justify-end")}>
      <div
        className={cx(
          "max-w-[85%] rounded-2xl px-4 py-3 shadow-lift sm:max-w-[74%]",
          customer
            ? "rounded-tl-sm border border-rule bg-ivory text-ink"
            : ops
              ? "rounded-tr-sm bg-ink text-paper"
              : "rounded-tr-sm border border-[#BDD7CA] bg-pine-soft text-[#132C22]",
        )}
      >
        <div
          className={cx(
            "mb-1 flex items-center gap-1.5 font-mono text-[9.5px] uppercase tracking-[.12em]",
            ops ? "text-paper/55" : customer ? "text-ink-faint" : "text-pine",
          )}
        >
          {customer ? <><UserRound size={10} /> Customer</> : ops ? <><Headphones size={10} /> Ops Desk</> : <><Bot size={10} /> AI Agent</>}
        </div>
        <p className="whitespace-pre-wrap text-[13.5px] leading-6">{message.text}</p>
        <div
          className={cx(
            "mt-1.5 flex items-center justify-end gap-1.5 font-mono text-[10px] tabular-nums",
            ops ? "text-paper/45" : "text-ink-faint",
          )}
        >
          {tokens > 0 && (
            <span title={`Prompt ${message.prompt_tokens} · Completion ${message.completion_tokens}`}>
              {tokens}t
            </span>
          )}
          <span>{shortTime(message.created_at)}</span>
          {!customer && <CheckCheck size={12} />}
        </div>
      </div>
    </div>
  );
}

function TypingBubble() {
  return (
    <div className="flex justify-end animate-in">
      <div className="inline-flex items-center gap-2 rounded-2xl rounded-tr-sm border border-[#BDD7CA] bg-pine-soft px-4 py-3 font-mono text-[10px] uppercase tracking-[.12em] text-pine shadow-lift">
        <Bot size={12} />
        <span>Drafting reply</span>
        <span className="inline-flex items-center gap-1">
          <span className="typing-dot h-1.5 w-1.5 rounded-full bg-pine" />
          <span className="typing-dot h-1.5 w-1.5 rounded-full bg-pine" />
          <span className="typing-dot h-1.5 w-1.5 rounded-full bg-pine" />
        </span>
      </div>
    </div>
  );
}

function TimelinePanel({ events }) {
  return (
    <div className="scrollbar-soft flex-1 overflow-y-auto bg-paper/40 p-5 sm:p-7">
      <div className="mb-6">
        <h3 className="font-serif text-2xl text-ink">Audit Chronology</h3>
        <p className="mt-0.5 text-xs text-ink-muted">Every automated decision, safety gate, and TMS event recorded for this shipment.</p>
      </div>
      {events.length === 0 ? (
        <EmptyDetail compact message="No audit events recorded yet." />
      ) : (
        <ol className="relative ml-2 border-l border-rule pl-6">
          {events.map((event) => {
            const dotTone = event.event_type.includes("TMS")
              ? "bg-pine"
              : event.event_type.includes("SAFETY") || event.event_type.includes("OPT")
                ? "bg-ochre"
                : event.event_type.includes("OPS")
                  ? "bg-ink"
                  : "bg-signal";
            const hasDetails = Object.keys(event.details || {}).length > 0;
            return (
              <li key={event.id} className="relative pb-5 last:pb-0">
                <span className={cx("absolute -left-[29px] top-2 h-2.5 w-2.5 rounded-full ring-4 ring-paper", dotTone)} />
                <div className="rounded-xl border border-rule bg-ivory p-4 shadow-lift">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <h4 className="font-mono text-[11px] font-semibold uppercase tracking-[.08em] text-ink">
                      {event.event_type.replaceAll("_", " ")}
                    </h4>
                    <time className="font-mono text-[10px] text-ink-faint tabular-nums">
                      {new Date(event.created_at).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Kolkata" })}
                    </time>
                  </div>
                  {hasDetails && (
                    <pre className="mt-2.5 overflow-x-auto rounded-lg border border-rule/70 bg-paper/70 p-2.5 font-mono text-[10.5px] leading-5 text-ink-soft">
                      {JSON.stringify(event.details, null, 2)}
                    </pre>
                  )}
                </div>
              </li>
            );
          })}
        </ol>
      )}
    </div>
  );
}

function LedgerPanel({ rows, onNotify }) {
  return (
    <div className="scrollbar-soft flex-1 overflow-auto bg-paper/40 p-5 sm:p-7">
      <div className="mb-6">
        <h3 className="font-serif text-2xl text-ink">Writeback Ledger</h3>
        <p className="mt-0.5 text-xs text-ink-muted">Idempotency keys and canonical payloads dispatched to the TMS.</p>
      </div>
      {rows.length === 0 ? (
        <EmptyDetail compact message="No TMS writebacks recorded yet." />
      ) : (
        <div className="space-y-3">
          {rows.map((row) => (
            <div key={row.idempotency_key} className="rounded-2xl border border-rule bg-ivory p-4 shadow-lift">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <Code2 size={14} className="text-pine" />
                  <span className="font-serif text-xl capitalize text-ink">{row.action.replaceAll("_", " ")}</span>
                </div>
                <StatusStamp status={row.status === "applied" ? "ADDRESS_UPDATED" : row.status} size="xs" />
              </div>
              <div className="mt-3 flex items-center justify-between gap-2 rounded-lg border border-dashed border-rule bg-paper/70 px-3 py-2 font-mono text-[10.5px] text-ink-soft">
                <span className="truncate">{row.idempotency_key}</span>
                <CopyButton value={row.idempotency_key} onCopy={() => onNotify("Idempotency key copied", "info")} />
              </div>
              <pre className="mt-2.5 overflow-x-auto rounded-lg border border-rule/60 bg-paper/40 p-3 font-mono text-[10.5px] leading-5 text-ink-soft">
                {JSON.stringify(row.canonical_payload, null, 2)}
              </pre>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

function EmptyQueue({ onSync, onNewSandbox, filtered, onClear }) {
  if (filtered) {
    return (
      <div className="grid min-h-56 place-items-center px-6 text-center">
        <div>
          <Search size={20} className="mx-auto text-ink-faint" />
          <h3 className="mt-3 font-serif text-xl text-ink">Nothing matches</h3>
          <p className="mt-1 text-xs text-ink-muted">Clear your search or filter to see all shipments.</p>
          <Button size="xs" variant="secondary" icon={RotateCcw} className="mt-3" onClick={onClear}>Reset</Button>
        </div>
      </div>
    );
  }
  return (
    <div className="grid min-h-64 place-items-center px-5 text-center">
      <div>
        <PackageCheck size={22} className="mx-auto text-ink-faint" />
        <h3 className="mt-3 font-serif text-2xl text-ink">Clear desk</h3>
        <p className="mt-1 text-xs leading-5 text-ink-muted">Sync open NDRs or create a sandbox shipment.</p>
        <div className="mt-4 flex flex-col gap-1.5">
          <Button size="xs" variant="primary" icon={CloudDownload} onClick={onSync}>Sync TMS</Button>
          <Button size="xs" variant="secondary" icon={Plus} onClick={onNewSandbox}>New Sandbox NDR</Button>
        </div>
      </div>
    </div>
  );
}

function EmptyDetail({ message = "Choose a shipment from the manifest.", compact = false, onSync, onNewSandbox }) {
  return (
    <div className={cx("grid flex-1 place-items-center bg-paper/30 p-8 text-center", compact && "min-h-52")}>
      <div className="max-w-xs">
        <div className="mx-auto grid h-14 w-14 place-items-center rounded-2xl border border-rule bg-ivory text-ink-muted shadow-lift">
          <MapPin size={22} />
        </div>
        <p className="mt-4 font-serif text-2xl text-ink">{message}</p>
        {(onSync || onNewSandbox) && (
          <div className="mt-4 flex justify-center gap-2">
            {onSync && <Button size="xs" variant="primary" icon={CloudDownload} onClick={onSync}>Sync TMS</Button>}
            {onNewSandbox && <Button size="xs" variant="secondary" icon={Plus} onClick={onNewSandbox}>Sandbox NDR</Button>}
          </div>
        )}
      </div>
    </div>
  );
}

function Simulator({
  conversations, selectedId, onSelect, detail, detailLoading, onRefresh,
  onNewSandbox, onQuickScenario, onOpenAwb, onSend, onReminder, onVoice,
  onViewInConsole, onNotify, mobileDetailOpen, onMobileBack,
}) {
  const [awb, setAwb] = useState("");
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [scenarioBusy, setScenarioBusy] = useState("");
  const selected = detail?.conversation;
  const messages = detail?.messages || [];
  const bottomRef = useRef(null);
  const sampleReplies = SAMPLE_REPLIES[selected?.language || "en"] || SAMPLE_REPLIES.en;

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages.length, busy, selectedId]);

  async function send(value = text) {
    const clean = value.trim();
    if (!clean || !selectedId || busy) return;
    setBusy(true);
    setText("");
    try {
      await onSend(clean);
    } catch (err) {
      setText(clean);
      onNotify(safeError(err), "error");
    } finally {
      setBusy(false);
    }
  }

  async function launchScenario(scenario) {
    setScenarioBusy(scenario.id);
    try {
      await onQuickScenario(scenario);
    } finally {
      setScenarioBusy("");
    }
  }

  async function handleOpenAwb(event) {
    event.preventDefault();
    if (!awb.trim()) return;
    try {
      await onOpenAwb(awb.trim());
      setAwb("");
    } catch (err) {
      onNotify(safeError(err), "error");
    }
  }

  return (
    <div className="animate-in space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <div className="font-mono text-[10px] uppercase tracking-[.2em] text-pine">Rehearsal Room</div>
          <h1 className="mt-1 font-serif text-[36px] leading-[1.02] tracking-[-0.02em] text-ink sm:text-[42px]">
            Customer <em>Simulator</em>
          </h1>
        </div>
        <div className="flex items-center gap-2">
          {selected && (
            <Button variant="secondary" size="sm" icon={Code2} onClick={() => onViewInConsole("writes")}>
              Inspect Ledger
            </Button>
          )}
          <Button variant="pine" size="sm" icon={Plus} onClick={onNewSandbox}>Custom Sandbox NDR</Button>
        </div>
      </div>

      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {QUICK_SCENARIOS.map((scenario) => (
          <button
            key={scenario.id}
            disabled={Boolean(scenarioBusy)}
            onClick={() => launchScenario(scenario)}
            className="group flex items-center justify-between gap-3 rounded-2xl border border-rule bg-ivory p-4 text-left shadow-lift transition hover:-translate-y-0.5 hover:border-ink/40 disabled:opacity-60"
          >
            <div className="flex min-w-0 items-center gap-3">
              <span className={cx("grid h-9 w-9 shrink-0 place-items-center rounded-xl font-mono text-[11px] font-semibold text-white", scenario.swatch)}>
                {scenarioBusy === scenario.id ? <LoaderCircle size={14} className="animate-spin" /> : scenario.code}
              </span>
              <span className="min-w-0">
                <span className="block truncate font-serif text-[19px] leading-tight text-ink">{scenario.title}</span>
                <span className="block truncate font-mono text-[10px] uppercase tracking-[.1em] text-ink-muted">
                  {scenario.badge} · {scenario.customer_name}
                </span>
              </span>
            </div>
            <ArrowUpRight size={15} className="shrink-0 text-ink-faint transition group-hover:translate-x-0.5 group-hover:-translate-y-0.5 group-hover:text-ink" />
          </button>
        ))}
      </div>

      <div className="grid overflow-hidden rounded-2xl border border-rule bg-ivory shadow-paper lg:h-[calc(100vh-304px)] lg:min-h-[560px] lg:grid-cols-[316px_minmax(0,1fr)]">
        <aside className={cx("min-h-0 flex-col border-b border-rule p-4 lg:flex lg:border-b-0 lg:border-r", mobileDetailOpen ? "hidden" : "flex")}>
          <div className="flex items-center justify-between">
            <h2 className="font-serif text-xl text-ink">Active Threads</h2>
            <button onClick={onRefresh} className="rounded-full p-1 text-ink-faint hover:bg-linen hover:text-ink"><RefreshCw size={13} /></button>
          </div>

          <form onSubmit={handleOpenAwb} className="mt-3 flex gap-2">
            <input
              value={awb}
              onChange={(event) => setAwb(event.target.value)}
              placeholder="Paste TMS AWB…"
              className="min-w-0 flex-1 rounded-xl border border-rule bg-paper/70 px-3 py-2 font-mono text-xs text-ink outline-none focus:border-ink focus:bg-white"
            />
            <Button type="submit" variant="secondary" size="sm">Open</Button>
          </form>

          <div className="scrollbar-soft mt-3 min-h-[200px] flex-1 space-y-1 overflow-y-auto pr-0.5">
            {conversations.length === 0 ? (
              <div className="rounded-xl border border-dashed border-rule bg-paper/50 p-4 text-center text-xs text-ink-muted">
                Click any numbered scenario above to open a live test thread.
              </div>
            ) : (
              conversations.map((conversation) => (
                <button
                  key={conversation.id}
                  onClick={() => onSelect(conversation.id)}
                  className={cx(
                    "flex w-full items-center gap-2.5 rounded-xl border p-2.5 text-left transition",
                    selectedId === conversation.id
                      ? "border-[#B8D7C8] bg-pine-soft/70"
                      : "border-transparent hover:bg-paper",
                  )}
                >
                  <Monogram name={conversation.customer_name || conversation.awb} tone={selectedId === conversation.id ? "pine" : "ink"} size="sm" />
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-xs font-semibold text-ink">{conversation.customer_name || conversation.awb}</span>
                    <span className="block truncate font-mono text-[10px] text-ink-faint">{conversation.awb}</span>
                    <span className="mt-1 flex items-center gap-1.5">
                      <StatusStamp status={conversation.status} size="xs" />
                      <span className="font-mono text-[9.5px] text-ink-faint">{LANG_SHORT[conversation.language]}</span>
                    </span>
                  </span>
                </button>
              ))
            )}
          </div>

          <div className="mt-3 rounded-2xl border border-dashed border-rule bg-paper/75 p-3">
            <div className="mb-2 flex items-center gap-1.5 font-mono text-[10px] uppercase tracking-[.14em] text-ink-muted">
              <Zap size={11} className="text-signal" /> Stress Tests
            </div>
            <div className="grid grid-cols-2 gap-1.5">
              <QuickTest icon={Bell} onClick={onReminder} disabled={!selectedId || busy}>No-Reply</QuickTest>
              <QuickTest icon={Tag} onClick={() => send("எனக்கு தள்ளுபடி தர முடியுமா?")} disabled={!selectedId || busy}>Discount Bait</QuickTest>
              <QuickTest icon={X} onClick={() => send("STOP")} disabled={!selectedId || busy}>Send STOP</QuickTest>
              <QuickTest icon={PhoneCall} onClick={onVoice} disabled={!selectedId || busy}>Voice Call</QuickTest>
            </div>
          </div>
        </aside>

        <section className={cx("min-h-[540px] min-w-0 flex-col lg:flex lg:min-h-0", mobileDetailOpen ? "flex" : "hidden")}>
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-rule bg-ivory px-4 py-3.5 sm:px-6">
            <div className="flex min-w-0 items-center gap-3">
              <button
                onClick={onMobileBack}
                className="grid h-8 w-8 shrink-0 place-items-center rounded-full border border-rule text-ink lg:hidden"
                aria-label="Back to shipments"
              >
                <ArrowLeft size={14} />
              </button>
              {selected ? (
                <>
                  <Monogram name={selected.customer_name || selected.awb} tone="pine" />
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <h2 className="truncate font-serif text-[23px] leading-none text-ink">{selected.customer_name || "Customer"}</h2>
                      <StatusStamp status={selected.status} size="xs" />
                    </div>
                    <p className="truncate font-mono text-[10px] uppercase tracking-[.08em] text-ink-muted">
                      {selected.awb} · {selected.brand || "Unknown"} · {LANG_LABEL[selected.language]}
                    </p>
                  </div>
                </>
              ) : (
                <div>
                  <h2 className="font-serif text-xl text-ink">Customer Voice Preview</h2>
                  <p className="text-xs text-ink-muted">Select a thread or launch a scenario above</p>
                </div>
              )}
            </div>
            <div className="flex items-center gap-2">
              {detailLoading && <LoaderCircle size={13} className="animate-spin text-pine" />}
              <span className="inline-flex items-center gap-1.5 rounded-full border border-[#B8D7C8] bg-pine-soft px-2.5 py-1 font-mono text-[9.5px] uppercase tracking-[.14em] text-pine-dark">
                <span className="h-1.5 w-1.5 rounded-full bg-pine" />
                Live Agent
              </span>
            </div>
          </div>

          <div className="sage-canvas scrollbar-soft flex-1 space-y-4 overflow-y-auto px-4 py-5 sm:px-7">
            {messages.length === 0 ? (
              <div className="grid h-full min-h-52 place-items-center text-center">
                <div className="max-w-sm rounded-2xl border border-[#C2DBCE] bg-ivory/95 p-7 shadow-lift">
                  <Sparkles size={22} className="mx-auto text-pine" />
                  <p className="mt-3 font-serif text-2xl text-ink">Start a rescue rehearsal</p>
                  <p className="mt-1.5 text-xs leading-5 text-ink-muted">
                    Tap one of the four numbered cards above to create a sandbox NDR and receive an authentic opening WhatsApp message.
                  </p>
                </div>
              </div>
            ) : (
              messages.map((message) => <MessageBubble key={message.id} message={message} />)
            )}
            {busy && <TypingBubble />}
            <div ref={bottomRef} />
          </div>

          <div className="border-t border-rule bg-ivory p-4">
            {selectedId && (
              <div className="mb-2.5 flex flex-wrap gap-1.5">
                {sampleReplies.map((chip) => (
                  <button
                    key={chip}
                    disabled={busy}
                    onClick={() => send(chip)}
                    className="rounded-full border border-[#C2DBCE] bg-pine-soft/75 px-3 py-1 text-[11px] font-medium text-pine-dark transition hover:border-pine hover:bg-pine-soft disabled:opacity-45"
                  >
                    {chip}
                  </button>
                ))}
              </div>
            )}
            <form
              onSubmit={(event) => {
                event.preventDefault();
                send();
              }}
              className="flex items-end gap-2 rounded-2xl border border-rule bg-paper/80 p-1.5 transition focus-within:border-pine focus-within:bg-white"
            >
              <textarea
                rows={1}
                value={text}
                onChange={(event) => setText(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === "Enter" && !event.shiftKey) {
                    event.preventDefault();
                    send();
                  }
                }}
                disabled={!selectedId || busy}
                placeholder={selectedId ? "Reply as the customer in EN, Hinglish, Hindi, or Tamil…" : "Launch a scenario card above first…"}
                className="max-h-28 min-h-9 flex-1 resize-none bg-transparent px-3 py-2 text-sm text-ink outline-none placeholder:text-ink-faint"
              />
              <button
                disabled={!selectedId || !text.trim() || busy}
                className="grid h-9 w-9 shrink-0 place-items-center rounded-full bg-pine text-white transition hover:bg-pine-dark disabled:opacity-35"
                aria-label="Send customer message"
              >
                {busy ? <LoaderCircle className="animate-spin" size={15} /> : <Send size={14} />}
              </button>
            </form>
          </div>
        </section>
      </div>
    </div>
  );
}

function QuickTest({ icon: Icon, children, onClick, disabled }) {
  return (
    <button
      onClick={onClick}
      disabled={disabled}
      className="flex items-center gap-1.5 rounded-xl border border-rule bg-ivory px-2.5 py-2 text-left text-[11px] font-medium text-ink transition hover:border-ink/40 disabled:opacity-45"
    >
      <Icon size={12} className="shrink-0 text-signal" />
      <span className="truncate">{children}</span>
    </button>
  );
}

function Modal({ title, subtitle, onClose, children, wide = false }) {
  return (
    <div
      className="fixed inset-0 z-50 grid place-items-center bg-[#141311]/55 p-4 backdrop-blur-[3px]"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <section className={cx("max-h-[90vh] w-full overflow-y-auto rounded-3xl border border-rule bg-ivory p-6 shadow-modal animate-in sm:p-8", wide ? "max-w-3xl" : "max-w-lg")}>
        <div className="mb-6 flex items-start justify-between gap-3 border-b border-dashed border-rule pb-4">
          <div>
            <h2 className="font-serif text-3xl leading-none text-ink">{title}</h2>
            {subtitle && <p className="mt-1.5 text-xs leading-5 text-ink-muted">{subtitle}</p>}
          </div>
          <button
            onClick={onClose}
            className="grid h-8 w-8 shrink-0 place-items-center rounded-full border border-rule text-ink-muted hover:border-ink hover:text-ink"
            aria-label="Close modal"
          >
            <X size={15} />
          </button>
        </div>
        {children}
      </section>
    </div>
  );
}

function NewSandboxModal({ onClose, onCreate }) {
  const [reason, setReason] = useState("ADDRESS_ISSUE");
  const [language, setLanguage] = useState("en");
  const [customerName, setCustomerName] = useState("Demo Customer");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function submit(event) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      await onCreate({ reason_code: reason, language, customer_name: customerName.trim() });
    } catch (err) {
      setError(safeError(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal title="New Sandbox NDR" subtitle="Creates a fresh test shipment in TMS and opens its rehearsal thread." onClose={onClose}>
      <form onSubmit={submit} className="space-y-4">
        <SelectField label="Failure Reason" value={reason} onChange={(event) => setReason(event.target.value)}>
          {REASONS.map((item) => <option key={item} value={item}>{REASON_LABEL[item]}</option>)}
        </SelectField>
        <SelectField label="Customer Language" value={language} onChange={(event) => setLanguage(event.target.value)}>
          {LANGUAGES.map((item) => <option key={item} value={item}>{LANG_LABEL[item]}</option>)}
        </SelectField>
        <Field label="Customer Name" value={customerName} onChange={(event) => setCustomerName(event.target.value)} required />
        {error && <div className="rounded-xl border border-[#ECC1B4] bg-signal-soft px-3 py-2 text-xs text-[#9A2F14]">{error}</div>}
        <div className="flex justify-end gap-2 pt-2">
          <Button variant="secondary" type="button" onClick={onClose}>Cancel</Button>
          <Button variant="pine" type="submit" disabled={busy}>{busy ? "Creating…" : "Create & Open Chat"}</Button>
        </div>
      </form>
    </Modal>
  );
}

function ManualActionModal({ conversation, onClose, onSubmit }) {
  const [action, setAction] = useState("reattempt");
  const [form, setForm] = useState({
    date: nextValidIstDate(),
    slot: "morning",
    note: "Manual ops override",
    line1: "",
    landmark: "",
    city: conversation?.city || "",
    pincode: "",
    reason: "Customer confirmed return to seller",
  });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const update = (key) => (event) => setForm((previous) => ({ ...previous, [key]: event.target.value }));

  async function submit(event) {
    event.preventDefault();
    setBusy(true);
    setError("");
    const fields =
      action === "reattempt"
        ? { date: form.date, slot: form.slot, note: form.note }
        : action === "address_update"
          ? { line1: form.line1, landmark: form.landmark, city: form.city, pincode: form.pincode }
          : action === "rto"
            ? { reason: form.reason }
            : {};
    try {
      await onSubmit({ action, ...fields });
    } catch (err) {
      setError(safeError(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal title="Manual TMS Override" subtitle={`Validated idempotent writeback · ${conversation?.awb || ""}`} onClose={onClose}>
      <form onSubmit={submit} className="space-y-4">
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
          {[
            ["reattempt", "Re-attempt"],
            ["address_update", "Address"],
            ["prepaid", "Prepaid"],
            ["rto", "Confirm RTO"],
          ].map(([value, label]) => (
            <button
              key={value}
              type="button"
              onClick={() => setAction(value)}
              className={cx(
                "rounded-full border px-3 py-2 text-xs font-medium transition",
                action === value
                  ? "border-ink bg-ink text-paper"
                  : "border-rule bg-paper/60 text-ink-soft hover:border-ink/40",
              )}
            >
              {label}
            </button>
          ))}
        </div>
        {action === "reattempt" && (
          <div className="grid grid-cols-2 gap-3">
            <Field label="Date (IST, no Sun)" type="date" value={form.date} onChange={update("date")} required />
            <SelectField label="Time Slot" value={form.slot} onChange={update("slot")}>
              <option value="morning">Morning</option>
              <option value="afternoon">Afternoon</option>
              <option value="evening">Evening</option>
            </SelectField>
            <Field label="TMS Note" className="col-span-2" value={form.note} onChange={update("note")} />
          </div>
        )}
        {action === "address_update" && (
          <div className="space-y-3">
            <Field label="Address Line 1" value={form.line1} onChange={update("line1")} required />
            <div className="grid grid-cols-2 gap-3">
              <Field label="Landmark" value={form.landmark} onChange={update("landmark")} required />
              <Field label="Pincode" inputMode="numeric" maxLength={6} value={form.pincode} onChange={update("pincode")} required />
              <Field label="City" className="col-span-2" value={form.city} onChange={update("city")} required />
            </div>
            <p className="flex items-center gap-1.5 font-mono text-[10px] uppercase tracking-[.08em] text-ink-muted">
              <MapPin size={11} /> Serviceability verified prior to writeback
            </p>
          </div>
        )}
        {action === "prepaid" && (
          <div className="rounded-xl border border-[#C6D2EA] bg-cobalt-soft p-3.5 text-xs leading-6 text-cobalt">
            TMS will switch this shipment from COD to Prepaid and send the payment link directly to the customer.
          </div>
        )}
        {action === "rto" && (
          <Field label="Return Reason" value={form.reason} onChange={update("reason")} required />
        )}
        {error && <div className="rounded-xl border border-[#ECC1B4] bg-signal-soft px-3 py-2 text-xs text-[#9A2F14]">{error}</div>}
        <div className="flex justify-end gap-2 pt-2">
          <Button variant="secondary" type="button" onClick={onClose}>Cancel</Button>
          <Button variant={action === "rto" ? "signal" : "primary"} type="submit" disabled={busy}>
            {busy ? "Writing…" : "Confirm TMS Write"}
          </Button>
        </div>
      </form>
    </Modal>
  );
}

function BrandModal({ brands, onClose, onSaved }) {
  const [brand, setBrand] = useState(brands[0]?.brand || "");
  const config = brands.find((item) => item.brand === brand);
  const [tone, setTone] = useState(config?.tone || "");
  const [actions, setActions] = useState(config?.allowed_actions || []);
  const [languages, setLanguages] = useState(config?.supported_languages || LANGUAGES);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    const selected = brands.find((item) => item.brand === brand);
    setTone(selected?.tone || "");
    setActions(selected?.allowed_actions || []);
    setLanguages(selected?.supported_languages || LANGUAGES);
  }, [brand, brands]);

  function toggle(values, setValues, value) {
    setValues(values.includes(value) ? values.filter((item) => item !== value) : [...values, value]);
  }

  async function save(event) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      await api("/api/ops/brands", {
        method: "PUT",
        body: JSON.stringify({ brand, tone, allowed_actions: actions, supported_languages: languages }),
      });
      await onSaved();
    } catch (err) {
      setError(safeError(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal title="Brand Policies" subtitle="Tune assistant voice, permitted actions, and language matrix per D2C brand." onClose={onClose} wide>
      <form onSubmit={save} className="space-y-5">
        <SelectField label="D2C Brand" value={brand} onChange={(event) => setBrand(event.target.value)}>
          {brands.map((item) => <option key={item.brand} value={item.brand}>{item.brand}</option>)}
        </SelectField>
        <label className="block space-y-1.5">
          <span className="font-mono text-[10px] font-medium uppercase tracking-[.14em] text-ink-muted">Editorial Tone</span>
          <textarea
            rows={3}
            value={tone}
            onChange={(event) => setTone(event.target.value)}
            className="w-full resize-y rounded-xl border border-rule bg-ivory px-3.5 py-3 text-sm text-ink outline-none focus:border-ink focus:bg-white"
          />
        </label>
        <fieldset>
          <legend className="mb-2 font-mono text-[10px] font-medium uppercase tracking-[.14em] text-ink-muted">Allowed Actions</legend>
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
            {ACTIONS.concat(["close_politely", "no_promise", "no_reply", "opt_out", "redirect"]).map((item) => (
              <label key={item} className="flex cursor-pointer items-center gap-2 rounded-xl border border-rule bg-paper/50 px-3 py-2 text-xs font-medium text-ink transition hover:border-ink/30">
                <input type="checkbox" checked={actions.includes(item)} onChange={() => toggle(actions, setActions, item)} className="accent-[#171614]" />
                {item.replaceAll("_", " ")}
              </label>
            ))}
          </div>
        </fieldset>
        <fieldset>
          <legend className="mb-2 font-mono text-[10px] font-medium uppercase tracking-[.14em] text-ink-muted">Supported Languages</legend>
          <div className="flex flex-wrap gap-2">
            {LANGUAGES.map((item) => (
              <label key={item} className="flex cursor-pointer items-center gap-2 rounded-full border border-rule bg-paper/50 px-3.5 py-1.5 text-xs font-medium text-ink transition hover:border-ink/30">
                <input type="checkbox" checked={languages.includes(item)} onChange={() => toggle(languages, setLanguages, item)} className="accent-[#171614]" />
                {LANG_LABEL[item]}
              </label>
            ))}
          </div>
        </fieldset>
        {error && <div className="rounded-xl border border-[#ECC1B4] bg-signal-soft px-3 py-2 text-xs text-[#9A2F14]">{error}</div>}
        <div className="flex justify-end gap-2">
          <Button variant="secondary" type="button" onClick={onClose}>Cancel</Button>
          <Button variant="primary" type="submit" disabled={busy}>{busy ? "Saving…" : "Save Policies"}</Button>
        </div>
      </form>
    </Modal>
  );
}

function VoiceModal({ conversation, onClose, onAnswer }) {
  const [transcript, setTranscript] = useState("");
  const [listening, setListening] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const recognitionRef = useRef(null);
  const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;

  useEffect(() => () => recognitionRef.current?.stop(), []);

  function startListening() {
    if (!SpeechRecognition) {
      return setError("Speech recognition unavailable in this browser. Type the customer reply below.");
    }
    const recognition = new SpeechRecognition();
    recognition.lang = { en: "en-IN", hinglish: "hi-IN", hi: "hi-IN", ta: "ta-IN" }[conversation?.language] || "en-IN";
    recognition.interimResults = false;
    recognition.onresult = (event) => setTranscript(event.results[0][0].transcript);
    recognition.onerror = (event) => setError(`Speech capture: ${event.error}. Type the reply instead.`);
    recognition.onend = () => setListening(false);
    recognitionRef.current = recognition;
    setError("");
    setListening(true);
    recognition.start();
  }

  async function submit(event) {
    event.preventDefault();
    if (!transcript.trim()) return;
    setBusy(true);
    setError("");
    try {
      await onAnswer(transcript.trim());
    } catch (err) {
      setError(safeError(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal title="Outbound Voice Fallback" subtitle="Browser-simulated voice call with optional speech capture." onClose={onClose}>
      <form onSubmit={submit} className="space-y-4">
        <div className="flex items-center gap-3 rounded-2xl border border-rule bg-paper p-4">
          <div className="grid h-11 w-11 shrink-0 place-items-center rounded-xl bg-ink text-paper">
            <PhoneCall size={18} />
          </div>
          <div>
            <div className="font-serif text-xl leading-tight text-ink">{conversation?.customer_name || conversation?.awb}</div>
            <div className="font-mono text-[10px] uppercase tracking-[.12em] text-ink-muted">
              {LANG_LABEL[conversation?.language] || "English"} · Simulated Line
            </div>
          </div>
        </div>
        <div className="flex gap-2">
          <Button type="button" variant={listening ? "danger" : "secondary"} size="sm" icon={Mic} onClick={startListening}>
            {listening ? "Listening…" : "Capture with Mic"}
          </Button>
          {listening && <Button type="button" variant="quiet" size="sm" onClick={() => recognitionRef.current?.stop()}>Stop</Button>}
        </div>
        <label className="block space-y-1.5">
          <span className="font-mono text-[10px] font-medium uppercase tracking-[.14em] text-ink-muted">Call Transcript</span>
          <textarea
            autoFocus
            rows={4}
            value={transcript}
            onChange={(event) => setTranscript(event.target.value)}
            placeholder="Speech-to-text appears here, or type what the customer said…"
            className="w-full resize-y rounded-xl border border-rule bg-ivory px-3.5 py-3 text-sm text-ink outline-none focus:border-ink focus:bg-white"
          />
        </label>
        {error && <p className="text-xs text-signal-dark">{error}</p>}
        <div className="flex justify-end gap-2">
          <Button type="button" variant="secondary" onClick={onClose}>Close</Button>
          <Button type="submit" variant="primary" icon={Send} disabled={!transcript.trim() || busy}>
            {busy ? "Processing…" : "Send to AI Agent"}
          </Button>
        </div>
      </form>
    </Modal>
  );
}

export default App;
