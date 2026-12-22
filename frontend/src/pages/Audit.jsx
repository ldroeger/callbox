import React, { useState } from "react";
import { api, download } from "../api.js";
import { Badge, Button, Card, Empty, Icon, Notice, fmtDateTime, useLoad, useUi } from "../components/ui.jsx";

const RANGES = [
  { value: "", label: "Alle" }, { value: "7", label: "7 Tage" }, { value: "30", label: "30 Tage" }, { value: "365", label: "1 Jahr" },
];
const DOC_RANGES = [30, 90, 365];

export default function Audit() {
  const { toast } = useUi();
  const [days, setDays] = useState("");
  const [q, setQ] = useState("");
  const [docDays, setDocDays] = useState(90);
  const [busy, setBusy] = useState(false);

  const params = new URLSearchParams();
  if (days) params.set("days", days);
  if (q.trim()) params.set("q", q.trim());
  const query = params.toString();
  const rows = useLoad(() => api.get(`/audit?limit=1000&${query}`), [query], 15000);

  const exportCsv = async () => {
    try { await download(`/audit/export?${query}`, "callbox-audit.csv"); }
    catch (e) { toast(e.message, "bad"); }
  };

  const makeDoc = async () => {
    // Fenster sofort öffnen (sonst blockiert der Popup-Blocker), Inhalt nachladen
    const win = window.open("", "_blank");
    setBusy(true);
    try {
      const blob = await api.blob(`/report?days=${docDays}`);
      const url = URL.createObjectURL(new Blob([blob], { type: "text/html" }));
      if (win) win.location.href = url;
      else window.location.href = url;
      setTimeout(() => URL.revokeObjectURL(url), 60000);
      rows.reload();
    } catch (e) {
      win?.close();
      toast(e.message, "bad");
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <Card title="Anlagendokumentation" icon="file">
        <p className="dim" style={{ marginTop: 0 }}>
          Druckfertige Dokumentation mit Konfiguration, berechtigten Rufnummern, Audio und Zuordnungen,
          Zugriffsart, Überwachung, Anrufen, Audit-Protokoll und Feldern für Prüfvermerk und Unterschrift.
          Im Browser über „Drucken“ als PDF speichern.
        </p>
        <div className="row">
          <span className="dim">Zeitraum</span>
          <div className="segmented">
            {DOC_RANGES.map((d) => (
              <button key={d} className={docDays === d ? "active" : ""} onClick={() => setDocDays(d)}>
                {d === 365 ? "1 Jahr" : `${d} Tage`}
              </button>
            ))}
          </div>
          <Button variant="primary" icon="file" loading={busy} onClick={makeDoc}>Dokumentation erzeugen</Button>
        </div>
      </Card>

      <Card flush title={`Audit-Protokoll${rows.data ? ` (${rows.data.length})` : ""}`} icon="shield"
        actions={<Button icon="download" onClick={exportCsv}>CSV-Export</Button>}>
        <div style={{ padding: "14px 20px 0" }}>
          <Notice>Jede Änderung, Anmeldung, Testwiedergabe und SMS-Meldung wird hier festgehalten.
            Einträge können nicht gelöscht werden.</Notice>
        </div>
        <div className="row" style={{ padding: "4px 20px 4px" }}>
          <div className="row" style={{ position: "relative" }}>
            <Icon name="search" size={15} className="dim" style={{ position: "absolute", left: 10 }} />
            <input className="input" style={{ paddingLeft: 32, width: 240 }} placeholder="Benutzer, Aktion, Details …"
              value={q} onChange={(e) => setQ(e.target.value)} />
          </div>
          <div className="segmented">
            {RANGES.map((r) => (
              <button key={r.value} className={days === r.value ? "active" : ""} onClick={() => setDays(r.value)}>{r.label}</button>
            ))}
          </div>
        </div>
        <div className="table-wrap" style={{ marginTop: 8 }}>
          <table className="table">
            <thead><tr><th>Zeitpunkt</th><th>Benutzer</th><th>Aktion</th><th>Details</th><th>Adresse</th></tr></thead>
            <tbody>
              {rows.data?.map((r) => (
                <tr key={r.id}>
                  <td style={{ whiteSpace: "nowrap" }}>{fmtDateTime(r.time)}</td>
                  <td>{r.source === "engine" ? <Badge tone="mute">System</Badge> : r.actor || "–"}</td>
                  <td style={{ color: r.action.includes("fehlgeschlagen") || r.action.includes("verloren") ? "var(--bad)" : undefined }}>
                    {r.action}
                  </td>
                  <td className="small" style={{ maxWidth: 420, overflowWrap: "anywhere" }}>{r.detail || "–"}</td>
                  <td className="mono small">{r.ip || "–"}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {rows.data && !rows.data.length && <Empty icon="shield" title="Keine Einträge" />}
        </div>
      </Card>
    </>
  );
}
