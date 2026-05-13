import { useState, useEffect, useRef, useCallback } from "react";

// ═══════════════════════════════════════════════════════════
// API helpers
// ═══════════════════════════════════════════════════════════
const BASE = import.meta.env.BASE_URL.replace(/\/$/, "");
const API = `${BASE}/bot-api/api`;

async function apiFetch(path: string, opts?: RequestInit) {
  const res = await fetch(`${API}${path}`, opts);
  if (!res.ok) throw new Error(`API error ${res.status}`);
  return res.json();
}

// ═══════════════════════════════════════════════════════════
// Types
// ═══════════════════════════════════════════════════════════
interface Stats {
  users: number; active_subs: number; free_users: number;
  messages: number; stars: number; xo_games: number; rps_games: number;
  trial_days: number; sub_stars: number; sub_days: number;
  bot_offline: boolean;
}
interface User {
  id: number; username: string; first_name: string;
  type: string; expiry: string | null; active: boolean;
  stars: number; messages: number;
}
interface Message { user: string; text: string; time: string; type: string; }
interface LBEntry { name: string; xo_wins: number; xo_losses: number; rps_wins: number; rps_losses: number; }

// ═══════════════════════════════════════════════════════════
// Helpers
// ═══════════════════════════════════════════════════════════
function AnimatedNumber({ value, duration = 1200 }: { value: number; duration?: number }) {
  const [display, setDisplay] = useState(0);
  const start = useRef(0);
  const raf = useRef<number | null>(null);
  useEffect(() => {
    const startTime = performance.now();
    const from = start.current;
    const to = value;
    const step = (now: number) => {
      const elapsed = now - startTime;
      const progress = Math.min(elapsed / duration, 1);
      const ease = 1 - Math.pow(1 - progress, 3);
      setDisplay(Math.round(from + (to - from) * ease));
      if (progress < 1) raf.current = requestAnimationFrame(step);
    };
    raf.current = requestAnimationFrame(step);
    return () => { if (raf.current) cancelAnimationFrame(raf.current); };
  }, [value, duration]);
  return <span>{display.toLocaleString("ar-EG")}</span>;
}

function Badge({ type }: { type: string }) {
  const map: Record<string, { label: string; color: string; bg: string }> = {
    paid:    { label: "مشترك", color: "#00d4aa", bg: "rgba(0,212,170,0.15)" },
    trial:   { label: "تجربة", color: "#f5a623", bg: "rgba(245,166,35,0.15)" },
    free:    { label: "مجاني", color: "#a855f7", bg: "rgba(168,85,247,0.15)" },
    expired: { label: "منتهي", color: "#ff4757", bg: "rgba(255,71,87,0.15)" },
  };
  const s = map[type] || map.expired;
  return (
    <span style={{
      background: s.bg, color: s.color, border: `1px solid ${s.color}40`,
      borderRadius: 6, padding: "2px 10px", fontSize: 11, fontWeight: 700, letterSpacing: 0.5,
    }}>{s.label}</span>
  );
}

function Spinner() {
  return (
    <div style={{ display: "flex", alignItems: "center", justifyContent: "center", padding: 60 }}>
      <div style={{
        width: 40, height: 40, border: "3px solid rgba(0,212,170,0.2)",
        borderTop: "3px solid #00d4aa", borderRadius: "50%",
        animation: "spin 0.8s linear infinite",
      }} />
    </div>
  );
}

// ═══════════════════════════════════════════════════════════
// Sections
// ═══════════════════════════════════════════════════════════

function StatsSection({ stats }: { stats: Stats }) {
  const cards = [
    { label: "المستخدمين",       value: stats.users,       icon: "👥", color: "#00d4aa" },
    { label: "اشتراكات فعالة",   value: stats.active_subs, icon: "💎", color: "#a855f7" },
    { label: "مستخدمين مجانيين", value: stats.free_users,  icon: "👑", color: "#f5a623" },
    { label: "إجمالي الرسائل",   value: stats.messages,    icon: "💬", color: "#3b82f6" },
    { label: "نجوم مرسلة",       value: stats.stars,       icon: "⭐", color: "#eab308" },
    { label: "مباريات إكس-أو",   value: stats.xo_games,   icon: "❌", color: "#ec4899" },
    { label: "مباريات حجر-ورقة", value: stats.rps_games,  icon: "✂️", color: "#f97316" },
  ];
  return (
    <div>
      <h2 style={styles.sectionTitle}>📊 الإحصائيات العامة</h2>
      <div style={styles.statsGrid}>
        {cards.map((c) => (
          <div key={c.label} style={{ ...styles.statCard, borderColor: c.color + "40" }}>
            <div style={{ fontSize: 28, marginBottom: 8 }}>{c.icon}</div>
            <div style={{ fontSize: 28, fontWeight: 800, color: c.color, fontFamily: "monospace" }}>
              <AnimatedNumber value={c.value} />
            </div>
            <div style={{ fontSize: 12, color: "#8892a4", marginTop: 4 }}>{c.label}</div>
            <div style={{ ...styles.cardGlow, background: c.color }} />
          </div>
        ))}
      </div>
    </div>
  );
}

