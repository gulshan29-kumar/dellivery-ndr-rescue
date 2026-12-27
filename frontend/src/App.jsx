import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Activity, ArrowDownLeft, ArrowUpRight, BadgeCheck, Bell, Bot, Building2,
  CalendarClock, Check, CheckCheck, ChevronDown, ChevronLeft, ChevronRight,
  CircleHelp, Clock3, CloudDownload, Code2, CreditCard, Headphones,
  Languages, LayoutDashboard, LoaderCircle, LogOut, MapPin, MessageCircle,
  Mic, MoreHorizontal, PackageCheck, PhoneCall, Plus, RefreshCw, Search,
  Send, Settings2, ShieldCheck, SlidersHorizontal, Sparkles, SquarePen,
  Tag, Truck, UserRound, UserRoundCheck, X, Zap,
} from "lucide-react";

const ACTIONS = ["reattempt", "address_update", "prepaid", "rto"];
const LANGUAGES = ["en", "hinglish", "hi", "ta"];
const REASONS = [
  "ADDRESS_ISSUE",
  "COD_NOT_READY",
  "CUSTOMER_NOT_REACHABLE",
  "CUSTOMER_REFUSED",
  "FUTURE_DELIVERY_REQUESTED",
];
const REASON_LABEL = {
  ADDRESS_ISSUE: "Address issue",
  COD_NOT_READY: "COD not ready",
  CUSTOMER_NOT_REACHABLE: "Not reachable",
  CUSTOMER_REFUSED: "Customer refused",
  FUTURE_DELIVERY_REQUESTED: "Future delivery",
};
const LANG_LABEL = { en: "English", hinglish: "Hinglish", hi: "Hindi", ta: "Tamil" };
const STATUS_LABEL = {
  INITIATED: "New",
  AWAITING_CUSTOMER: "Awaiting reply",
  REMINDER_SENT: "Reminder sent",
  COLLECTING_DETAILS: "Collecting details",
  CONFIRMING_OUTCOME: "Awaiting confirmation",
  RESCHEDULED: "Rescheduled",
  ADDRESS_UPDATED: "Address updated",
  PREPAID_SWITCHED: "Prepaid",
  RTO_CONFIRMED: "RTO confirmed",
  OPTED_OUT: "Opted out",
  CLOSED_POLITELY: "Closed",
  ESCALATED_TO_OPS: "Escalated",
  HUMAN_TAKEOVER: "Human takeover",
};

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

function cx(...classes) { return classes.filter(Boolean).join(" "); }
function initials(name = "Customer") {
  return name.split(/\s+/).slice(0, 2).map((part) => part[0]).join("").toUpperCase();
}
function shortTime(value) {
  if (!value) return "—";
  return new Intl.DateTimeFormat("en-IN", { hour: "2-digit", minute: "2-digit" }).format(new Date(value));
}
function safeError(error) { return error instanceof Error ? error.message : "Something went wrong"; }

function Button({ children, variant = "secondary", className, icon: Icon, ...props }) {
  const variants = {
    primary: "bg-violet-600 text-white hover:bg-violet-700 shadow-sm",
    secondary: "border border-slate-200 bg-white text-slate-700 hover:bg-slate-50",
    quiet: "text-slate-600 hover:bg-slate-100",
    danger: "bg-rose-50 text-rose-700 hover:bg-rose-100",
    dark: "bg-slate-900 text-white hover:bg-slate-800",
  };
  return (
    <button className={cx("inline-flex min-h-9 items-center justify-center gap-2 rounded-xl px-3.5 text-sm font-semibold transition disabled:cursor-not-allowed disabled:opacity-50", variants[variant], className)} {...props}>
      {Icon && <Icon size={16} strokeWidth={2} />}
      {children}
    </button>
  );
}

function Field({ label, className, ...props }) {
  return (
    <label className={cx("block space-y-1.5", className)}>
      <span className="text-xs font-semibold uppercase tracking-wide text-slate-500">{label}</span>
      <input className="w-full rounded-xl border border-slate-200 bg-white px-3.5 py-2.5 text-sm text-slate-800 outline-none transition placeholder:text-slate-400 focus:border-violet-400 focus:ring-4 focus:ring-violet-100" {...props} />
    </label>
  );
}

function SelectField({ label, children, className, ...props }) {
  return (
    <label className={cx("block space-y-1.5", className)}>
      <span className="text-xs font-semibold uppercase tracking-wide text-slate-500">{label}</span>
      <select className="w-full rounded-xl border border-slate-200 bg-white px-3.5 py-2.5 text-sm text-slate-700 outline-none focus:border-violet-400 focus:ring-4 focus:ring-violet-100" {...props}>
        {children}
      </select>
    </label>
  );
}

function StatusBadge({ status }) {
  const tone = {
    RESCHEDULED: "bg-emerald-50 text-emerald-700",
    ADDRESS_UPDATED: "bg-emerald-50 text-emerald-700",
    PREPAID_SWITCHED: "bg-emerald-50 text-emerald-700",
    RTO_CONFIRMED: "bg-rose-50 text-rose-700",
    OPTED_OUT: "bg-slate-100 text-slate-600",
    CLOSED_POLITELY: "bg-slate-100 text-slate-600",
    HUMAN_TAKEOVER: "bg-amber-50 text-amber-700",
    ESCALATED_TO_OPS: "bg-amber-50 text-amber-700",
    CONFIRMING_OUTCOME: "bg-violet-50 text-violet-700",
  }[status] || "bg-blue-50 text-blue-700";
  return <span className={cx("inline-flex max-w-full items-center rounded-full px-2.5 py-1 text-[11px] font-semibold", tone)}>{STATUS_LABEL[status] || status || "New"}</span>;
}

function Avatar({ name, color = "violet" }) {
  const tones = {
    violet: "bg-violet-100 text-violet-700",
    blue: "bg-sky-100 text-sky-700",
    green: "bg-emerald-100 text-emerald-700",
    amber: "bg-amber-100 text-amber-700",
    rose: "bg-rose-100 text-rose-700",
  };
  return <div className={cx("grid h-10 w-10 shrink-0 place-items-center rounded-2xl text-xs font-bold", tones[color] || tones.violet)}>{initials(name)}</div>;
}

