import React from "react";
import { api } from "../api.js";
import { Badge, Button, Card, Empty, Icon, useLoad, useUi } from "../components/ui.jsx";

export default function Matrix({ go }) {
  const { toast } = useUi();
  const data = useLoad(async () => {
    const [users, audio, matrix] = await Promise.all([api.get("/users"), api.get("/audio"), api.get("/matrix")]);
    return { users, audio, set: new Set(matrix.map((m) => `${m.user_id}-${m.audio_id}`)) };
  }, []);

  if (!data.data) return null;
  const { users, audio, set } = data.data;

  if (!users.length || !audio.length) {
    return (
      <Card title="Zuordnung" icon="grid">
        <Empty title="Noch nichts zuzuordnen">
          <div className="row" style={{ justifyContent: "center", marginTop: 10 }}>
            {!users.length && <Button onClick={() => go("users")} icon="users">Nutzer anlegen</Button>}
            {!audio.length && <Button onClick={() => go("audio")} icon="upload">Audio hochladen</Button>}
          </div>
        </Empty>
      </Card>
    );
  }

  const toggle = async (u, a) => {
    const key = `${u.id}-${a.id}`;
    const next = new Set(set);
    if (next.has(key)) next.delete(key); else next.add(key);
    data.setData({ ...data.data, set: next });
    try { await api.post("/matrix/toggle", { user_id: u.id, audio_id: a.id }); }
    catch (e) { toast(e.message, "bad"); data.reload(); }
  };

  return (
    <Card title="Wer löst was aus?" icon="grid"
      desc="Klick auf ein Feld ordnet die Audiodatei dem Nutzer zu. Mehrere Dateien pro Nutzer werden nacheinander abgespielt.">
      <div className="table-wrap">
        <table className="matrix">
          <thead>
            <tr>
              <th />
              {audio.map((a) => <th key={a.id}>{a.title}</th>)}
            </tr>
          </thead>
          <tbody>
            {users.map((u) => {
              const count = audio.filter((a) => set.has(`${u.id}-${a.id}`)).length;
              return (
                <tr key={u.id} style={{ opacity: u.active ? 1 : 0.5 }}>
                  <td className="who">
                    <div style={{ fontWeight: 600 }}>{u.name} {!u.active && <Badge tone="mute">inaktiv</Badge>}</div>
                    <div className="dim small mono">{u.phone}</div>
                    {u.active && !count && <div className="small" style={{ color: "var(--warn)" }}>keine Zuordnung</div>}
                  </td>
                  {audio.map((a) => {
                    const on = set.has(`${u.id}-${a.id}`);
                    return (
                      <td key={a.id} style={{ textAlign: "center" }}>
                        <button className={`cell ${on ? "on" : ""}`} onClick={() => toggle(u, a)}
                          title={`${u.name} → ${a.title}`} aria-pressed={on}>
                          <Icon name="check" size={18} stroke={2.6} />
                        </button>
                      </td>
                    );
                  })}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </Card>
  );
}
