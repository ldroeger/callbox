import React, { useState } from "react";
import { api, token } from "../api.js";
import { Badge, Button, Card, Field, Notice, fmtBytes, fmtDateTime, fmtRelative, useLoad, useUi } from "../components/ui.jsx";

const fmtUptime = (s) => {
  if (s == null) return "–";
  const d = Math.floor(s / 86400), h = Math.floor((s % 86400) / 3600), m = Math.floor((s % 3600) / 60);
  return d ? `${d} T ${h} Std.` : h ? `${h} Std. ${m} Min.` : `${m} Min.`;
};

export default function System({ me }) {
  const sys = useLoad(() => api.get("/system"), [], 15000);
  const s = sys.data;
  const used = s ? s.disk_total - s.disk_free : 0;

  return (
    <>
      <div className="grid two">
        <Card title="Gerät" icon="cpu">
          {s && (
            <dl className="kv">
              <dt>Hostname</dt><dd className="mono">{s.hostname}</dd>
              {s.host_ip && <><dt>IP-Adresse</dt><dd className="mono">{s.host_ip}</dd></>}
              <dt>Version</dt><dd>Callbox {s.version}</dd>
              <dt>Laufzeit</dt><dd>{fmtUptime(s.uptime_sec)}</dd>
              {s.cpu_temp != null && <><dt>CPU-Temperatur</dt>
                <dd><Badge tone={s.cpu_temp > 75 ? "bad" : s.cpu_temp > 65 ? "warn" : "ok"}>{s.cpu_temp} °C</Badge></dd></>}
              <dt>Speicher</dt>
              <dd>
                <div className="progress" style={{ width: 200, marginTop: 7 }}>
                  <div style={{ width: `${(used / s.disk_total) * 100}%` }} />
                </div>
                <div className="dim small">{fmtBytes(s.disk_free)} frei von {fmtBytes(s.disk_total)}</div>
              </dd>
              <dt>Systemzeit</dt><dd>{fmtDateTime(s.time)}</dd>
            </dl>
          )}
        </Card>
        <Card title="Call-Engine & Modem" icon="antenna">
          {s && (
            <dl className="kv">
              <dt>Status</dt>
              <dd>{s.engine.alive ? <Badge tone="ok" dot>läuft</Badge> : <Badge tone="bad" dot>keine Rückmeldung</Badge>}</dd>
              <dt>Letztes Lebenszeichen</dt><dd>{fmtRelative(s.engine.heartbeat)}</dd>
              <dt>Gestartet</dt><dd>{fmtDateTime(s.engine.started_at)}</dd>
              <dt>Modem-Port</dt><dd className="mono">{s.modem_port || "–"}</dd>
              <dt>Zugriff</dt><dd>{{ hotspot: "nur über Hotspot", both: "Hotspot + LAN" }[s.access_mode] || "aus dem Netzwerk"}
                {s.lock_ssh ? " (SSH eingeschränkt)" : ""}</dd>
              <dt>Anschluss</dt><dd>{s.connection_mode === "gpio" ? "GPIO-UART" : s.connection_mode === "usb" ? "USB" : "–"}</dd>
              <dt>Audiogeräte</dt><dd>{s.engine.audio_devices.length ? s.engine.audio_devices.length : "–"}</dd>
            </dl>
          )}
          <p className="dim small" style={{ marginBottom: 0 }}>
            Modem-Port und Anschlussart werden bei der Installation festgelegt
            (<span className="mono">sudo bash /opt/callbox/scripts/reconfigure.sh</span>).
          </p>
        </Card>
      </div>
      <PasswordCard me={me} />
    </>
  );
}

function PasswordCard({ me }) {
  const { toast } = useUi();
  const [form, setForm] = useState({ current: "", user: "", pw: "", pw2: "" });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }));
  const mismatch = form.pw2 && form.pw !== form.pw2;

  const save = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const res = await api.post("/auth/password", {
        current_password: form.current, new_password: form.pw, new_username: form.user || undefined,
      });
      token.set(res.token);
      setForm({ current: "", user: "", pw: "", pw2: "" });
      toast("Zugangsdaten geändert");
      me.reload();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card title="Zugang zur Web-Oberfläche" icon="key">
      {me.data?.default_password && <Notice tone="warn">Es ist noch das Standardpasswort aktiv. Bitte jetzt ändern.</Notice>}
      {error && <Notice tone="bad">{error}</Notice>}
      <form onSubmit={save}>
        <div className="form-grid">
          <Field label="Benutzername" hint={`Aktuell: ${me.data?.username || "–"}`}>
            <input className="input" value={form.user} onChange={set("user")} placeholder={me.data?.username} autoComplete="username" />
          </Field>
          <Field label="Aktuelles Passwort">
            <input className="input" type="password" value={form.current} onChange={set("current")} autoComplete="current-password" />
          </Field>
          <Field label="Neues Passwort" hint="Mindestens 8 Zeichen">
            <input className="input" type="password" value={form.pw} onChange={set("pw")} autoComplete="new-password" />
          </Field>
          <Field label="Neues Passwort wiederholen" error={mismatch ? "Passwörter stimmen nicht überein" : ""}>
            <input className={`input ${mismatch ? "invalid" : ""}`} type="password" value={form.pw2} onChange={set("pw2")} autoComplete="new-password" />
          </Field>
        </div>
        <div className="row" style={{ marginTop: 16 }}>
          <Button variant="primary" type="submit" loading={busy}
            disabled={!form.current || form.pw.length < 8 || form.pw !== form.pw2}>Zugangsdaten speichern</Button>
        </div>
      </form>
    </Card>
  );
}