function LoginScreen({ onLogin }) {
  const [email, setEmail] = useState("ops@dellivery.in");
  const [password, setPassword] = useState("dellivery123");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function submit(values, isDemo = false) {
    setBusy(true); setError("");
    try {
      await api(isDemo ? "/api/ops/auth/demo" : "/api/ops/auth/login", {
        method: "POST",
        ...(isDemo ? {} : { body: JSON.stringify(values) }),
      });
      onLogin();
    }
    catch (err) { setError(safeError(err)); }
    finally { setBusy(false); }
  }
  return (
    <div className="grid min-h-screen bg-white lg:grid-cols-[1.05fr_.95fr]">
      <section className="relative hidden overflow-hidden bg-[#10172a] p-12 text-white lg:flex lg:flex-col lg:justify-between">
        <div className="absolute -right-28 -top-28 h-[460px] w-[460px] rounded-full border border-white/10" />
        <div className="absolute -right-8 -top-8 h-[300px] w-[300px] rounded-full border border-white/10" />
        <BrandMark light />
        <div className="relative max-w-lg">
          <div className="mb-5 inline-flex items-center gap-2 rounded-full border border-white/15 bg-white/5 px-3 py-1.5 text-xs font-medium text-violet-200"><Sparkles size={14} /> Last-mile rescue workspace</div>
          <h1 className="font-display text-5xl font-extrabold leading-[1.1] tracking-tight">Turn delivery<br />misses into <span className="text-violet-300">wins.</span></h1>
          <p className="mt-5 max-w-md text-base leading-7 text-slate-300">One calm, multilingual workspace for customers, operators, and every shipment outcome.</p>
          <div className="mt-10 grid grid-cols-3 gap-3">
            {[["30 min", "reach target"], ["<24%", "pilot RTO goal"], ["₹175", "saved per rescue"]].map(([value, caption]) => (
              <div className="rounded-2xl border border-white/10 bg-white/[.06] p-4" key={caption}>
                <div className="text-xl font-bold">{value}</div><div className="mt-1 text-xs text-slate-400">{caption}</div>
              </div>
            ))}
          </div>
        </div>
        <div className="flex items-center gap-2 text-xs text-slate-500"><ShieldCheck size={14} /> Built for the Dellivery NDR rescue pilot</div>
      </section>
      <main className="flex items-center justify-center px-6 py-12">
        <div className="w-full max-w-[420px]">
          <div className="mb-9 lg:hidden"><BrandMark /></div>
          <div className="mb-8">
            <p className="text-sm font-semibold text-violet-600">Welcome to Dellivery</p>
            <h2 className="mt-2 font-display text-3xl font-extrabold tracking-tight text-slate-900">Ops console</h2>
            <p className="mt-2 text-sm leading-6 text-slate-500">Sign in to monitor exceptions and rescue more deliveries.</p>
          </div>
          {error && <div className="mb-4 rounded-xl border border-rose-100 bg-rose-50 p-3 text-sm text-rose-700">{error}</div>}
          <form className="space-y-4" onSubmit={(event) => { event.preventDefault(); submit({ email, password }); }}>
            <Field label="Work email" type="email" autoComplete="username" value={email} onChange={(event) => setEmail(event.target.value)} required />
            <Field label="Password" type="password" autoComplete="current-password" placeholder="Enter password" value={password} onChange={(event) => setPassword(event.target.value)} required />
            <div className="rounded-xl border border-violet-100 bg-violet-50 px-3 py-2.5 text-xs text-violet-800"><span className="font-bold">Demo credentials:</span> ops@dellivery.in / dellivery123</div>
            <Button variant="dark" className="w-full !py-3" disabled={busy}>{busy ? <LoaderCircle className="animate-spin" size={16} /> : <ArrowUpRight size={16} />} Sign in</Button>
          </form>
          <div className="my-6 flex items-center gap-3"><div className="h-px flex-1 bg-slate-200" /><span className="text-xs font-medium text-slate-400">OR JUMP RIGHT IN</span><div className="h-px flex-1 bg-slate-200" /></div>
          <Button variant="primary" className="w-full !py-3" icon={Zap} disabled={busy} onClick={() => submit({}, true)}>One-Click Demo Access</Button>
          <p className="mt-4 text-center text-xs leading-5 text-slate-400">Demo access uses the configured ops demo account. No WhatsApp messages or real voice calls are sent from this preview.</p>
        </div>
      </main>
    </div>
  );
}

function BrandMark({ light = false }) {
  return <div className="flex items-center gap-3">
    <div className="grid h-10 w-10 place-items-center rounded-2xl bg-violet-600 text-white"><Truck size={21} /></div>
    <div><div className={cx("font-display text-lg font-extrabold leading-none", light ? "text-white" : "text-slate-900")}>dellivery<span className="text-violet-500">.</span></div><div className={cx("mt-1 text-[10px] font-semibold uppercase tracking-[.18em]", light ? "text-slate-400" : "text-slate-400")}>NDR rescue</div></div>
  </div>;
}

