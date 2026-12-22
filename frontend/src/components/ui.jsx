import React, { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";

// ─── Icons (Lucide-Stil, inline) ─────────────────────────────────────────────

const PATHS = {
  phone: "M22 16.9v3a2 2 0 0 1-2.2 2 19.8 19.8 0 0 1-8.6-3.1 19.5 19.5 0 0 1-6-6A19.8 19.8 0 0 1 2.1 4.2 2 2 0 0 1 4.1 2h3a2 2 0 0 1 2 1.7c.1.9.4 1.8.7 2.7a2 2 0 0 1-.5 2.1L8 9.8a16 16 0 0 0 6 6l1.3-1.3a2 2 0 0 1 2.1-.4c.9.3 1.8.6 2.7.7a2 2 0 0 1 1.7 2z",
  dashboard: "M3 3h7v9H3zM14 3h7v5h-7zM14 12h7v9h-7zM3 16h7v5H3z",
  users: "M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM22 21v-2a4 4 0 0 0-3-3.9M16 3.1a4 4 0 0 1 0 7.8",
  speaker: "M11 5 6 9H2v6h4l5 4V5zM15.5 8.5a5 5 0 0 1 0 7M19 5a10 10 0 0 1 0 14",
  grid: "M3 3h18v18H3zM3 9h18M3 15h18M9 3v18M15 3v18",
  list: "M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01",
  gear: "M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z",
  server: "M2 3h20v8H2zM2 13h20v8H2zM6 7h.01M6 17h.01",
  antenna: "M5 12.5a10 10 0 0 1 14 0M8.5 16a5 5 0 0 1 7 0M2 9a14.5 14.5 0 0 1 20 0M12 20h.01",
  hash: "M4 9h16M4 15h16M10 3 8 21M16 3l-2 18",
  moon: "M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9z",
  plus: "M12 5v14M5 12h14",
  trash: "M3 6h18M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6M10 11v6M14 11v6M9 6V4a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2",
  edit: "M12 20h9M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z",
  play: "M6 4l14 8-14 8z",
  stop: "M6 6h12v12H6z",
  headphones: "M3 18v-6a9 9 0 0 1 18 0v6M21 19a2 2 0 0 1-2 2h-1a2 2 0 0 1-2-2v-3a2 2 0 0 1 2-2h3zM3 19a2 2 0 0 0 2 2h1a2 2 0 0 0 2-2v-3a2 2 0 0 0-2-2H3z",
  upload: "M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4M17 8l-5-5-5 5M12 3v12",
  download: "M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4M7 10l5 5 5-5M12 15V3",
  check: "M20 6 9 17l-5-5",
  send: "M22 2 11 13M22 2l-7 20-4-9-9-4z",
  file: "M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8zM14 2v6h6M8 13h8M8 17h8M8 9h2",
  shield: "M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z",
  x: "M18 6 6 18M6 6l12 12",
  alert: "M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0zM12 9v4M12 17h.01",
  info: "M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20zM12 16v-4M12 8h.01",
  logout: "M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4M16 17l5-5-5-5M21 12H9",
  menu: "M3 12h18M3 6h18M3 18h18",
  search: "M11 19a8 8 0 1 0 0-16 8 8 0 0 0 0 16zM21 21l-4.3-4.3",
  wifi: "M5 12.5a10 10 0 0 1 14 0M8.5 16a5 5 0 0 1 7 0M2 9a14.5 14.5 0 0 1 20 0M12 20h.01",
  key: "M21 2l-2 2m-7.6 7.6a5.5 5.5 0 1 1-7.8 7.8 5.5 5.5 0 0 1 7.8-7.8zm0 0L15.5 7.5m0 0 3 3L22 7l-3-3m-3.5 3.5L19 4",
  clock: "M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20zM12 6v6l4 2",
  refresh: "M21 12a9 9 0 0 1-15 6.7L3 16M3 12a9 9 0 0 1 15-6.7L21 8M21 3v5h-5M3 21v-5h5",
  phoneOff: "M10.7 13.3a16 16 0 0 0 3.4 2.6l1.3-1.3a2 2 0 0 1 2.1-.4c.9.3 1.8.6 2.7.7a2 2 0 0 1 1.7 2v3a2 2 0 0 1-2.2 2 19.8 19.8 0 0 1-8.6-3.1 19 19 0 0 1-3.3-2.7M5.2 13.4A19.8 19.8 0 0 1 2.1 4.2 2 2 0 0 1 4.1 2h3a2 2 0 0 1 2 1.7c.1.9.4 1.8.7 2.7a2 2 0 0 1-.5 2.1L8 9.8M22 2 2 22",
  cpu: "M4 4h16v16H4zM9 9h6v6H9zM9 1v3M15 1v3M9 20v3M15 20v3M20 9h3M20 14h3M1 9h3M1 14h3",
  sim: "M6 2h9l5 5v13a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2zM8 12h8v6H8z",
};

export function Icon({ name, size = 18, stroke = 1.8, ...rest }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor"
      strokeWidth={stroke} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" {...rest}>
      <path d={PATHS[name] || PATHS.info} />
    </svg>
  );
}

