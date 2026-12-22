import React, { useState } from "react";
import { api } from "../api.js";
import {
  Badge, Button, CallStatus, Card, Empty, Field, Icon, Notice, SignalBars, Stat,
  fmtDateTime, fmtRelative, useLoad, useUi,
} from "../components/ui.jsx";

const QUALITY = { excellent: "Sehr gut", good: "Gut", fair: "Mittel", poor: "Schwach", no_signal: "Kein Signal" };
const SIM = {
  ready: ["Bereit", "ok"], pin_required: ["PIN erforderlich", "warn"], puk_required: ["PUK erforderlich", "bad"],
  not_inserted: ["Keine SIM-Karte", "bad"], phone_sim_pin_required: ["PIN erforderlich", "warn"],
};
const NET = {
  registered_home: ["Im Heimnetz", "ok"], registered_roaming: ["Roaming", "ok"], searching: ["Suche Netz …", "warn"],
  not_registered: ["Nicht registriert", "bad"], registration_denied: ["Abgewiesen", "bad"], unknown: ["Unbekannt", "mute"],
};

export default function Dashboard({ status, go }) {
  const s = status.data;
  const modem = useLoad(() => api.get("/modem").catch(() => null), [], 5000);
  const m = modem.data;

  const setup = s && [
    { done: s.users > 0, text: "Nutzer mit Telefonnummer anlegen", page: "users" },
    { done: s.audio_files > 0, text: "Audiodatei hochladen", page: "audio" },
    { done: s.users > 0 && s.unassigned_users === 0, text: "Jedem Nutzer eine Audiodatei zuordnen", page: "matrix" },
    { done: s.announcement, text: "Telefonansage hochladen (optional)", page: "audio" },
  ];
  const openSteps = setup?.filter((x) => !x.done) || [];

  return (
    <>
      <div className="grid stats">
        <Stat icon="phone" value={s?.calls_today ?? "–"} label="Anrufe heute" />
        <Stat icon="users" value={s ? `${s.active_users}/${s.users}` : "–"} label="Aktive Nutzer" tone="ok" />
        <Stat icon="speaker" value={s?.audio_files ?? "–"} label="Audiodateien" />
        <Stat icon="antenna" tone={!m?.connected ? "bad" : m?.signal_quality === "poor" ? "warn" : "ok"}
          value={m?.signal_percent != null ? `${m.signal_percent} %` : "–"}
          label={m?.connected ? `Signal · ${QUALITY[m.signal_quality] || "–"}` : "Modem getrennt"} />
      </div>

      {s && s.unassigned_users > 0 && (
        <Notice tone="warn">
          {s.unassigned_users === 1 ? "Ein aktiver Nutzer hat" : `${s.unassigned_users} aktive Nutzer haben`} keine
          Audiodatei. Ihre Anrufe werden aufgelegt, ohne dass etwas abgespielt wird.{" "}
          <a href="#/matrix">Zuordnung öffnen</a>
        </Notice>
      )}

      <div className="grid two">
        <ModemCard m={m} reload={modem.reload} />
        <Card title="Anrufe – letzte 14 Tage" icon="clock">
          <Chart days={s?.per_day || []} />
          <div className="legend"><span><i style={{ background: "var(--accent-2)" }} />abgespielt</span>
            <span><i style={{ background: "#475569" }} />abgelehnt / sonstige</span></div>
        </Card>
      </div>

      <div className="grid two">
        <Card title="Letzte Anrufe" icon="list" flush
          actions={<Button size="sm" variant="ghost" onClick={() => go("logs")}>Alle anzeigen</Button>}>
          {s?.recent_calls?.length ? (
            <div className="table-wrap" style={{ marginTop: 8 }}>
              <table className="table">
                <tbody>
                  {s.recent_calls.map((c) => (
                    <tr key={c.id}>
                      <td>
                        <div>{c.user_name || <span className="mono">{c.phone}</span>}</div>
                        {c.user_name && <div className="dim small mono">{c.phone}</div>}
                      </td>
                      <td><CallStatus status={c.status} /></td>
                      <td className="dim small nowrap" title={fmtDateTime(c.call_time)}>{fmtRelative(c.call_time)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : <Empty title="Noch keine Anrufe">Sobald jemand anruft, erscheint er hier.</Empty>}
        </Card>

        {openSteps.length > 0 ? (
          <Card title="Einrichtung" icon="check" desc="Diese Schritte fehlen noch, damit die Callbox vollständig arbeitet.">
            <div className="stack">
              {setup.map((step) => (
                <div key={step.text} className="row">
                  <Icon name={step.done ? "check" : "info"} size={17}
                    style={{ color: step.done ? "var(--ok)" : "var(--text-3)" }} />
                  <span className={step.done ? "dim" : ""} style={{ textDecoration: step.done ? "line-through" : "none" }}>
                    {step.text}
                  </span>
                  {!step.done && <Button size="sm" variant="ghost" style={{ marginLeft: "auto" }}
                    onClick={() => go(step.page)}>Öffnen</Button>}
                </div>
              ))}
            </div>
          </Card>
        ) : (
          <HotspotCard />
        )}
      </div>
      {openSteps.length > 0 && <HotspotCard />}
    </>
  );
}

function Chart({ days }) {
  const max = Math.max(1, ...days.map((d) => d.accepted + d.other));
  return (
    <div className="bars">
      {days.map((d) => {
        const date = new Date(d.date);
        return (
          <div className="col" key={d.date}>
            <div className="tip">{date.toLocaleDateString("de-DE", { weekday: "short", day: "2-digit", month: "2-digit" })}:
              {" "}{d.accepted} abgespielt, {d.other} sonstige</div>
            <div className="seg b" style={{ height: `${(d.other / max) * 100}%` }} />
            <div className="seg a" style={{ height: `${(d.accepted / max) * 100}%` }} />
            <div className="lbl">{date.getDate()}.</div>
          </div>
        );
      })}
    </div>
  );
}

function ModemCard({ m, reload }) {
  if (!m) {
    return <Card title="Modem & Mobilfunk" icon="antenna"><Empty title="Noch keine Daten vom Modem" /></Card>;
  }
  const sim = SIM[m.sim_status] || [m.sim_status || "–", "mute"];
  const net = NET[m.network_status] || ["–", "mute"];
  const needsPin = m.sim_status === "pin_required" || m.sim_status === "phone_sim_pin_required";
  return (
    <Card title="Modem & Mobilfunk" icon="antenna"
      actions={m.connected ? <Badge tone="ok" dot>Verbunden</Badge> : <Badge tone="bad" dot>Getrennt</Badge>}>
      <dl className="kv">
        <dt>Signal</dt>
        <dd className="row" style={{ gap: 8 }}>
          <SignalBars percent={m.signal_percent} quality={m.signal_quality} />
          {QUALITY[m.signal_quality] || "–"}{m.signal_raw != null && <span className="dim small">({m.signal_raw}/31)</span>}
        </dd>
        <dt>Netz</dt>
        <dd><Badge tone={net[1]}>{net[0]}</Badge> {m.operator && <span className="muted">{m.operator}</span>}</dd>
        <dt>SIM-Karte</dt>
        <dd><Badge tone={sim[1]}>{sim[0]}</Badge></dd>
        <dt>Aktualisiert</dt>
        <dd className="dim">{fmtRelative(m.last_updated)}</dd>
      </dl>
      {needsPin && <PinEntry onDone={reload} />}
    </Card>
  );
}

function PinEntry({ onDone }) {
  const { toast } = useUi();
  const [pin, setPin] = useState("");
  const [busy, setBusy] = useState(false);

  const submit = async () => {
    setBusy(true);
    try {
      await api.post("/modem/pin", { pin });
      for (let i = 0; i < 10; i++) {
        await new Promise((r) => setTimeout(r, 1500));
        const res = await api.get("/modem/pin/status");
        if (res.processed && res.result) {
          if (res.result === "ok") { toast("PIN akzeptiert"); setPin(""); onDone(); }
          else if (res.result === "error") toast("PIN falsch oder abgelehnt", "bad");
          else toast("Unklare Antwort vom Modem – Status prüfen", "bad");
          return;
        }
      }
      toast("Keine Antwort von der Call-Engine", "bad");
    } catch (e) {
      toast(e.message, "bad");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div style={{ marginTop: 16 }}>
      <Notice tone="warn">Die SIM-Karte wartet auf die PIN. Tipp: Für den Dauerbetrieb die PIN-Abfrage der SIM deaktivieren.</Notice>
      <div className="row">
        <input className="input" style={{ maxWidth: 160 }} type="password" inputMode="numeric" placeholder="SIM-PIN"
          value={pin} onChange={(e) => setPin(e.target.value.replace(/\D/g, "").slice(0, 8))}
          onKeyDown={(e) => e.key === "Enter" && pin.length >= 4 && submit()} />
        <Button variant="primary" icon="key" loading={busy} disabled={pin.length < 4} onClick={submit}>PIN senden</Button>
      </div>
    </div>
  );
}

function Secret({ value }) {
  const [show, setShow] = useState(false);
  if (!value) return "–";
  return (
    <span className="row" style={{ gap: 6, flexWrap: "nowrap" }}>
      <span className="mono">{show ? value : "••••••••••••"}</span>
      <Button size="sm" variant="ghost" onClick={() => setShow(!show)}>{show ? "Verbergen" : "Anzeigen"}</Button>
    </span>
  );
}

function randomPassword() {
  const chars = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnpqrstuvwxyz23456789";
  const buf = new Uint32Array(16);
  crypto.getRandomValues(buf);
  return Array.from(buf, (n) => chars[n % chars.length]).join("");
}

function HotspotPassword({ onDone }) {
  const { toast } = useUi();
  const [open, setOpen] = useState(false);
  const [pw, setPw] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  if (!open) {
    return <Button size="sm" variant="ghost" onClick={() => { setOpen(true); setPw(""); setError(""); }}>Passwort ändern</Button>;
  }
  const save = async (e) => {
    e.preventDefault();
    if (pw.length < 12) return setError("Mindestens 12 Zeichen");
    if (!window.confirm("Hotspot-Passwort ändern? Der Hotspot startet neu – alle verbundenen Geräte "
      + "(auch dieses, falls es über den Hotspot verbunden ist) müssen sich mit dem neuen Passwort anmelden.")) return;
    setBusy(true);
    setError("");
    try {
      await api.put("/hotspot/password", { password: pw });
      toast("Hotspot-Passwort geändert");
      setOpen(false);
      onDone();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <form className="stack" onSubmit={save} style={{ marginBottom: 12 }}>
      <Field label="Neues Hotspot-Passwort" error={error}
        hint="12–63 Zeichen, ohne Leerzeichen, Anführungszeichen, \\, $ und `. Bitte notieren – es steht danach auch in der Dokumentation.">
        <div className="row" style={{ flexWrap: "nowrap" }}>
          <input className="input mono" value={pw} maxLength={63} autoComplete="off"
            onChange={(e) => setPw(e.target.value.trim())} />
          <Button size="sm" variant="ghost" onClick={() => setPw(randomPassword())}>Zufällig</Button>
        </div>
      </Field>
      <div className="row">
        <Button type="submit" loading={busy}>Speichern</Button>
        <Button variant="ghost" onClick={() => setOpen(false)}>Abbrechen</Button>
      </div>
    </form>
  );
}

function HotspotCard() {
  const { toast } = useUi();
  const hs = useLoad(() => api.get("/hotspot").catch(() => null), [], 10000);
  const [busy, setBusy] = useState(false);
  const h = hs.data;
  if (!h?.configured) return null;

  const toggle = async () => {
    setBusy(true);
    try {
      await api.post(h.active ? "/hotspot/stop" : "/hotspot/start");
      toast(h.active ? "Hotspot gestoppt" : "Hotspot gestartet");
      hs.reload();
    } catch (e) {
      toast(e.message, "bad");
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card title="WLAN-Hotspot" icon="wifi"
      actions={h.active ? <Badge tone="ok" dot>Aktiv</Badge> : <Badge tone="mute">Aus</Badge>}>
      <dl className="kv">
        <dt>WLAN-Name</dt><dd>{h.ssid || "–"}</dd>
        <dt>Passwort</dt><dd><Secret value={h.password} /></dd>
        <dt>Adresse</dt><dd className="mono">http://{h.ip}:3000</dd>
      </dl>
      <HotspotPassword onDone={hs.reload} />
      {h.access_mode === "hotspot" || h.access_mode === "both" ? (
        <p className="dim small">
          <Icon name="shield" size={14} /> Fester Zugang vor Ort – immer an.{" "}
          {h.access_mode === "both"
            ? "Zusätzlich ist die Oberfläche über das LAN-Kabel erreichbar, alle anderen Wege sind gesperrt."
            : "Die Oberfläche ist nur aus diesem WLAN erreichbar, nicht aus dem Schul-/LAN-Netz."}
        </p>
      ) : (
        <>
          <p className="dim small">Startet automatisch, wenn kein bekanntes WLAN erreichbar ist.</p>
          <Button loading={busy} onClick={toggle} variant={h.active ? "danger" : undefined}>
            {h.active ? "Hotspot stoppen" : "Hotspot starten"}
          </Button>
        </>
      )}
    </Card>
  );
}