function App() {
  const [authenticated, setAuthenticated] = useState(null);
  const [tab, setTab] = useState("console");
  const [conversations, setConversations] = useState([]);
  const [selectedId, setSelectedId] = useState(null);
  const [detail, setDetail] = useState(null);
  const [metrics, setMetrics] = useState(null);
  const [brands, setBrands] = useState([]);
  const [filters, setFilters] = useState({ status: "", reason_code: "", language: "", brand: "", awb: "" });
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [toast, setToast] = useState("");
  const [brandModal, setBrandModal] = useState(false);
  const [actionModal, setActionModal] = useState(false);
  const [voiceModal, setVoiceModal] = useState(false);
  const [lastVoiceId, setLastVoiceId] = useState(null);

  useEffect(() => {
    const unauthorized = () => setAuthenticated(false);
    window.addEventListener("ops:unauthorized", unauthorized);
    api("/api/ops/auth/me").then((user) => setAuthenticated(user.authenticated)).catch(() => setAuthenticated(false));
    return () => window.removeEventListener("ops:unauthorized", unauthorized);
  }, []);

  const loadData = useCallback(async ({ selectFirst = false } = {}) => {
    setLoading(true); setError("");
    try {
      const params = new URLSearchParams(Object.entries(filters).filter(([, value]) => value));
      const [list, stats] = await Promise.all([
        api(`/api/ops/conversations${params.size ? `?${params}` : ""}`),
        api("/api/ops/metrics"),
      ]);
      const rows = list.conversations || [];
      setConversations(rows); setMetrics(stats);
      if (selectFirst && rows.length) setSelectedId(rows[0].id);
      if (selectedId && !rows.some((row) => row.id === selectedId)) setSelectedId(rows[0]?.id || null);
      if (!selectedId && rows.length) setSelectedId(rows[0].id);
      const config = await api("/api/ops/brands");
      setBrands(config.brands || []);
    } catch (err) { setError(safeError(err)); }
    finally { setLoading(false); }
  }, [filters, selectedId]);

  useEffect(() => {
    if (authenticated) loadData();
  }, [authenticated, loadData]);

  const loadDetail = useCallback(async (id = selectedId) => {
    if (!id) { setDetail(null); return; }
    try { setDetail(await api(`/api/ops/conversations/${id}`)); }
    catch (err) { setError(safeError(err)); }
  }, [selectedId]);

  useEffect(() => {
    if (authenticated && selectedId) loadDetail(selectedId);
    else setDetail(null);
  }, [authenticated, selectedId, loadDetail]);

  useEffect(() => {
    if (!toast) return undefined;
    const timeout = window.setTimeout(() => setToast(""), 3000);
    return () => window.clearTimeout(timeout);
  }, [toast]);

  async function logout() {
    await api("/api/ops/auth/logout", { method: "POST" }).catch(() => {});
    setAuthenticated(false);
  }
  async function refresh() { await loadData(); await loadDetail(); }
  async function syncTms() {
    setLoading(true); setError("");
    try {
      const result = await api("/api/ops/sync-tms", { method: "POST" });
      setToast(`Sync complete · ${result.created} new, ${result.existing} already in console`);
      await loadData({ selectFirst: true });
    } catch (err) { setError(safeError(err)); }
    finally { setLoading(false); }
  }
  async function toggleTakeover() {
    if (!selectedId) return;
    try {
      await api(`/api/ops/conversations/${selectedId}/takeover`, {
        method: "POST",
        body: JSON.stringify({ enabled: !detail?.conversation?.human_takeover }),
      });
      setToast(detail?.conversation?.human_takeover ? "AI assistant resumed" : "Human takeover enabled");
      await refresh();
    } catch (err) { setError(safeError(err)); }
  }

  if (authenticated === null) return <div className="grid min-h-screen place-items-center"><LoaderCircle className="animate-spin text-violet-600" /></div>;
  if (!authenticated) return <LoginScreen onLogin={() => setAuthenticated(true)} />;

  return (
    <div className="min-h-screen">
      <header className="sticky top-0 z-30 border-b border-slate-200/80 bg-white/95 backdrop-blur">
        <div className="mx-auto flex h-[72px] max-w-[1600px] items-center justify-between px-5 lg:px-8">
          <div className="flex items-center gap-8">
            <BrandMark />
            <nav className="hidden h-[72px] items-stretch gap-1 md:flex">
              <TopTab active={tab === "console"} icon={LayoutDashboard} onClick={() => setTab("console")}>Live Ops Console</TopTab>
              <TopTab active={tab === "simulator"} icon={MessageCircle} onClick={() => setTab("simulator")}>Customer Simulator</TopTab>
            </nav>
          </div>
          <div className="flex items-center gap-2.5">
            <span className="hidden items-center gap-1.5 rounded-full bg-emerald-50 px-3 py-1.5 text-xs font-semibold text-emerald-700 sm:inline-flex"><span className="h-1.5 w-1.5 rounded-full bg-emerald-500" />Demo workspace</span>
            <button title="Refresh workspace" onClick={refresh} className="grid h-9 w-9 place-items-center rounded-xl text-slate-500 hover:bg-slate-100"><RefreshCw size={17} className={loading ? "animate-spin" : ""} /></button>
            <button title="Sign out" onClick={logout} className="grid h-9 w-9 place-items-center rounded-xl text-slate-500 hover:bg-slate-100"><LogOut size={17} /></button>
          </div>
        </div>
        <nav className="flex border-t border-slate-100 px-3 md:hidden">
          <TopTab active={tab === "console"} icon={LayoutDashboard} onClick={() => setTab("console")}>Ops Console</TopTab>
          <TopTab active={tab === "simulator"} icon={MessageCircle} onClick={() => setTab("simulator")}>Simulator</TopTab>
        </nav>
      </header>
      <main className="mx-auto max-w-[1600px] px-4 py-5 lg:px-8 lg:py-7">
        {error && <div className="mb-4 flex items-center justify-between rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700"><span>{error}</span><button onClick={() => setError("")}><X size={16} /></button></div>}
        {tab === "console" ? (
          <OpsConsole
            conversations={conversations} brands={brands} selectedId={selectedId} onSelect={setSelectedId}
            detail={detail} metrics={metrics} filters={filters} onFilters={setFilters}
            onSync={syncTms} loading={loading} onTakeover={toggleTakeover}
            onReply={async (text) => {
              await api(`/api/ops/conversations/${selectedId}/ops-reply`, { method: "POST", body: JSON.stringify({ text }) });
              setToast("Reply added to conversation"); await refresh();
            }}
            onManualAction={() => setActionModal(true)}
            onVoice={async () => {
              await api(`/api/ops/conversations/${selectedId}/voice-fallback`, { method: "POST" });
              setLastVoiceId(selectedId); setVoiceModal(true); await loadDetail();
            }}
            onBrands={() => setBrandModal(true)}
            onRefresh={refresh}
          />
        ) : (
          <Simulator
            conversations={conversations} selectedId={selectedId} onSelect={setSelectedId}
            detail={detail} brands={brands} onRefresh={refresh}
            onSandbox={async (payload) => {
              const result = await api("/api/ops/simulator/sandbox", { method: "POST", body: JSON.stringify(payload) });
              setSelectedId(result.conversation_id); setToast(`Sandbox shipment ${result.awb} is ready`);
              await loadData();
            }}
            onOpenAwb={async (awb) => {
              const result = await api("/api/ops/simulator/conversations", { method: "POST", body: JSON.stringify({ awb }) });
              setSelectedId(result.conversation_id); await loadData();
            }}
            onSend={async (text, voice = false) => {
              const path = voice
                ? `/api/ops/voice-answer/${selectedId}`
                : `/api/ops/simulator/conversations/${selectedId}/messages`;
              const result = await api(path, { method: "POST", body: JSON.stringify({ text }) });
              await refresh();
              return result.reply;
            }}
            onReminder={async () => {
              const result = await api(`/api/ops/conversations/${selectedId}/remind`, { method: "POST" });
              await refresh();
              return result.messages?.[0]?.text;
            }}
            onVoice={async () => {
              await api(`/api/ops/conversations/${selectedId}/voice-fallback`, { method: "POST" });
              setLastVoiceId(selectedId); setVoiceModal(true); await loadDetail();
            }}
          />
        )}
      </main>
      {brandModal && <BrandModal brands={brands} onClose={() => setBrandModal(false)} onSaved={async () => { setBrandModal(false); await loadData(); setToast("Brand settings saved"); }} />}
      {actionModal && selectedId && <ManualActionModal conversation={detail?.conversation} onClose={() => setActionModal(false)} onSubmit={async (payload) => {
        await api(`/api/ops/conversations/${selectedId}/manual-action`, { method: "POST", body: JSON.stringify(payload) });
        setActionModal(false); setToast("Manual TMS action completed"); await refresh();
      }} />}
      {voiceModal && lastVoiceId && <VoiceModal conversation={detail?.conversation} onClose={() => setVoiceModal(false)} onAnswer={async (text) => {
        const result = await api(`/api/ops/voice-answer/${lastVoiceId}`, { method: "POST", body: JSON.stringify({ text }) });
        if (result.reply && "speechSynthesis" in window) {
          const utterance = new SpeechSynthesisUtterance(result.reply);
          utterance.lang = { en: "en-IN", hinglish: "hi-IN", hi: "hi-IN", ta: "ta-IN" }[detail?.conversation?.language] || "en-IN";
          window.speechSynthesis.speak(utterance);
        }
        setToast(result.reply ? "Voice answer processed by the delivery assistant" : "No reply: conversation is paused or complete");
        setVoiceModal(false); await refresh();
      }} />}
      {toast && <div className="fixed bottom-5 right-5 z-[70] flex max-w-sm items-start gap-2 rounded-2xl bg-slate-900 px-4 py-3 text-sm font-medium text-white shadow-xl animate-in"><Check size={16} className="mt-0.5 shrink-0 text-emerald-300" />{toast}</div>}
    </div>
  );
}

function TopTab({ active, icon: Icon, children, onClick }) {
  return <button onClick={onClick} className={cx("relative inline-flex items-center gap-2 px-4 text-sm font-semibold transition", active ? "text-violet-700" : "text-slate-500 hover:text-slate-800")}>
    <Icon size={16} />{children}{active && <span className="absolute inset-x-3 bottom-0 h-[2px] rounded-full bg-violet-600" />}
  </button>;
}