function UsersSection({ users, onAction }: { users: User[]; onAction: (a: string, u: User) => void }) {
  const [search, setSearch] = useState("");
  const [filter, setFilter] = useState("all");
  const filtered = users.filter(u => {
    const matchSearch = u.first_name.includes(search) || u.username.includes(search) || String(u.id).includes(search);
    const matchFilter = filter === "all"
      || (filter === "active" && u.active)
      || (filter === "expired" && !u.active)
      || u.type === filter;
    return matchSearch && matchFilter;
  });

  return (
    <div>
      <h2 style={styles.sectionTitle}>👥 إدارة المستخدمين</h2>
      <div style={{ display: "flex", gap: 12, marginBottom: 20, flexWrap: "wrap" }}>
        <input
          placeholder="🔍 ابحث بالاسم أو ID..."
          value={search}
          onChange={e => setSearch(e.target.value)}
          style={styles.input}
        />
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
          {(["all","active","expired","paid","trial","free"] as const).map(f => (
            <button key={f} onClick={() => setFilter(f)}
              style={{ ...styles.filterBtn, ...(filter === f ? styles.filterBtnActive : {}) }}>
              {{ all:"الكل", active:"فعال", expired:"منتهي", paid:"مشترك", trial:"تجربة", free:"مجاني" }[f]}
            </button>
          ))}
        </div>
      </div>
      <div style={styles.tableWrap}>
        <table style={styles.table}>
          <thead>
            <tr>
              {["المستخدم","ID","النوع","الحالة","الرسائل","النجوم","الإجراءات"].map(h => (
                <th key={h} style={styles.th}>{h}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {filtered.map((u, i) => (
              <tr key={u.id} style={{ ...styles.tr, animationDelay: `${i * 40}ms` }}>
                <td style={styles.td}>
                  <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
                    <div style={{ ...styles.avatar, background: `hsl(${u.id % 360},60%,45%)` }}>
                      {u.first_name[0]}
                    </div>
                    <div>
                      <div style={{ fontWeight: 600, color: "#e2e8f0" }}>{u.first_name}</div>
                      <div style={{ fontSize: 11, color: "#64748b" }}>@{u.username || "—"}</div>
                    </div>
                  </div>
                </td>
                <td style={{ ...styles.td, fontFamily: "monospace", color: "#64748b", fontSize: 12 }}>{u.id}</td>
                <td style={styles.td}><Badge type={u.active ? u.type : "expired"} /></td>
                <td style={styles.td}>
                  <span style={{ color: u.active ? "#00d4aa" : "#ff4757", fontSize: 12 }}>
                    {u.active ? "✅ فعال" : "❌ منتهي"}
                  </span>
                </td>
                <td style={{ ...styles.td, color: "#94a3b8" }}>{u.messages.toLocaleString()}</td>
                <td style={{ ...styles.td, color: "#eab308" }}>⭐ {u.stars}</td>
                <td style={styles.td}>
                  <div style={{ display: "flex", gap: 6 }}>
                    <button onClick={() => onAction("adddays", u)} style={styles.actionBtn}>+أيام</button>
                    <button onClick={() => onAction("free", u)} style={{ ...styles.actionBtn, background: "rgba(168,85,247,0.2)", borderColor: "#a855f740" }}>مجاني</button>
                    <button onClick={() => onAction("info", u)} style={{ ...styles.actionBtn, background: "rgba(59,130,246,0.2)", borderColor: "#3b82f640" }}>معلومات</button>
                  </div>
                </td>
              </tr>
            ))}
            {filtered.length === 0 && (
              <tr><td colSpan={7} style={{ ...styles.td, textAlign: "center", color: "#64748b", padding: 32 }}>لا توجد نتائج</td></tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function MessagesSection({ messages }: { messages: Message[] }) {
  return (
    <div>
      <h2 style={styles.sectionTitle}>💬 سجل الرسائل الأخيرة</h2>
      {messages.length === 0 && <div style={{ color: "#64748b", textAlign: "center", padding: 40 }}>لا توجد رسائل بعد</div>}
      <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
        {messages.map((m, i) => (
          <div key={i} style={{
            ...styles.msgCard,
            flexDirection: m.type === "bot" ? "row-reverse" : "row",
            animationDelay: `${i * 50}ms`,
          }}>
            <div style={{
              width: 36, height: 36, borderRadius: "50%", flexShrink: 0,
              background: m.type === "bot"
                ? "linear-gradient(135deg,#00d4aa,#3b82f6)"
                : "linear-gradient(135deg,#a855f7,#ec4899)",
              display: "flex", alignItems: "center", justifyContent: "center", fontSize: 16,
            }}>
              {m.type === "bot" ? "🤖" : "👤"}
            </div>
            <div style={{
              background: m.type === "bot" ? "rgba(0,212,170,0.1)" : "rgba(168,85,247,0.1)",
              border: `1px solid ${m.type === "bot" ? "#00d4aa30" : "#a855f730"}`,
              borderRadius: 12, padding: "10px 14px", maxWidth: "70%",
            }}>
              <div style={{ display: "flex", gap: 8, alignItems: "center", marginBottom: 4 }}>
                <span style={{ fontWeight: 700, fontSize: 13, color: m.type === "bot" ? "#00d4aa" : "#a855f7" }}>
                  {m.user}
                </span>
                <span style={{ fontSize: 11, color: "#64748b" }}>{m.time}</span>
              </div>
              <div style={{ fontSize: 14, color: "#cbd5e1", direction: "rtl" }}>{m.text}</div>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

function LeaderboardSection({ data }: { data: LBEntry[] }) {
  const medals = ["🥇","🥈","🥉","4️⃣","5️⃣","6️⃣","7️⃣","8️⃣","9️⃣","🔟"];
  return (
    <div>
      <h2 style={styles.sectionTitle}>🏆 ترتيب الفائزين</h2>
      {data.length === 0 && <div style={{ color: "#64748b", textAlign: "center", padding: 40 }}>لا توجد مباريات بعد</div>}
      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 20 }}>
        {[
          { key: "xo",  label: "إكس-أو ❌⭕",       wk: "xo_wins"  as const, lk: "xo_losses"  as const, color: "#ec4899" },
          { key: "rps", label: "حجر ورقة مقص 🪨",   wk: "rps_wins" as const, lk: "rps_losses" as const, color: "#f97316" },
        ].map(game => (
          <div key={game.key} style={styles.lbCard}>
            <h3 style={{ color: game.color, margin: "0 0 16px", fontSize: 16, fontWeight: 700 }}>{game.label}</h3>
            {[...data].sort((a,b) => b[game.wk] - a[game.wk]).map((p, i) => {
              const total = p[game.wk] + p[game.lk];
              const pct   = total > 0 ? Math.round(p[game.wk] / total * 100) : 0;
              return (
                <div key={p.name} style={{ marginBottom: 14 }}>
                  <div style={{ display: "flex", justifyContent: "space-between", marginBottom: 4 }}>
                    <span style={{ fontSize: 13, color: "#e2e8f0" }}>{medals[i]} {p.name}</span>
                    <span style={{ fontSize: 12, color: "#64748b" }}>✅{p[game.wk]} ❌{p[game.lk]}</span>
                  </div>
                  <div style={{ height: 6, background: "#1e293b", borderRadius: 3, overflow: "hidden" }}>
                    <div style={{
                      height: "100%", width: `${pct}%`, borderRadius: 3,
                      background: `linear-gradient(90deg, ${game.color}, ${game.color}88)`,
                      transition: "width 1s ease",
                    }} />
                  </div>
                </div>
              );
            })}
          </div>
        ))}
      </div>
    </div>
  );
}

function SettingsSection({ settings, onSave, onStatusChange }: {
  settings: { trial_days: number; sub_stars: number; sub_days: number; bot_note: string; bot_offline: boolean };
  onSave: (cfg: typeof settings) => Promise<void>;
  onStatusChange: (status: string) => Promise<void>;
}) {
  const [cfg, setCfg] = useState({ ...settings });
  const [saved, setSaved]   = useState(false);
  const [saving, setSaving] = useState(false);

  useEffect(() => { setCfg({ ...settings }); }, [settings]);

  const handleSave = async () => {
    setSaving(true);
    await onSave(cfg);
    setSaved(true);
    setSaving(false);
    setTimeout(() => setSaved(false), 2500);
  };

  return (
    <div>
      <h2 style={styles.sectionTitle}>⚙️ إعدادات البوت</h2>
      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 20 }}>
        {[
          { key: "trial_days" as const, label: "⏳ أيام التجربة المجانية", min: 0, max: 30 },
          { key: "sub_stars"  as const, label: "⭐ سعر الاشتراك (نجمة)",  min: 1, max: 1000 },
          { key: "sub_days"   as const, label: "📅 مدة الاشتراك (يوم)",   min: 1, max: 365 },
        ].map(s => (
          <div key={s.key} style={styles.settingCard}>
            <label style={{ fontSize: 13, color: "#94a3b8", marginBottom: 8, display: "block" }}>{s.label}</label>
            <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
              <input
                type="range" min={s.min} max={s.max} value={cfg[s.key]}
                onChange={e => setCfg({ ...cfg, [s.key]: +e.target.value })}
                style={{ flex: 1, accentColor: "#00d4aa" }}
              />
              <input
                type="number" min={s.min} max={s.max} value={cfg[s.key]}
                onChange={e => setCfg({ ...cfg, [s.key]: +e.target.value })}
                style={styles.numInput}
              />
            </div>
          </div>
        ))}
        <div style={{ ...styles.settingCard, gridColumn: "span 2" }}>
          <label style={{ fontSize: 13, color: "#94a3b8", marginBottom: 8, display: "block" }}>
            ✏️ تعليمة خاصة للبوت (bot_note)
          </label>
          <textarea
            placeholder="مثال: Red-AI مشغول الحين، قول للناس يتركون رسالة..."
            value={cfg.bot_note}
            onChange={e => setCfg({ ...cfg, bot_note: e.target.value })}
            rows={3}
            style={{ ...styles.input, width: "100%", resize: "vertical", fontFamily: "inherit" }}
          />
        </div>
      </div>
      <div style={{ display: "flex", gap: 12, marginTop: 20 }}>
        <button onClick={handleSave} disabled={saving} style={styles.primaryBtn}>
          {saving ? "⏳ جاري الحفظ..." : saved ? "✅ تم الحفظ!" : "💾 حفظ الإعدادات"}
        </button>
        <button
          onClick={() => onStatusChange("offline")}
          style={{ ...styles.primaryBtn, background: "rgba(255,71,87,0.2)", borderColor: "#ff475740", color: "#ff4757" }}>
          😴 Red-AI غايب
        </button>
        <button
          onClick={() => onStatusChange("online")}
          style={{ ...styles.primaryBtn, background: "rgba(0,212,170,0.2)", borderColor: "#00d4aa40", color: "#00d4aa" }}>
          ✅ Red-AI رجع
        </button>
      </div>
    </div>
  );
}

function BroadcastSection({ stats }: { stats: Stats }) {
  const [msg, setMsg]       = useState("");
  const [sending, setSending] = useState(false);
  const [sent, setSent]     = useState(false);
  const [error, setError]   = useState("");

  const handleSend = async () => {
    if (!msg.trim()) return;
    setSending(true);
    setError("");
    try {
      await apiFetch("/broadcast", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message: msg, target: "all" }),
      });
      setSent(true);
      setMsg("");
      setTimeout(() => setSent(false), 3000);
    } catch {
      setError("فشل الإرسال");
    }
    setSending(false);
  };

  return (
    <div>
      <h2 style={styles.sectionTitle}>📢 رسالة جماعية</h2>
      <div style={styles.broadcastCard}>
        <div style={{ marginBottom: 16 }}>
          <div style={{ display: "flex", gap: 12, marginBottom: 12 }}>
            {[
              { icon: "👥", label: "الكل",       count: stats.users       },
              { icon: "💎", label: "المشتركين",   count: stats.active_subs },
              { icon: "🆓", label: "المجانيين",   count: stats.free_users  },
            ].map(t => (
              <div key={t.label} style={styles.targetBtn}>
                <span>{t.icon} {t.label}</span>
                <span style={{ color: "#00d4aa", fontWeight: 700 }}>{t.count.toLocaleString()}</span>
              </div>
            ))}
          </div>
        </div>
        <textarea
          placeholder="اكتب رسالتك هنا... (يدعم الإيموجي والنص العربي 🎉)"
          value={msg}
          onChange={e => setMsg(e.target.value)}
          rows={5}
          style={{ ...styles.input, width: "100%", resize: "vertical", fontSize: 15 }}
          dir="rtl"
        />
        {error && <div style={{ color: "#ff4757", fontSize: 13, marginTop: 8 }}>{error}</div>}
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginTop: 12 }}>
          <span style={{ color: "#64748b", fontSize: 13 }}>{msg.length} حرف</span>
          <button onClick={handleSend} disabled={sending || !msg.trim()} style={{
            ...styles.primaryBtn,
            opacity: (!msg.trim() || sending) ? 0.5 : 1,
          }}>
            {sending ? "⏳ جاري الإرسال..." : sent ? "✅ أُرسلت بنجاح!" : "📤 إرسال للجميع"}
          </button>
        </div>
      </div>
    </div>
  );
}

// ═══════════════════════════════════════════════════════════
// Modal
// ═══════════════════════════════════════════════════════════
function Modal({ action, user, onClose, onConfirm }: {
  action: string | null; user: User | null;
  onClose: () => void;
  onConfirm: (action: string, user: User, extra?: number) => Promise<void>;
}) {
  const [days, setDays]     = useState(30);
  const [loading, setLoading] = useState(false);

  if (!action || !user) return null;

  const handleConfirm = async (extra?: number) => {
    setLoading(true);
    await onConfirm(action, user, extra);
    setLoading(false);
    onClose();
  };

  return (
    <div style={styles.modalOverlay} onClick={onClose}>
      <div style={styles.modal} onClick={e => e.stopPropagation()}>
        {action === "info" && (
          <>
            <h3 style={{ color: "#00d4aa", marginTop: 0 }}>📊 معلومات المستخدم</h3>
            <div style={{ display: "grid", gap: 12 }}>
              {([
                ["الاسم",    user.first_name],
                ["المعرف",   `@${user.username || "—"}`],
                ["ID",       user.id],
                ["النوع",    user.type],
                ["الانتهاء", user.expiry || "—"],
                ["الرسائل",  user.messages],
                ["النجوم",   `⭐ ${user.stars}`],
              ] as [string, string | number][]).map(([k,v]) => (
                <div key={k} style={{ display: "flex", justifyContent: "space-between", borderBottom: "1px solid #1e293b", paddingBottom: 8 }}>
                  <span style={{ color: "#64748b" }}>{k}</span>
                  <span style={{ color: "#e2e8f0", fontWeight: 600 }}>{String(v)}</span>
                </div>
              ))}
            </div>
          </>
        )}
        {action === "adddays" && (
          <>
            <h3 style={{ color: "#f5a623", marginTop: 0 }}>📅 إضافة أيام لـ {user.first_name}</h3>
            <input
              type="number" value={days}
              onChange={e => setDays(+e.target.value)}
              style={{ ...styles.input, width: "100%", marginBottom: 16 }}
            />
            <button
              onClick={() => handleConfirm(days)}
              disabled={loading}
              style={styles.primaryBtn}>
              {loading ? "⏳..." : `✅ إضافة ${days} يوم`}
            </button>
          </>
        )}
        {action === "free" && (
          <>
            <h3 style={{ color: "#a855f7", marginTop: 0 }}>👑 مستخدم مجاني دائم</h3>
            <p style={{ color: "#94a3b8" }}>تريد تضيف {user.first_name} كمستخدم مجاني دائم؟</p>
            <div style={{ display: "flex", gap: 12 }}>
              <button
                onClick={() => handleConfirm()}
                disabled={loading}
                style={{ ...styles.primaryBtn, flex: 1 }}>
                {loading ? "⏳..." : "✅ تأكيد"}
              </button>
              <button onClick={onClose} style={{ ...styles.primaryBtn, flex: 1, background: "rgba(255,71,87,0.2)", color: "#ff4757" }}>
                ❌ إلغاء
              </button>
            </div>
          </>
        )}
        <button onClick={onClose} style={{ ...styles.actionBtn, marginTop: 16, width: "100%" }}>إغلاق</button>
      </div>
    </div>
  );
}

// ═══════════════════════════════════════════════════════════
// Main Dashboard
// ═══════════════════════════════════════════════════════════
export default function RadAiDashboard() {
  const [tab, setTab] = useState("stats");
  const [modal, setModal] = useState<{ action: string | null; user: User | null }>({ action: null, user: null });
  const [clock, setClock] = useState(new Date());

  const [stats, setStats]         = useState<Stats | null>(null);
  const [users, setUsers]         = useState<User[]>([]);
  const [messages, setMessages]   = useState<Message[]>([]);
  const [leaderboard, setLeaderboard] = useState<LBEntry[]>([]);
  const [settings, setSettings]   = useState({ trial_days: 3, sub_stars: 75, sub_days: 30, bot_note: "", bot_offline: false });
  const [loading, setLoading]     = useState(true);
  const [error, setError]         = useState("");

  const fetchAll = useCallback(async () => {
    try {
      const [s, u, m, lb, cfg] = await Promise.all([
        apiFetch("/stats"),
        apiFetch("/users"),
        apiFetch("/messages"),
        apiFetch("/leaderboard"),
        apiFetch("/settings"),
      ]);
      setStats(s);
      setUsers(u);
      setMessages(m);
      setLeaderboard(lb);
      setSettings({
        trial_days: cfg.trial_days ?? 3,
        sub_stars:  cfg.sub_stars  ?? 75,
        sub_days:   cfg.sub_days   ?? 30,
        bot_note:   cfg.bot_note   ?? "",
        bot_offline: cfg.bot_offline ?? false,
      });
      setError("");
    } catch (e) {
      setError("فشل الاتصال بالبوت — تأكد أنه شغال");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchAll();
    const interval = setInterval(fetchAll, 15000);
    return () => clearInterval(interval);
  }, [fetchAll]);

  useEffect(() => {
    const t = setInterval(() => setClock(new Date()), 1000);
    return () => clearInterval(t);
  }, []);

  const handleSaveSettings = async (cfg: typeof settings) => {
    await apiFetch("/settings", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(cfg),
    });
    setSettings(cfg);
  };

  const handleStatusChange = async (status: string) => {
    await apiFetch("/bot/status", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ status }),
    });
    setSettings(s => ({ ...s, bot_offline: status === "offline" }));
  };

  const handleModalConfirm = async (action: string, user: User, extra?: number) => {
    if (action === "adddays") {
      await apiFetch(`/users/${user.id}/adddays`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ days: extra ?? 30 }),
      });
    } else if (action === "free") {
      await apiFetch(`/users/${user.id}/makefree`, { method: "POST" });
    }
    await fetchAll();
  };

  const tabs = [
    { id: "stats",       label: "📊 الإحصائيات" },
    { id: "users",       label: "👥 المستخدمين"  },
    { id: "messages",    label: "💬 الرسائل"     },
    { id: "leaderboard", label: "🏆 الترتيب"     },
    { id: "settings",    label: "⚙️ الإعدادات"   },
    { id: "broadcast",   label: "📢 بث جماعي"    },
  ];

  const isOffline = settings.bot_offline;

  return (
    <div style={styles.root} dir="rtl">
      <div style={styles.bg} />
      <div style={styles.grid} />

      {/* Header */}
      <header style={styles.header}>
        <div style={{ display: "flex", alignItems: "center", gap: 16 }}>
          <div style={styles.logo}>
            <span style={{ fontSize: 24 }}>🤖</span>
          </div>
          <div>
            <div style={{ fontSize: 20, fontWeight: 900, color: "#e2e8f0", letterSpacing: -0.5 }}>
              Red-AI <span style={{ color: "#00d4aa" }}>Dashboard</span>
            </div>
            <div style={{ fontSize: 11, color: "#475569", marginTop: 1 }}>لوحة تحكم Red-AI</div>
          </div>
        </div>
        <div style={{ display: "flex", alignItems: "center", gap: 20 }}>
          {error && (
            <span style={{ fontSize: 12, color: "#ff4757", background: "rgba(255,71,87,0.1)", padding: "4px 12px", borderRadius: 8 }}>
              ⚠️ {error}
            </span>
          )}
          <div style={{ textAlign: "left" }}>
            <div style={{ fontSize: 18, fontWeight: 700, color: "#00d4aa", fontFamily: "monospace" }}>
              {clock.toLocaleTimeString("ar-EG")}
            </div>
            <div style={{ fontSize: 11, color: "#475569" }}>
              {clock.toLocaleDateString("ar-EG", { weekday: "long", year: "numeric", month: "long", day: "numeric" })}
            </div>
          </div>
          <div
            style={{
              ...styles.statusDot,
              background:   isOffline ? "#ff4757" : "#00d4aa",
              boxShadow:    `0 0 0 3px ${isOffline ? "rgba(255,71,87,0.2)" : "rgba(0,212,170,0.2)"}`,
              animation:    isOffline ? "none" : "pulse 2s ease infinite",
            }}
            title={isOffline ? "البوت غايب" : "البوت شغال"}
          />
        </div>
      </header>

      {/* Tabs */}
      <nav style={styles.nav}>
        {tabs.map(t => (
          <button key={t.id} onClick={() => setTab(t.id)}
            style={{ ...styles.navBtn, ...(tab === t.id ? styles.navBtnActive : {}) }}>
            {t.label}
          </button>
        ))}
      </nav>

      {/* Content */}
      <main style={styles.main}>
        {loading && <Spinner />}
        {!loading && tab === "stats"       && stats && <StatsSection stats={stats} />}
        {!loading && tab === "users"       && (
          <UsersSection users={users} onAction={(a, u) => setModal({ action: a, user: u })} />
        )}
        {!loading && tab === "messages"    && <MessagesSection messages={messages} />}
        {!loading && tab === "leaderboard" && <LeaderboardSection data={leaderboard} />}
        {!loading && tab === "settings"    && (
          <SettingsSection
            settings={settings}
            onSave={handleSaveSettings}
            onStatusChange={handleStatusChange}
          />
        )}
        {!loading && tab === "broadcast"   && stats && <BroadcastSection stats={stats} />}
      </main>

      <Modal
        action={modal.action}
        user={modal.user}
        onClose={() => setModal({ action: null, user: null })}
        onConfirm={handleModalConfirm}
      />

      <style>{`
        @import url('https://fonts.googleapis.com/css2?family=Cairo:wght@400;600;700;800;900&display=swap');
        * { box-sizing: border-box; }
        body { margin: 0; background: #020817; }
        ::-webkit-scrollbar { width: 6px; }
        ::-webkit-scrollbar-track { background: #0f172a; }
        ::-webkit-scrollbar-thumb { background: #00d4aa40; border-radius: 3px; }
        input[type=range] { cursor: pointer; height: 4px; }
        @keyframes fadeUp { from { opacity:0; transform:translateY(16px); } to { opacity:1; transform:translateY(0); } }
        @keyframes pulse  { 0%,100% { opacity:1; } 50% { opacity:0.5; } }
        @keyframes spin   { to { transform: rotate(360deg); } }
        tr { animation: fadeUp 0.4s ease both; }
      `}</style>
    </div>
  );
}

