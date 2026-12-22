import React, { useEffect, useState } from "react";
import { api, setUnauthorizedHandler, token } from "./api.js";
import { Badge, Button, Icon, Notice, useLoad } from "./components/ui.jsx";
import Login from "./pages/Login.jsx";
import Dashboard from "./pages/Dashboard.jsx";
import Users from "./pages/Users.jsx";
import Audio from "./pages/Audio.jsx";
import Matrix from "./pages/Matrix.jsx";
import Logs from "./pages/Logs.jsx";
import Settings from "./pages/Settings.jsx";
import System from "./pages/System.jsx";
import Audit from "./pages/Audit.jsx";

const PAGES = [
  { id: "dashboard", label: "Übersicht", icon: "dashboard", sub: "Status und letzte Anrufe", C: Dashboard },
  { id: "users", label: "Nutzer", icon: "users", sub: "Wer anrufen darf", C: Users },
  { id: "audio", label: "Audio", icon: "speaker", sub: "Ansage und Audiodateien", C: Audio },
  { id: "matrix", label: "Zuordnung", icon: "grid", sub: "Welcher Nutzer was auslöst", C: Matrix },
  { id: "logs", label: "Protokoll", icon: "list", sub: "Alle Anrufe", C: Logs },
  { id: "settings", label: "Einstellungen", icon: "gear", sub: "Verhalten, Wiedergabe, Ruhezeiten", C: Settings },
  { id: "audit", label: "Audit & Doku", icon: "shield", sub: "Änderungsprotokoll und Anlagendokumentation", C: Audit },
  { id: "system", label: "System", icon: "server", sub: "Gerät, Zugang, Netzwerk", C: System },
];

const pageFromHash = () => {
  const id = window.location.hash.replace("#/", "").split("/")[0];
  return PAGES.find((p) => p.id === id) ? id : "dashboard";
};

export default function App() {
  const [authed, setAuthed] = useState(!!token.get());
  const [page, setPage] = useState(pageFromHash);
  const [menuOpen, setMenuOpen] = useState(false);
  const pub = useLoad(() => api.get("/public"), []);

  useEffect(() => { setUnauthorizedHandler(() => setAuthed(false)); }, []);
  useEffect(() => {
    const onHash = () => setPage(pageFromHash());
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  const deviceName = pub.data?.device_name || "Callbox";
  useEffect(() => { document.title = deviceName; }, [deviceName]);

  if (!authed) return <Login deviceName={deviceName} onLogin={() => setAuthed(true)} />;
  return <Shell page={page} menuOpen={menuOpen} setMenuOpen={setMenuOpen}
    deviceName={deviceName} version={pub.data?.version} reloadPublic={pub.reload}
    onLogout={() => { token.clear(); setAuthed(false); }} />;
}

function Shell({ page, menuOpen, setMenuOpen, deviceName, version, reloadPublic, onLogout }) {
  const current = PAGES.find((p) => p.id === page);
  const status = useLoad(() => api.get("/status"), [], 5000);
  const me = useLoad(() => api.get("/auth/me"), []);
  const engine = status.data?.engine;
  const modem = status.data?.modem;
  const modemReady = modem?.connected && modem.sim_status === "ready"
    && ["registered_home", "registered_roaming"].includes(modem.network_status);

  const go = (id) => { window.location.hash = `#/${id}`; setMenuOpen(false); window.scrollTo(0, 0); };
  const Page = current.C;

  return (
    <div className="shell">
      <aside className={`sidebar ${menuOpen ? "open" : ""}`}>
        <div className="brand">
          <div className="brand-logo"><Icon name="phone" size={18} /></div>
          <div>
            <div className="brand-name">{deviceName}</div>
            <div className="brand-sub">Callbox {version ? `v${version}` : ""}</div>
          </div>
        </div>
        <nav className="nav">
          {PAGES.map((p) => (
            <button key={p.id} className={p.id === page ? "active" : ""} onClick={() => go(p.id)}>
              <Icon name={p.icon} size={17} />{p.label}
              {p.id === "users" && status.data && <span className="count">{status.data.users}</span>}
              {p.id === "audio" && status.data && <span className="count">{status.data.audio_files}</span>}
            </button>
          ))}
        </nav>
        <div className="sidebar-foot stack">
          <div className="row small">
            {engine?.alive
              ? <Badge tone="ok" dot>Engine läuft</Badge>
              : <Badge tone="bad" dot>Engine offline</Badge>}
          </div>
          {status.data && (
            <div className="row small">
              {!modem?.connected
                ? <Badge tone="bad" dot>Modem getrennt</Badge>
                : !modemReady
                  ? <Badge tone="warn" dot>Modem: {modem.sim_status !== "ready" ? "SIM nicht bereit" : "kein Netz"}</Badge>
                  : <Badge tone="ok" dot>Modem · {modem.operator || "Netz"} · {modem.signal_percent ?? "–"} %</Badge>}
            </div>
          )}
          <Button variant="ghost" icon="logout" onClick={onLogout} style={{ justifyContent: "flex-start" }}>
            Abmelden {me.data && <span className="dim">({me.data.username})</span>}
          </Button>
        </div>
      </aside>
      {menuOpen && <div className="backdrop" style={{ zIndex: 20 }} onClick={() => setMenuOpen(false)} />}

      <main className="main">
        <header className="topbar">
          <Button variant="ghost" icon="menu" className="menu-btn" onClick={() => setMenuOpen(true)} aria-label="Menü" />
          <div>
            <h1>{current.label}</h1>
            <div className="sub">{current.sub}</div>
          </div>
          {engine?.now_playing && (
            <div className="row" style={{ marginLeft: "auto" }}>
              <Badge tone="ok"><Icon name="speaker" size={13} /> {engine.now_playing.title}</Badge>
              <Button size="sm" icon="stop" onClick={() => api.post("/engine/stop").then(status.reload)}>Stopp</Button>
            </div>
          )}
        </header>
        <div className="content">
          {me.data?.default_password && page !== "system" && (
            <Notice tone="warn">
              Es ist noch das Standardpasswort aktiv.{" "}
              <a href="#/system" onClick={() => go("system")}>Jetzt unter „System“ ändern</a>.
            </Notice>
          )}
          {status.data && !engine?.alive && (
            <Notice tone="bad">
              Die Call-Engine meldet sich nicht. Anrufe werden gerade nicht verarbeitet.
              Prüfen mit <span className="mono">docker compose logs call-engine</span>.
            </Notice>
          )}
          {status.data && engine?.alive && !modemReady && (
            <Notice tone="bad">
              {!modem?.connected
                ? "Das Modem ist nicht verbunden – Anrufe und SMS sind gerade nicht möglich."
                : modem.sim_status !== "ready"
                  ? "Die SIM-Karte ist nicht bereit (PIN?) – Anrufe und SMS sind gerade nicht möglich."
                  : "Das Modem ist in keinem Mobilfunknetz eingebucht – Anrufe und SMS sind gerade nicht möglich."}{" "}
              <a href="#/dashboard" onClick={() => go("dashboard")}>Details in der Übersicht</a>.
            </Notice>
          )}
          <Page status={status} go={go} reloadPublic={reloadPublic} me={me} />
        </div>
      </main>
    </div>
  );
}