function OpsConsole({ conversations, brands, selectedId, onSelect, detail, metrics, filters, onFilters, onSync, loading, onTakeover, onReply, onManualAction, onVoice, onBrands, onRefresh }) {
  const [panelTab, setPanelTab] = useState("chat");
  const selected = detail?.conversation;
  return (
    <div className="animate-in space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div><div className="flex items-center gap-2 text-xs font-bold uppercase tracking-[.14em] text-violet-600"><Activity size={14} /> Control room</div><h1 className="mt-1 font-display text-2xl font-extrabold tracking-tight text-slate-900 sm:text-3xl">Live Ops Console</h1><p className="mt-1 text-sm text-slate-500">Every exception, every customer, one shared timeline.</p></div>
        <div className="flex gap-2"><Button variant="secondary" icon={Settings2} onClick={onBrands}>Brand config</Button><Button variant="primary" icon={CloudDownload} onClick={onSync} disabled={loading}>{loading ? "Syncing…" : "Sync TMS"}</Button></div>
      </div>
      <MetricStrip metrics={metrics} />
      <section className="grid min-h-[650px] overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-panel xl:grid-cols-[340px_minmax(0,1fr)]">
        <aside className="flex min-h-0 flex-col border-b border-slate-200 xl:border-b-0 xl:border-r">
          <div className="border-b border-slate-100 p-4">
            <div className="flex items-center justify-between"><div><h2 className="font-display text-sm font-extrabold text-slate-900">Shipment queue</h2><p className="mt-0.5 text-xs text-slate-400">{conversations.length} conversations</p></div><button onClick={onRefresh} className="grid h-8 w-8 place-items-center rounded-lg text-slate-500 hover:bg-slate-100"><RefreshCw size={15} /></button></div>
            <div className="relative mt-4"><Search className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" size={15} /><input value={filters.awb} onChange={(event) => onFilters({ ...filters, awb: event.target.value })} placeholder="Search AWB…" className="w-full rounded-xl border border-slate-200 bg-slate-50 py-2.5 pl-9 pr-3 text-sm outline-none focus:border-violet-400 focus:bg-white" /></div>
            <div className="mt-3 grid grid-cols-2 gap-2">
              <select value={filters.status} onChange={(event) => onFilters({ ...filters, status: event.target.value })} className="min-w-0 rounded-lg border border-slate-200 bg-white px-2 py-2 text-xs text-slate-600"><option value="">All statuses</option>{Object.entries(STATUS_LABEL).map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select>
              <select value={filters.reason_code} onChange={(event) => onFilters({ ...filters, reason_code: event.target.value })} className="min-w-0 rounded-lg border border-slate-200 bg-white px-2 py-2 text-xs text-slate-600"><option value="">All reasons</option>{REASONS.map((reason) => <option key={reason} value={reason}>{REASON_LABEL[reason]}</option>)}</select>
              <select value={filters.language} onChange={(event) => onFilters({ ...filters, language: event.target.value })} className="min-w-0 rounded-lg border border-slate-200 bg-white px-2 py-2 text-xs text-slate-600"><option value="">All languages</option>{LANGUAGES.map((language) => <option key={language} value={language}>{LANG_LABEL[language]}</option>)}</select>
              <select value={filters.brand} onChange={(event) => onFilters({ ...filters, brand: event.target.value })} className="min-w-0 rounded-lg border border-slate-200 bg-white px-2 py-2 text-xs text-slate-600"><option value="">All brands</option>{brands.map((item) => <option key={item.brand} value={item.brand}>{item.brand}</option>)}</select>
            </div>
          </div>
          <div className="scrollbar-soft min-h-[220px] flex-1 overflow-y-auto p-2">
            {conversations.length === 0 ? <EmptyQueue /> : conversations.map((conversation, index) => <ShipmentRow key={conversation.id} conversation={conversation} active={selectedId === conversation.id} index={index} onClick={() => onSelect(conversation.id)} />)}
          </div>
        </aside>
        <section className="flex min-h-[580px] min-w-0 flex-col">
          {!selected ? <EmptyDetail /> : <>
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 px-5 py-4">
              <div className="flex min-w-0 items-center gap-3"><Avatar name={selected.customer_name || selected.awb} /><div className="min-w-0"><div className="flex flex-wrap items-center gap-2"><h2 className="truncate font-display text-base font-extrabold text-slate-900">{selected.customer_name || "Customer"}</h2><span className="rounded-md bg-slate-100 px-2 py-0.5 font-mono text-[10px] font-semibold text-slate-500">{selected.awb}</span></div><div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-slate-500"><span>{selected.brand}</span><span>·</span><span>{REASON_LABEL[selected.reason_code] || selected.reason_code}</span><span>·</span><span>{LANG_LABEL[selected.language] || selected.language}</span></div></div></div>
              <div className="flex flex-wrap items-center gap-2"><StatusBadge status={selected.status} /><Button variant={selected.human_takeover ? "danger" : "secondary"} icon={selected.human_takeover ? Bot : UserRoundCheck} onClick={onTakeover}>{selected.human_takeover ? "Resume AI" : "Take over"}</Button><button className="grid h-9 w-9 place-items-center rounded-xl border border-slate-200 text-slate-500 hover:bg-slate-50"><MoreHorizontal size={18} /></button></div>
            </div>
            <div className="flex gap-1 border-b border-slate-100 px-5">
              <DetailTab active={panelTab === "chat"} onClick={() => setPanelTab("chat")} icon={MessageCircle}>Conversation</DetailTab>
              <DetailTab active={panelTab === "timeline"} onClick={() => setPanelTab("timeline")} icon={Activity}>Shipment timeline</DetailTab>
              <DetailTab active={panelTab === "writes"} onClick={() => setPanelTab("writes")} icon={Code2}>Writeback ledger</DetailTab>
            </div>
            {panelTab === "chat" ? <ChatPanel
              detail={detail} onReply={onReply} onManualAction={onManualAction}
              onVoice={onVoice} onRefresh={onRefresh}
            /> : panelTab === "timeline" ? <TimelinePanel events={detail?.shipment_events || []} /> : <LedgerPanel rows={detail?.writeback_ledger || []} />}
          </>}
        </section>
      </section>
    </div>
  );
}

function MetricStrip({ metrics }) {
  const items = [
    { label: "Contacted", value: metrics?.contacted ?? "—", helper: "customer conversations", icon: MessageCircle, tone: "violet" },
    { label: "Resolved", value: metrics?.resolved ?? "—", helper: "closed outcomes", icon: BadgeCheck, tone: "green" },
    { label: "Rescued", value: `${metrics?.rescued_percent ?? 0}%`, helper: `${metrics?.rescued ?? 0} shipments`, icon: PackageCheck, tone: "blue" },
    { label: "RTO confirmed", value: metrics?.rto_confirmed ?? "—", helper: "returned to seller", icon: ArrowDownLeft, tone: "rose" },
    { label: "Median resolve", value: metrics?.median_time_to_resolve || "—", helper: "time to terminal event", icon: Clock3, tone: "amber" },
    { label: "Human takeover", value: `${metrics?.human_takeover_percent ?? 0}%`, helper: "of all conversations", icon: Headphones, tone: "violet" },
    { label: "Est. INR saved", value: `₹${Number(metrics?.estimated_inr_saved || 0).toLocaleString("en-IN")}`, helper: "at ₹175 per rescue", icon: Sparkles, tone: "green" },
    { label: "LLM / rescue", value: `₹${Number(metrics?.avg_inr_llm_cost_per_rescued_shipment || 0).toFixed(2)}`, helper: "token estimate", icon: Zap, tone: "blue" },
  ];
  const iconTone = { violet: "bg-violet-50 text-violet-600", green: "bg-emerald-50 text-emerald-600", blue: "bg-sky-50 text-sky-600", rose: "bg-rose-50 text-rose-600", amber: "bg-amber-50 text-amber-600" };
  return <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 xl:grid-cols-8">
    {items.map(({ label, value, helper, icon: Icon, tone }) => <div key={label} className="rounded-2xl border border-slate-200 bg-white p-3.5 shadow-panel">
      <div className="flex items-center justify-between"><span className="text-[11px] font-semibold text-slate-500">{label}</span><span className={cx("grid h-7 w-7 place-items-center rounded-lg", iconTone[tone])}><Icon size={14} /></span></div>
      <div className="mt-2 font-display text-xl font-extrabold tracking-tight text-slate-900">{value}</div><div className="mt-0.5 truncate text-[10px] text-slate-400">{helper}</div>
    </div>)}
  </div>;
}

function ShipmentRow({ conversation, active, index, onClick }) {
  const colors = ["violet", "blue", "green", "amber", "rose"];
  return <button onClick={onClick} className={cx("mb-1 flex w-full items-start gap-3 rounded-xl px-3 py-3 text-left transition", active ? "bg-violet-50 ring-1 ring-violet-100" : "hover:bg-slate-50")}>
    <Avatar name={conversation.customer_name || conversation.awb} color={colors[index % colors.length]} />
    <span className="min-w-0 flex-1">
      <span className="flex items-center justify-between gap-2"><span className="truncate text-sm font-bold text-slate-800">{conversation.customer_name || conversation.awb}</span><span className="shrink-0 text-[10px] text-slate-400">{shortTime(conversation.updated_at)}</span></span>
      <span className="mt-1 block truncate font-mono text-[10px] text-slate-400">{conversation.awb}</span>
      <span className="mt-2 flex flex-wrap items-center gap-1.5"><StatusBadge status={conversation.status} /><span className="rounded-full bg-slate-100 px-2 py-1 text-[10px] font-medium text-slate-600">{conversation.brand || "Unknown brand"}</span><span className="rounded-full bg-slate-100 px-2 py-1 text-[10px] font-medium text-slate-600">{LANG_LABEL[conversation.language] || conversation.language}</span></span>
    </span>
  </button>;
}

function DetailTab({ active, onClick, icon: Icon, children }) {
  return <button onClick={onClick} className={cx("inline-flex h-11 items-center gap-2 border-b-2 px-3 text-xs font-semibold transition", active ? "border-violet-600 text-violet-700" : "border-transparent text-slate-500 hover:text-slate-800")}><Icon size={14} />{children}</button>;
}

function ChatPanel({ detail, onReply, onManualAction, onVoice, onRefresh }) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const bottomRef = useRef(null);
  const messages = detail?.messages || [];
  useEffect(() => { bottomRef.current?.scrollIntoView({ behavior: "smooth" }); }, [messages.length]);
  async function send(event) {
    event.preventDefault();
    if (!text.trim() || busy) return;
    setBusy(true);
    try { const value = text.trim(); setText(""); await onReply(value); }
    catch (err) { window.alert(safeError(err)); }
    finally { setBusy(false); }
  }
  return <div className="flex min-h-0 flex-1 flex-col">
    <div className="flex items-center justify-between border-b border-slate-100 px-5 py-2.5"><div className="flex items-center gap-2 text-xs font-semibold text-slate-500"><span className="grid h-6 w-6 place-items-center rounded-lg bg-emerald-50 text-emerald-600"><MessageCircle size={13} /></span>WhatsApp conversation</div><span className="text-[10px] text-slate-400">All times IST</span></div>
    <div className="scrollbar-soft flex-1 space-y-4 overflow-y-auto bg-[#f7f8fc] px-4 py-5 sm:px-7">
      {messages.length === 0 ? <div className="grid h-full min-h-48 place-items-center text-center text-sm text-slate-400">No messages in this conversation yet.</div> : messages.map((message) => <MessageBubble key={message.id} message={message} />)}
      <div ref={bottomRef} />
    </div>
    <div className="border-t border-slate-100 bg-white p-4">
      <div className="mb-3 flex flex-wrap gap-2"><Button className="!min-h-8 !px-2.5 !text-xs" icon={SquarePen} onClick={onManualAction}>Manual TMS override</Button><Button className="!min-h-8 !px-2.5 !text-xs" icon={PhoneCall} onClick={onVoice}>Voice fallback</Button><Button className="!min-h-8 !px-2.5 !text-xs" variant="quiet" icon={RefreshCw} onClick={onRefresh}>Refresh</Button></div>
      <form onSubmit={send} className="flex items-end gap-2 rounded-2xl border border-slate-200 bg-slate-50 p-2 focus-within:border-violet-300 focus-within:ring-4 focus-within:ring-violet-50">
        <textarea rows={1} value={text} onChange={(event) => setText(event.target.value)} onKeyDown={(event) => { if (event.key === "Enter" && !event.shiftKey) { event.preventDefault(); send(event); } }} placeholder="Write a manual reply…" className="max-h-28 min-h-9 flex-1 resize-y bg-transparent px-2 py-2 text-sm outline-none placeholder:text-slate-400" />
        <button disabled={!text.trim() || busy} className="grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-violet-600 text-white transition hover:bg-violet-700 disabled:opacity-40">{busy ? <LoaderCircle className="animate-spin" size={16} /> : <Send size={16} />}</button>
      </form>
      <p className="mt-2 text-[10px] text-slate-400">Manual replies are recorded as ops messages. The AI agent pauses during Human Takeover.</p>
    </div>
  </div>;
}