// ─── Grundbausteine ──────────────────────────────────────────────────────────

export function Button({ variant, size, icon, loading, disabled, children, className = "", ...rest }) {
  const cls = ["btn", variant, size, !children && icon ? "icon" : "", className].filter(Boolean).join(" ");
  return (
    <button type="button" className={cls} disabled={loading || disabled} {...rest}>
      {loading ? <span className="spinner" /> : icon && <Icon name={icon} size={size === "sm" ? 14 : 16} />}
      {children}
    </button>
  );
}

export function Card({ title, icon, actions, desc, children, flush, id }) {
  return (
    <section className={`card ${flush ? "flush" : ""}`} id={id}>
      {(title || actions) && (
        <div className="card-head">
          {icon && <Icon name={icon} size={17} className="dim" />}
          {title && <h2>{title}</h2>}
          {actions && <div className="actions">{actions}</div>}
        </div>
      )}
      {desc && <p className="card-desc" style={flush ? { padding: "0 20px" } : undefined}>{desc}</p>}
      {children}
    </section>
  );
}

export function Stat({ icon, value, label, tone }) {
  return (
    <div className="stat">
      <div className={`stat-icon ${tone || ""}`}><Icon name={icon} size={19} /></div>
      <div>
        <div className="stat-value">{value}</div>
        <div className="stat-label">{label}</div>
      </div>
    </div>
  );
}

export const Badge = ({ tone, dot, children }) => (
  <span className={`badge ${tone || ""}`}>{dot && <span className="dot" />}{children}</span>
);

export function Toggle({ checked, onChange, disabled, label }) {
  return (
    <label className="toggle" title={label}>
      <input type="checkbox" checked={!!checked} disabled={disabled}
        onChange={(e) => onChange(e.target.checked)} aria-label={label} />
      <span />
    </label>
  );
}

export function Segmented({ value, options, onChange }) {
  return (
    <div className="segmented" role="radiogroup">
      {options.map((o) => (
        <button key={o.value} type="button" role="radio" aria-checked={value === o.value}
          className={value === o.value ? "active" : ""} onClick={() => onChange(o.value)}>
          {o.label}
        </button>
      ))}
    </div>
  );
}

export function Field({ label, hint, error, children }) {
  return (
    <div className="field">
      {label && <label>{label}</label>}
      {children}
      {error ? <div className="error">{error}</div> : hint && <div className="hint">{hint}</div>}
    </div>
  );
}

export function Notice({ tone, icon, children }) {
  return (
    <div className={`notice ${tone || ""}`}>
      <Icon name={icon || (tone === "warn" || tone === "bad" ? "alert" : "info")} size={17} />
      <div>{children}</div>
    </div>
  );
}

export function Empty({ title, children }) {
  return <div className="empty"><div className="big">{title}</div>{children}</div>;
}

export function SignalBars({ percent, quality }) {
  const filled = percent == null ? 0 : Math.max(1, Math.ceil((percent / 100) * 5));
  const color = quality === "excellent" || quality === "good" ? "var(--ok)"
    : quality === "fair" ? "var(--warn)" : "var(--bad)";
  return (
    <span className="signal" aria-label={`Signal ${percent ?? 0} %`}>
      {[0, 1, 2, 3, 4].map((i) => (
        <i key={i} style={{ height: 6 + i * 4, background: i < filled ? color : undefined }} />
      ))}
    </span>
  );
}

// ─── Modal ───────────────────────────────────────────────────────────────────