// ═══════════════════════════════════════════════════════════
// Styles
// ═══════════════════════════════════════════════════════════
const styles: Record<string, React.CSSProperties> = {
  root: {
    fontFamily: "'Cairo', sans-serif",
    minHeight: "100vh",
    background: "#020817",
    color: "#e2e8f0",
    position: "relative",
    overflow: "hidden",
  },
  bg: {
    position: "fixed", inset: 0, zIndex: 0, pointerEvents: "none",
    background: "radial-gradient(ellipse 80% 60% at 50% -10%, rgba(0,212,170,0.08) 0%, transparent 70%), radial-gradient(ellipse 60% 40% at 90% 80%, rgba(168,85,247,0.06) 0%, transparent 60%)",
  },
  grid: {
    position: "fixed", inset: 0, zIndex: 0, pointerEvents: "none",
    backgroundImage: "linear-gradient(rgba(0,212,170,0.03) 1px, transparent 1px), linear-gradient(90deg, rgba(0,212,170,0.03) 1px, transparent 1px)",
    backgroundSize: "60px 60px",
  },
  header: {
    position: "relative", zIndex: 10,
    display: "flex", justifyContent: "space-between", alignItems: "center",
    padding: "20px 32px",
    borderBottom: "1px solid rgba(0,212,170,0.1)",
    background: "rgba(2,8,23,0.8)",
    backdropFilter: "blur(20px)",
  },
  logo: {
    width: 48, height: 48, borderRadius: 14,
    background: "linear-gradient(135deg, rgba(0,212,170,0.2), rgba(59,130,246,0.2))",
    border: "1px solid rgba(0,212,170,0.3)",
    display: "flex", alignItems: "center", justifyContent: "center",
  },
  statusDot: {
    width: 12, height: 12, borderRadius: "50%",
    background: "#00d4aa",
    boxShadow: "0 0 0 3px rgba(0,212,170,0.2)",
    animation: "pulse 2s ease infinite",
  },
  nav: {
    position: "relative", zIndex: 10,
    display: "flex", gap: 4, padding: "12px 32px",
    background: "rgba(15,23,42,0.6)", backdropFilter: "blur(10px)",
    borderBottom: "1px solid rgba(255,255,255,0.05)",
    overflowX: "auto",
  },
  navBtn: {
    padding: "8px 18px", borderRadius: 10, border: "1px solid transparent",
    background: "transparent", color: "#64748b", cursor: "pointer",
    fontSize: 13, fontWeight: 600, fontFamily: "'Cairo', sans-serif",
    whiteSpace: "nowrap", transition: "all 0.2s",
  },
  navBtnActive: {
    background: "rgba(0,212,170,0.15)", color: "#00d4aa",
    borderColor: "rgba(0,212,170,0.3)",
  },
  main: {
    position: "relative", zIndex: 10,
    maxWidth: 1200, margin: "0 auto",
    padding: "32px 24px",
    animation: "fadeUp 0.5s ease",
  },
  sectionTitle: {
    fontSize: 20, fontWeight: 800, color: "#e2e8f0",
    marginBottom: 24, marginTop: 0,
    borderRight: "3px solid #00d4aa", paddingRight: 12,
  },
  statsGrid: {
    display: "grid",
    gridTemplateColumns: "repeat(auto-fill, minmax(160px, 1fr))",
    gap: 16,
  },
  statCard: {
    background: "rgba(15,23,42,0.8)", border: "1px solid",
    borderRadius: 16, padding: "24px 20px", textAlign: "center",
    position: "relative", overflow: "hidden",
    backdropFilter: "blur(10px)",
    transition: "transform 0.2s",
    cursor: "default",
  },
  cardGlow: {
    position: "absolute", bottom: -20, left: "50%", transform: "translateX(-50%)",
    width: 80, height: 40, borderRadius: "50%", opacity: 0.15, filter: "blur(12px)",
  },
  tableWrap: {
    background: "rgba(15,23,42,0.8)", borderRadius: 16,
    border: "1px solid rgba(255,255,255,0.05)",
    overflow: "auto", backdropFilter: "blur(10px)",
  },
  table: { width: "100%", borderCollapse: "collapse" },
  th: {
    padding: "14px 16px", textAlign: "right", fontSize: 12,
    color: "#475569", fontWeight: 700, letterSpacing: 0.5,
    borderBottom: "1px solid rgba(255,255,255,0.05)",
    background: "rgba(0,0,0,0.2)", whiteSpace: "nowrap",
  },
  tr: { borderBottom: "1px solid rgba(255,255,255,0.04)", transition: "background 0.2s" },
  td: { padding: "12px 16px", verticalAlign: "middle" },
  avatar: {
    width: 36, height: 36, borderRadius: "50%",
    display: "flex", alignItems: "center", justifyContent: "center",
    fontWeight: 700, color: "#fff", fontSize: 14, flexShrink: 0,
  },
  input: {
    background: "rgba(15,23,42,0.8)", border: "1px solid rgba(255,255,255,0.1)",
    borderRadius: 10, padding: "10px 14px", color: "#e2e8f0",
    fontSize: 14, outline: "none", fontFamily: "'Cairo', sans-serif",
  },
  filterBtn: {
    padding: "6px 14px", borderRadius: 8, border: "1px solid rgba(255,255,255,0.1)",
    background: "transparent", color: "#64748b", cursor: "pointer",
    fontSize: 12, fontWeight: 600, fontFamily: "'Cairo', sans-serif",
    transition: "all 0.2s",
  },
  filterBtnActive: {
    background: "rgba(0,212,170,0.15)", color: "#00d4aa",
    borderColor: "rgba(0,212,170,0.3)",
  },
  actionBtn: {
    padding: "5px 12px", borderRadius: 7, fontSize: 12, fontWeight: 600,
    background: "rgba(0,212,170,0.15)", border: "1px solid rgba(0,212,170,0.3)",
    color: "#00d4aa", cursor: "pointer", fontFamily: "'Cairo', sans-serif",
    whiteSpace: "nowrap",
  },
  msgCard: {
    display: "flex", gap: 12, alignItems: "flex-start",
    animation: "fadeUp 0.4s ease both",
  },
  lbCard: {
    background: "rgba(15,23,42,0.8)", border: "1px solid rgba(255,255,255,0.05)",
    borderRadius: 16, padding: 24, backdropFilter: "blur(10px)",
  },
  settingCard: {
    background: "rgba(15,23,42,0.8)", border: "1px solid rgba(255,255,255,0.05)",
    borderRadius: 16, padding: 20, backdropFilter: "blur(10px)",
  },
  numInput: {
    background: "rgba(0,0,0,0.3)", border: "1px solid rgba(0,212,170,0.3)",
    borderRadius: 8, padding: "6px 10px", color: "#00d4aa",
    width: 70, textAlign: "center", fontSize: 16, fontWeight: 700,
    fontFamily: "monospace", outline: "none",
  },
  primaryBtn: {
    padding: "10px 20px", borderRadius: 10, border: "1px solid rgba(0,212,170,0.3)",
    background: "rgba(0,212,170,0.2)", color: "#00d4aa",
    cursor: "pointer", fontSize: 14, fontWeight: 700,
    fontFamily: "'Cairo', sans-serif", transition: "all 0.2s",
  },
  broadcastCard: {
    background: "rgba(15,23,42,0.8)", border: "1px solid rgba(255,255,255,0.05)",
    borderRadius: 16, padding: 24, backdropFilter: "blur(10px)",
  },
  targetBtn: {
    display: "flex", justifyContent: "space-between", alignItems: "center",
    background: "rgba(0,0,0,0.3)", border: "1px solid rgba(255,255,255,0.08)",
    borderRadius: 10, padding: "10px 16px", flex: 1,
    fontSize: 13, color: "#94a3b8", cursor: "pointer",
  },
  modalOverlay: {
    position: "fixed", inset: 0, zIndex: 100,
    background: "rgba(0,0,0,0.7)", backdropFilter: "blur(8px)",
    display: "flex", alignItems: "center", justifyContent: "center",
    animation: "fadeUp 0.2s ease",
  },
  modal: {
    background: "#0f172a", border: "1px solid rgba(0,212,170,0.2)",
    borderRadius: 20, padding: 28, width: "90%", maxWidth: 420,
    boxShadow: "0 25px 60px rgba(0,0,0,0.5)",
  },
};