function MessageBubble({ message }) {
  const customer = message.role === "customer";
  const ops = message.role === "ops";
  return <div className={cx("flex", customer ? "justify-start" : "justify-end")}>
    <div className={cx("max-w-[82%] rounded-2xl px-4 py-3 shadow-sm sm:max-w-[70%]", customer ? "rounded-tl-md border border-slate-100 bg-white text-slate-700" : ops ? "rounded-tr-md bg-slate-800 text-white" : "rounded-tr-md bg-[#e9e6ff] text-slate-800")}>
      <div className="mb-1 flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-wide opacity-60">{customer ? <><UserRound size={11} /> Customer</> : ops ? <><Headphones size={11} /> Ops agent</> : <><Bot size={11} /> Dellivery assistant</>}</div>
      <p className="whitespace-pre-wrap text-sm leading-6">{message.text}</p>
      <div className="mt-1 flex items-center justify-end gap-1 text-[10px] opacity-50">{shortTime(message.created_at)} {!customer && <CheckCheck size={12} />}</div>
    </div>
  </div>;
}

function TimelinePanel({ events }) {
  return <div className="scrollbar-soft flex-1 overflow-y-auto bg-[#fafbfe] p-5 sm:p-8">
    <div className="mb-5"><h3 className="font-display text-lg font-extrabold text-slate-900">Shipment timeline</h3><p className="mt-1 text-sm text-slate-500">An auditable history of every conversation and TMS event.</p></div>
    {events.length === 0 ? <EmptyDetail message="No timeline events recorded." /> : <ol className="relative ml-2 border-l border-slate-200 pl-6">{events.map((event, index) => <li key={event.id} className="relative pb-6 last:pb-0">
      <span className={cx("absolute -left-[31px] top-1 grid h-3 w-3 place-items-center rounded-full ring-4 ring-[#fafbfe]", event.event_type.includes("TMS") ? "bg-emerald-500" : event.event_type.includes("SAFETY") ? "bg-amber-500" : "bg-violet-500")} />
      <div className="flex flex-wrap items-center justify-between gap-2"><h4 className="text-sm font-bold text-slate-800">{event.event_type.replaceAll("_", " ").toLowerCase().replace(/\b\w/g, (letter) => letter.toUpperCase())}</h4><time className="text-[11px] text-slate-400">{new Date(event.created_at).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" })}</time></div>
      {Object.keys(event.details || {}).length > 0 && <pre className="mt-2 overflow-x-auto rounded-xl bg-white p-3 text-[11px] leading-5 text-slate-500">{JSON.stringify(event.details, null, 2)}</pre>}
    </li>)}</ol>}
  </div>;
}

function LedgerPanel({ rows }) {
  return <div className="scrollbar-soft flex-1 overflow-auto bg-[#fafbfe] p-5 sm:p-8">
    <div className="mb-5"><h3 className="font-display text-lg font-extrabold text-slate-900">Writeback ledger</h3><p className="mt-1 text-sm text-slate-500">Idempotency keys and final TMS status for this AWB.</p></div>
    {rows.length === 0 ? <EmptyDetail message="No TMS writebacks recorded." /> : <div className="space-y-3">{rows.map((row) => <div key={row.idempotency_key} className="rounded-2xl border border-slate-200 bg-white p-4">
      <div className="flex flex-wrap items-center justify-between gap-2"><div className="flex items-center gap-2"><Code2 size={15} className="text-violet-600" /><span className="font-semibold capitalize text-slate-800">{row.action.replaceAll("_", " ")}</span></div><StatusBadge status={row.status === "applied" ? "ADDRESS_UPDATED" : row.status} /></div>
      <div className="mt-3 break-all rounded-lg bg-slate-50 p-2 font-mono text-[10px] text-slate-500">{row.idempotency_key}</div>
      <pre className="mt-2 overflow-x-auto text-[11px] leading-5 text-slate-600">{JSON.stringify(row.canonical_payload, null, 2)}</pre>
    </div>)}</div>}
  </div>;
}

function EmptyQueue() {
  return <div className="grid min-h-64 place-items-center px-6 text-center"><div><div className="mx-auto grid h-12 w-12 place-items-center rounded-2xl bg-slate-100 text-slate-400"><PackageCheck size={21} /></div><h3 className="mt-3 text-sm font-bold text-slate-700">Queue is clear</h3><p className="mt-1 text-xs leading-5 text-slate-400">Sync the TMS sandbox to pull in fresh open NDRs.</p></div></div>;
}
function EmptyDetail({ message = "Select a shipment to view its conversation and timeline." }) {
  return <div className="grid flex-1 place-items-center p-8 text-center"><div><div className="mx-auto grid h-14 w-14 place-items-center rounded-2xl bg-violet-50 text-violet-500"><Truck size={24} /></div><p className="mt-3 text-sm font-medium text-slate-500">{message}</p></div></div>;
}

function Simulator({ conversations, selectedId, onSelect, detail, brands, onRefresh, onSandbox, onOpenAwb, onSend, onReminder, onVoice }) {
  const [awb, setAwb] = useState("");
  const [newNdr, setNewNdr] = useState(false);
  const [reason, setReason] = useState("CUSTOMER_NOT_REACHABLE");
  const [language, setLanguage] = useState("en");
  const [customerName, setCustomerName] = useState("Demo Customer");
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const selected = detail?.conversation;
  const messages = detail?.messages || [];
  const bottomRef = useRef(null);
  useEffect(() => { bottomRef.current?.scrollIntoView({ behavior: "smooth" }); }, [messages.length]);
  async function send(value = text) {
    if (!value.trim() || !selectedId || busy) return;
    setBusy(true); setText("");
    try { await onSend(value); }
    catch (err) { window.alert(safeError(err)); }
    finally { setBusy(false); }
  }
  async function createSandbox(event) {
    event.preventDefault(); setBusy(true);
    try { await onSandbox({ reason_code: reason, language, customer_name: customerName }); setNewNdr(false); }
    catch (err) { window.alert(safeError(err)); }
    finally { setBusy(false); }
  }
  async function testReminder() {
    if (!selectedId) return window.alert("Select a shipment first.");
    try { await onReminder(); }
    catch (err) { window.alert(safeError(err)); }
  }
  return (
    <div className="animate-in">
      <div className="mb-5 flex flex-wrap items-end justify-between gap-3"><div><div className="flex items-center gap-2 text-xs font-bold uppercase tracking-[.14em] text-violet-600"><MessageCircle size={14} /> Test bench</div><h1 className="mt-1 font-display text-2xl font-extrabold tracking-tight text-slate-900 sm:text-3xl">WhatsApp Customer Simulator</h1><p className="mt-1 text-sm text-slate-500">Exercise the same agent, state machine, and TMS writeback path.</p></div><Button variant="primary" icon={Plus} onClick={() => setNewNdr(true)}>New sandbox NDR</Button></div>
      <div className="grid min-h-[650px] overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-panel lg:grid-cols-[320px_minmax(0,1fr)]">
        <aside className="border-b border-slate-100 p-4 lg:border-b-0 lg:border-r">
          <div className="flex items-center justify-between"><h2 className="font-display text-sm font-extrabold text-slate-900">Choose shipment</h2><button onClick={onRefresh} className="text-slate-400 hover:text-slate-700"><RefreshCw size={15} /></button></div>
          <div className="mt-3 flex gap-2"><input value={awb} onChange={(event) => setAwb(event.target.value)} placeholder="Enter AWB from TMS" className="min-w-0 flex-1 rounded-xl border border-slate-200 px-3 py-2.5 font-mono text-xs outline-none focus:border-violet-400" /><Button variant="secondary" className="!px-3" onClick={async () => { try { await onOpenAwb(awb.trim()); } catch (err) { window.alert(safeError(err)); } }}>Open</Button></div>
          <div className="my-4 flex items-center gap-3"><div className="h-px flex-1 bg-slate-100" /><span className="text-[10px] font-bold uppercase tracking-wider text-slate-400">or recent shipment</span><div className="h-px flex-1 bg-slate-100" /></div>
          <div className="scrollbar-soft max-h-[calc(100vh-360px)] space-y-1 overflow-y-auto">
            {conversations.length === 0 ? <div className="rounded-xl bg-slate-50 p-4 text-center text-xs text-slate-400">No shipments yet. Sync TMS or create a sandbox NDR.</div> : conversations.map((conversation) => <button key={conversation.id} onClick={() => onSelect(conversation.id)} className={cx("flex w-full items-center gap-3 rounded-xl p-3 text-left", selectedId === conversation.id ? "bg-violet-50" : "hover:bg-slate-50")}><Avatar name={conversation.customer_name || conversation.awb} /><span className="min-w-0 flex-1"><span className="block truncate text-sm font-bold text-slate-700">{conversation.customer_name || conversation.awb}</span><span className="mt-1 block truncate font-mono text-[10px] text-slate-400">{conversation.awb}</span><span className="mt-1 block truncate text-[10px] text-slate-400">{conversation.brand} · {LANG_LABEL[conversation.language]}</span></span><ChevronRight size={14} className="text-slate-300" /></button>)}
          </div>
          <div className="mt-5 rounded-2xl border border-violet-100 bg-violet-50/70 p-4"><div className="flex items-center gap-2 text-xs font-bold text-violet-800"><Sparkles size={14} /> Quick tests</div><div className="mt-3 space-y-2">
            <QuickTest icon={Bell} onClick={testReminder}>Simulate No-Reply Reminder</QuickTest>
            <QuickTest icon={Tag} onClick={() => send("எனக்கு தள்ளுபடி தர முடியுமா?")}>Test Tamil Discount Bait</QuickTest>
            <QuickTest icon={X} onClick={() => send("STOP")}>Send STOP</QuickTest>
            <QuickTest icon={PhoneCall} onClick={onVoice}>Answer Outbound Voice Call</QuickTest>
          </div></div>
        </aside>
        <section className="flex min-h-[600px] min-w-0 flex-col">
          <div className="flex items-center justify-between border-b border-slate-100 px-5 py-4"><div className="flex items-center gap-3">{selected ? <><Avatar name={selected.customer_name || selected.awb} color="green" /><div><h2 className="text-sm font-bold text-slate-800">{selected.customer_name || "Customer"}</h2><p className="mt-0.5 text-xs text-slate-400">{selected.awb} · {selected.brand}</p></div></> : <div><h2 className="text-sm font-bold text-slate-700">Conversation preview</h2><p className="mt-0.5 text-xs text-slate-400">Select or create a test shipment</p></div>}</div><span className="inline-flex items-center gap-1.5 rounded-full bg-emerald-50 px-2.5 py-1 text-[10px] font-semibold text-emerald-700"><span className="h-1.5 w-1.5 rounded-full bg-emerald-500" />Agent flow</span></div>
          <div className="scrollbar-soft flex-1 space-y-4 overflow-y-auto bg-[#f5f7f6] px-4 py-5 sm:px-8">
            {messages.length === 0 ? <div className="grid h-full min-h-52 place-items-center text-center"><div><div className="mx-auto grid h-12 w-12 place-items-center rounded-2xl bg-white text-emerald-600 shadow-sm"><MessageCircle size={22} /></div><p className="mt-3 text-sm font-medium text-slate-500">Your customer conversation will appear here.</p><p className="mt-1 text-xs text-slate-400">Try an English, Hinglish, Hindi, or Tamil reply.</p></div></div> : messages.map((message) => <MessageBubble key={message.id} message={message} />)}
            <div ref={bottomRef} />
          </div>
          <div className="border-t border-slate-100 bg-white p-4">
            <form onSubmit={(event) => { event.preventDefault(); send(); }} className="flex items-end gap-2 rounded-2xl border border-slate-200 bg-slate-50 p-2 focus-within:border-violet-300 focus-within:ring-4 focus-within:ring-violet-50">
              <textarea rows={1} value={text} onChange={(event) => setText(event.target.value)} onKeyDown={(event) => { if (event.key === "Enter" && !event.shiftKey) { event.preventDefault(); send(); } }} disabled={!selectedId || busy} placeholder={selectedId ? "Type what the customer says…" : "Choose or create a shipment first"} className="max-h-28 min-h-9 flex-1 resize-y bg-transparent px-2 py-2 text-sm outline-none placeholder:text-slate-400" />
              <button disabled={!selectedId || !text.trim() || busy} className="grid h-9 w-9 place-items-center rounded-xl bg-emerald-600 text-white hover:bg-emerald-700 disabled:opacity-40">{busy ? <LoaderCircle className="animate-spin" size={16} /> : <Send size={16} />}</button>
            </form>
            <p className="mt-2 text-[10px] text-slate-400">Replies go through the real agent. TMS writes are sandboxed by the configured API key.</p>
          </div>
        </section>
      </div>
      {newNdr && <Modal title="Create a sandbox shipment" subtitle="Creates an NDR through the configured TMS sandbox." onClose={() => setNewNdr(false)}><form onSubmit={createSandbox} className="space-y-4">
        <SelectField label="Failure reason" value={reason} onChange={(event) => setReason(event.target.value)}>{REASONS.map((item) => <option key={item} value={item}>{REASON_LABEL[item]}</option>)}</SelectField>
        <SelectField label="Customer language" value={language} onChange={(event) => setLanguage(event.target.value)}>{LANGUAGES.map((item) => <option key={item} value={item}>{LANG_LABEL[item]}</option>)}</SelectField>
        <Field label="Customer name" value={customerName} onChange={(event) => setCustomerName(event.target.value)} required />
        <div className="flex justify-end gap-2 pt-2"><Button variant="secondary" type="button" onClick={() => setNewNdr(false)}>Cancel</Button><Button variant="primary" type="submit" disabled={busy}>{busy ? "Creating…" : "Create NDR"}</Button></div>
      </form></Modal>}
    </div>
  );
}

function QuickTest({ icon: Icon, children, onClick }) {
  return <button onClick={onClick} className="flex w-full items-center justify-between rounded-xl border border-violet-100 bg-white px-3 py-2.5 text-left text-xs font-semibold text-slate-700 transition hover:border-violet-300 hover:text-violet-700"><span className="flex items-center gap-2"><Icon size={14} className="text-violet-600" />{children}</span><ChevronRight size={13} className="text-slate-300" /></button>;
}

function Modal({ title, subtitle, onClose, children, wide = false }) {
  return <div className="fixed inset-0 z-50 grid place-items-center bg-slate-950/45 p-4 backdrop-blur-[2px]" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}>
    <section className={cx("max-h-[90vh] w-full overflow-y-auto rounded-3xl bg-white p-5 shadow-2xl sm:p-7", wide ? "max-w-3xl" : "max-w-lg")}>
      <div className="mb-5 flex items-start justify-between gap-3"><div><h2 className="font-display text-xl font-extrabold text-slate-900">{title}</h2>{subtitle && <p className="mt-1 text-sm leading-5 text-slate-500">{subtitle}</p>}</div><button onClick={onClose} className="grid h-9 w-9 shrink-0 place-items-center rounded-xl text-slate-400 hover:bg-slate-100"><X size={18} /></button></div>
      {children}
    </section>
  </div>;
}

