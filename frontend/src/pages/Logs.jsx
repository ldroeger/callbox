import React, { useState } from "react";
import { api, download } from "../api.js";
import { Button, CALL_STATUS, CallStatus, Card, Empty, Icon, fmtDateTime, useLoad, useUi } from "../components/ui.jsx";

const RANGES = [
  { value: "", label: "Alle" }, { value: "1", label: "24 Std." }, { value: "7", label: "7 Tage" }, { value: "30", label: "30 Tage" },
];

export default function Logs() {
  const { toast, confirm } = useUi();
  const [status, setStatus] = useState("");
  const [days, setDays] = useState("");
  const [q, setQ] = useState("");

  const params = new URLSearchParams();
  if (status) params.set("status", status);
  if (days) params.set("days", days);
  if (q.trim()) params.set("q", q.trim());
  const query = params.toString();

  const logs = useLoad(() => api.get(`/logs?limit=500&${query}`), [query], 10000);

  const clear = async () => {
    if (!await confirm({ title: "Protokoll leeren?", text: "Alle Einträge werden endgültig gelöscht.", confirmLabel: "Alles löschen", danger: true })) return;
    await api.del("/logs");
    toast("Protokoll geleert");
    logs.reload();
  };

  const exportCsv = async () => {
    try { await download(`/logs/export?${query}`, `callbox-protokoll.csv`); }
    catch (e) { toast(e.message, "bad"); }
  };

  return (
    <Card flush title={`Anrufprotokoll${logs.data ? ` (${logs.data.length})` : ""}`} icon="list"
      actions={<>
        <Button icon="download" onClick={exportCsv}>CSV-Export</Button>
        <Button variant="danger" icon="trash" onClick={clear}>Leeren</Button>
      </>}>
      <div className="row" style={{ padding: "14px 20px 4px" }}>
        <div className="row" style={{ position: "relative" }}>
          <Icon name="search" size={15} className="dim" style={{ position: "absolute", left: 10 }} />
          <input className="input" style={{ paddingLeft: 32, width: 220 }} placeholder="Nummer oder Name …"
            value={q} onChange={(e) => setQ(e.target.value)} />
        </div>
        <select className="select" style={{ width: 170 }} value={status} onChange={(e) => setStatus(e.target.value)}>
          <option value="">Alle Ergebnisse</option>
          {Object.entries(CALL_STATUS).map(([k, v]) => <option key={k} value={k}>{v.label}</option>)}
        </select>
        <div className="segmented">
          {RANGES.map((r) => (
            <button key={r.value} className={days === r.value ? "active" : ""} onClick={() => setDays(r.value)}>{r.label}</button>
          ))}
        </div>
      </div>
      <div className="table-wrap" style={{ marginTop: 8 }}>
        <table className="table">
          <thead><tr><th>Zeitpunkt</th><th>Anrufer</th><th>Ergebnis</th><th>Abgespielt</th></tr></thead>
          <tbody>
            {(logs.data || []).map((l) => (
              <tr key={l.id}>
                <td className="nowrap muted">{fmtDateTime(l.call_time)}</td>
                <td>
                  <div>{l.user_name || <span className="dim">unbekannt</span>}</div>
                  <div className="mono small muted">{l.phone}</div>
                </td>
                <td><CallStatus status={l.status} /></td>
                <td className="muted">{l.audio_played || "–"}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {logs.data && !logs.data.length && <Empty title="Keine Einträge">{query ? "Filter anpassen." : "Noch keine Anrufe."}</Empty>}
      </div>
    </Card>
  );
}