export function Modal({ title, children, footer, onClose }) {
  useEffect(() => {
    const onKey = (e) => e.key === "Escape" && onClose?.();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  return (
    <div className="backdrop" onMouseDown={(e) => e.target === e.currentTarget && onClose?.()}>
      <div className="modal" role="dialog" aria-modal="true" aria-label={title}>
        <div className="modal-head">
          <h3>{title}</h3>
          <Button variant="ghost" icon="x" onClick={onClose} style={{ marginLeft: "auto" }} aria-label="Schließen" />
        </div>
        <div className="modal-body">{children}</div>
        {footer && <div className="modal-foot">{footer}</div>}
      </div>
    </div>
  );
}

// ─── Toasts & Bestätigungen ──────────────────────────────────────────────────

const UiContext = createContext(null);
export const useUi = () => useContext(UiContext);

export function UiProvider({ children }) {
  const [toasts, setToasts] = useState([]);
  const [confirmState, setConfirmState] = useState(null);
  const idRef = useRef(0);

  const toast = useCallback((text, tone = "ok") => {
    const id = ++idRef.current;
    setToasts((t) => [...t, { id, text, tone }]);
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), tone === "bad" ? 6000 : 3200);
  }, []);

  const confirm = useCallback((opts) => new Promise((resolve) => {
    setConfirmState({ ...opts, resolve });
  }), []);

  const close = (result) => { confirmState?.resolve(result); setConfirmState(null); };

  return (
    <UiContext.Provider value={{ toast, confirm }}>
      {children}
      <div className="toasts" aria-live="polite">
        {toasts.map((t) => (
          <div key={t.id} className={`toast ${t.tone}`}>
            <Icon name={t.tone === "bad" ? "alert" : "check"} size={17} />
            <span>{t.text}</span>
          </div>
        ))}
      </div>
      {confirmState && (
        <Modal title={confirmState.title || "Bist du sicher?"} onClose={() => close(false)}
          footer={<>
            <Button onClick={() => close(false)}>Abbrechen</Button>
            <Button variant={confirmState.danger ? "danger" : "primary"} onClick={() => close(true)} autoFocus>
              {confirmState.confirmLabel || "OK"}
            </Button>
          </>}>
          <div className="muted">{confirmState.text}</div>
        </Modal>
      )}
    </UiContext.Provider>
  );
}

// ─── Hooks ───────────────────────────────────────────────────────────────────

/** Lädt Daten und lädt optional regelmäßig nach. */
export function useLoad(loader, deps = [], interval = 0) {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const loaderRef = useRef(loader);
  loaderRef.current = loader;

  const reload = useCallback(async () => {
    try {
      setData(await loaderRef.current());
      setError(null);
    } catch (e) {
      setError(e);
    }
  }, []);

  useEffect(() => {
    reload();
    if (!interval) return undefined;
    const t = setInterval(() => { if (!document.hidden) reload(); }, interval);
    return () => clearInterval(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [reload, interval, ...deps]);

  return { data, error, reload, setData };
}

// ─── Formatierung ────────────────────────────────────────────────────────────

export const fmtDateTime = (iso) => {
  if (!iso) return "–";
  const d = new Date(iso);
  return isNaN(d) ? iso : d.toLocaleString("de-DE", { dateStyle: "short", timeStyle: "medium" });
};

export const fmtRelative = (iso) => {
  if (!iso) return "nie";
  const diff = (Date.now() - new Date(iso).getTime()) / 1000;
  if (diff < 60) return "gerade eben";
  if (diff < 3600) return `vor ${Math.floor(diff / 60)} Min.`;
  if (diff < 86400) return `vor ${Math.floor(diff / 3600)} Std.`;
  return `vor ${Math.floor(diff / 86400)} Tagen`;
};

export const fmtBytes = (b) => {
  if (b == null) return "–";
  if (b < 1024) return `${b} B`;
  if (b < 1024 ** 2) return `${(b / 1024).toFixed(0)} KB`;
  if (b < 1024 ** 3) return `${(b / 1024 ** 2).toFixed(1)} MB`;
  return `${(b / 1024 ** 3).toFixed(1)} GB`;
};

export const CALL_STATUS = {
  accepted: { label: "Abgespielt", tone: "ok" },
  quiet: { label: "Ruhezeit", tone: "mute" },
  rejected: { label: "Abgelehnt", tone: "bad" },
  ignored: { label: "Ignoriert", tone: "mute" },
  cooldown: { label: "Sperrzeit", tone: "warn" },
  no_audio: { label: "Kein Audio", tone: "warn" },
  missing_file: { label: "Datei fehlt", tone: "warn" },
  stopped: { label: "Gestoppt", tone: "ok" },
  wrong_code: { label: "Falscher Code", tone: "bad" },
  no_code: { label: "Kein Code", tone: "mute" },
};

export const CallStatus = ({ status }) => {
  const s = CALL_STATUS[status] || { label: status, tone: "mute" };
  return <Badge tone={s.tone}>{s.label}</Badge>;
};