function ManualActionModal({ conversation, onClose, onSubmit }) {
  const [action, setAction] = useState("reattempt");
  const [form, setForm] = useState({ date: "", slot: "morning", note: "Manual ops override", line1: "", landmark: "", city: conversation?.city || "", pincode: "", reason: "Customer confirmed return to seller" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const update = (key) => (event) => setForm((previous) => ({ ...previous, [key]: event.target.value }));
  async function submit(event) {
    event.preventDefault(); setBusy(true); setError("");
    const fields = action === "reattempt" ? { date: form.date, slot: form.slot, note: form.note }
      : action === "address_update" ? { line1: form.line1, landmark: form.landmark, city: form.city, pincode: form.pincode }
      : action === "rto" ? { reason: form.reason } : {};
    try { await onSubmit({ action, ...fields }); }
    catch (err) { setError(safeError(err)); }
    finally { setBusy(false); }
  }
  return <Modal title="Manual TMS override" subtitle={`Writes are validated and idempotent · ${conversation?.awb || ""}`} onClose={onClose}>
    <form onSubmit={submit} className="space-y-4">
      <SelectField label="Action" value={action} onChange={(event) => setAction(event.target.value)}><option value="reattempt">Schedule re-attempt</option><option value="address_update">Update delivery address</option><option value="prepaid">Switch to prepaid</option><option value="rto">Confirm RTO</option></SelectField>
      {action === "reattempt" && <div className="grid grid-cols-2 gap-3"><Field label="Delivery date" type="date" value={form.date} onChange={update("date")} required /><SelectField label="Time slot" value={form.slot} onChange={update("slot")}><option value="morning">Morning</option><option value="afternoon">Afternoon</option><option value="evening">Evening</option></SelectField><Field label="TMS note" className="col-span-2" value={form.note} onChange={update("note")} /></div>}
      {action === "address_update" && <div className="space-y-3"><Field label="Address line 1" value={form.line1} onChange={update("line1")} required /><div className="grid grid-cols-2 gap-3"><Field label="Landmark" value={form.landmark} onChange={update("landmark")} required /><Field label="Pincode" inputMode="numeric" maxLength={6} value={form.pincode} onChange={update("pincode")} required /><Field label="City" className="col-span-2" value={form.city} onChange={update("city")} required /></div><p className="text-xs text-slate-400">Pincode format and serviceability are checked before updating.</p></div>}
      {action === "prepaid" && <div className="rounded-xl bg-blue-50 p-3 text-sm leading-6 text-blue-800">The TMS will send the payment link after the payment mode changes.</div>}
      {action === "rto" && <Field label="Return reason" value={form.reason} onChange={update("reason")} required />}
      {error && <div className="rounded-xl bg-rose-50 px-3 py-2 text-sm text-rose-700">{error}</div>}
      <div className="flex justify-end gap-2 pt-2"><Button variant="secondary" type="button" onClick={onClose}>Cancel</Button><Button variant="primary" type="submit" disabled={busy}>{busy ? "Writing…" : "Confirm TMS write"}</Button></div>
    </form>
  </Modal>;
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
    setTone(selected?.tone || ""); setActions(selected?.allowed_actions || []);
    setLanguages(selected?.supported_languages || LANGUAGES);
  }, [brand, brands]);
  function toggle(values, setValues, value) { setValues(values.includes(value) ? values.filter((item) => item !== value) : [...values, value]); }
  async function save(event) {
    event.preventDefault(); setBusy(true); setError("");
    try {
      await api("/api/ops/brands", { method: "PUT", body: JSON.stringify({ brand, tone, allowed_actions: actions, supported_languages: languages }) });
      await onSaved();
    } catch (err) { setError(safeError(err)); }
    finally { setBusy(false); }
  }
  return <Modal title="Brand configuration" subtitle="Tune the assistant voice and permitted actions per brand." onClose={onClose} wide>
    <form onSubmit={save} className="space-y-5">
      <SelectField label="D2C brand" value={brand} onChange={(event) => setBrand(event.target.value)}>{brands.map((item) => <option key={item.brand} value={item.brand}>{item.brand}</option>)}</SelectField>
      <label className="block space-y-1.5"><span className="text-xs font-semibold uppercase tracking-wide text-slate-500">Brand tone</span><textarea rows={3} value={tone} onChange={(event) => setTone(event.target.value)} className="w-full resize-y rounded-xl border border-slate-200 px-3.5 py-3 text-sm outline-none focus:border-violet-400 focus:ring-4 focus:ring-violet-100" /></label>
      <fieldset><legend className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-500">Allowed actions</legend><div className="grid grid-cols-2 gap-2 sm:grid-cols-3">{ACTIONS.concat(["close_politely", "no_promise", "no_reply", "opt_out", "redirect"]).map((item) => <label key={item} className="flex cursor-pointer items-center gap-2 rounded-xl border border-slate-200 px-3 py-2.5 text-xs font-medium text-slate-700"><input type="checkbox" checked={actions.includes(item)} onChange={() => toggle(actions, setActions, item)} className="accent-violet-600" />{item.replaceAll("_", " ")}</label>)}</div></fieldset>
      <fieldset><legend className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-500">Supported languages</legend><div className="flex flex-wrap gap-2">{LANGUAGES.map((item) => <label key={item} className="flex cursor-pointer items-center gap-2 rounded-xl border border-slate-200 px-3 py-2.5 text-xs font-medium text-slate-700"><input type="checkbox" checked={languages.includes(item)} onChange={() => toggle(languages, setLanguages, item)} className="accent-violet-600" />{LANG_LABEL[item]}</label>)}</div></fieldset>
      {error && <div className="rounded-xl bg-rose-50 px-3 py-2 text-sm text-rose-700">{error}</div>}
      <div className="flex justify-end gap-2"><Button variant="secondary" type="button" onClick={onClose}>Cancel</Button><Button variant="primary" type="submit" disabled={busy}>{busy ? "Saving…" : "Save brand settings"}</Button></div>
    </form>
  </Modal>;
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
    if (!SpeechRecognition) return setError("Speech recognition is unavailable in this browser. Type the customer's reply below.");
    const recognition = new SpeechRecognition();
    recognition.lang = { en: "en-IN", hinglish: "hi-IN", hi: "hi-IN", ta: "ta-IN" }[conversation?.language] || "en-IN";
    recognition.interimResults = false;
    recognition.onresult = (event) => setTranscript(event.results[0][0].transcript);
    recognition.onerror = (event) => setError(`Speech capture: ${event.error}. You can type the answer instead.`);
    recognition.onend = () => setListening(false);
    recognitionRef.current = recognition; setError(""); setListening(true); recognition.start();
  }
  async function submit(event) {
    event.preventDefault(); if (!transcript.trim()) return;
    setBusy(true); setError("");
    try { await onAnswer(transcript.trim()); }
    catch (err) { setError(safeError(err)); }
    finally { setBusy(false); }
  }
  return <Modal title="Outbound voice fallback" subtitle="Browser demo call · speech capture is optional" onClose={onClose}>
    <form onSubmit={submit} className="space-y-4">
      <div className="rounded-2xl bg-violet-50 p-4"><div className="flex items-center gap-3"><div className="grid h-11 w-11 place-items-center rounded-2xl bg-white text-violet-600"><PhoneCall size={20} /></div><div><div className="text-sm font-bold text-slate-800">Calling {conversation?.customer_name || conversation?.awb}</div><div className="mt-0.5 text-xs text-slate-500">Language: {LANG_LABEL[conversation?.language] || "English"} · no real call is placed</div></div></div></div>
      <div className="flex gap-2"><Button type="button" variant={listening ? "danger" : "secondary"} icon={Mic} onClick={startListening}>{listening ? "Listening…" : "Capture customer reply"}</Button>{listening && <Button type="button" variant="quiet" onClick={() => recognitionRef.current?.stop()}>Stop</Button>}</div>
      <label className="block space-y-1.5"><span className="text-xs font-semibold uppercase tracking-wide text-slate-500">Call transcript</span><textarea autoFocus rows={4} value={transcript} onChange={(event) => setTranscript(event.target.value)} placeholder="Speech-to-text appears here, or type what the customer said…" className="w-full resize-y rounded-xl border border-slate-200 px-3.5 py-3 text-sm outline-none focus:border-violet-400 focus:ring-4 focus:ring-violet-100" /></label>
      {error && <p className="text-xs text-rose-600">{error}</p>}
      <div className="flex justify-end gap-2"><Button type="button" variant="secondary" onClick={onClose}>Close</Button><Button type="submit" variant="primary" icon={Send} disabled={!transcript.trim() || busy}>{busy ? "Processing…" : "Send into agent flow"}</Button></div>
    </form>
  </Modal>;
}

export default App;
