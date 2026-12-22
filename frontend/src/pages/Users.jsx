import React, { useMemo, useState } from "react";
import { api } from "../api.js";
import {
  Badge, Button, Card, Empty, Field, Icon, Modal, Toggle, fmtRelative, useLoad, useUi,
} from "../components/ui.jsx";

export default function Users() {
  const { toast, confirm } = useUi();
  const users = useLoad(() => api.get("/users"), []);
  const audio = useLoad(() => api.get("/audio"), []);
  const [edit, setEdit] = useState(null);
  const [q, setQ] = useState("");

  const audioById = useMemo(() => Object.fromEntries((audio.data || []).map((a) => [a.id, a])), [audio.data]);
  const list = (users.data || []).filter((u) =>
    !q || `${u.name} ${u.phone} ${u.note || ""}`.toLowerCase().includes(q.toLowerCase()));

  const toggle = async (u) => {
    try { await api.patch(`/users/${u.id}/toggle`); users.reload(); }
    catch (e) { toast(e.message, "bad"); }
  };

  const remove = async (u) => {
    if (!await confirm({ title: "Nutzer löschen?", text: `„${u.name}“ (${u.phone}) wird gelöscht. Seine Anrufe werden danach als unbekannt behandelt.`, confirmLabel: "Löschen", danger: true })) return;
    await api.del(`/users/${u.id}`);
    toast("Nutzer gelöscht");
    users.reload();
  };

  return (
    <>
      <Card flush title={`Nutzer (${users.data?.length ?? 0})`} icon="users"
        actions={<>
          <div className="row" style={{ position: "relative" }}>
            <Icon name="search" size={15} className="dim" style={{ position: "absolute", left: 10 }} />
            <input className="input" style={{ paddingLeft: 32, width: 220 }} placeholder="Suchen …"
              value={q} onChange={(e) => setQ(e.target.value)} />
          </div>
          <Button variant="primary" icon="plus" onClick={() => setEdit({})}>Nutzer hinzufügen</Button>
        </>}>
        <div className="table-wrap" style={{ marginTop: 12 }}>
          <table className="table">
            <thead>
              <tr><th>Aktiv</th><th>Name</th><th>Rufnummer</th><th>Audio</th><th>Anrufe</th><th /></tr>
            </thead>
            <tbody>
              {list.map((u) => (
                <tr key={u.id} style={{ opacity: u.active ? 1 : 0.55 }}>
                  <td><Toggle checked={u.active} onChange={() => toggle(u)} label="Aktiv" /></td>
                  <td>
                    <div style={{ fontWeight: 600 }}>{u.name}</div>
                    {u.note && <div className="dim small">{u.note}</div>}
                    {u.has_pin && <Badge tone="mute">PIN</Badge>}
                  </td>
                  <td>
                    <div className="mono nowrap">{u.phone}</div>
                    {u.phone_normalized && u.phone_normalized !== u.phone &&
                      <div className="dim small mono nowrap">{u.phone_normalized}</div>}
                  </td>
                  <td>
                    {u.audio_ids.length ? (
                      <div className="chips">
                        {u.audio_ids.map((id) => <span key={id} className="chip on">{audioById[id]?.title || "?"}</span>)}
                      </div>
                    ) : <Badge tone="warn">keine Zuordnung</Badge>}
                  </td>
                  <td className="nowrap">
                    <div>{u.calls}</div>
                    <div className="dim small">{u.last_call ? fmtRelative(u.last_call) : "noch nie"}</div>
                  </td>
                  <td className="actions">
                    <Button size="sm" variant="ghost" icon="edit" onClick={() => setEdit(u)} aria-label="Bearbeiten" title="Bearbeiten" />
                    <Button size="sm" variant="ghost" icon="trash" onClick={() => remove(u)} aria-label="Löschen" />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {users.data && !list.length && (
            <Empty title={q ? "Keine Treffer" : "Noch keine Nutzer"}>
              {!q && "Lege Rufnummern an, die die Callbox auslösen dürfen."}
            </Empty>
          )}
        </div>
      </Card>
      {edit && (
        <UserDialog user={edit} audio={audio.data || []} onClose={() => setEdit(null)}
          onSaved={() => { setEdit(null); users.reload(); }} />
      )}
    </>
  );
}

function UserDialog({ user, audio, onClose, onSaved }) {
  const { toast } = useUi();
  const isNew = !user.id;
  const [form, setForm] = useState({
    name: user.name || "", phone: user.phone || "", note: user.note || "",
    active: user.active ?? true, audio_ids: user.audio_ids || [],
    pin: "", removePin: false,
  });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target ? e.target.value : e }));

  const toggleAudio = (id) => setForm((f) => ({
    ...f, audio_ids: f.audio_ids.includes(id) ? f.audio_ids.filter((x) => x !== id) : [...f.audio_ids, id],
  }));

  const save = async (e) => {
    e?.preventDefault();
    setBusy(true);
    setError("");
    try {
      const body = { name: form.name, phone: form.phone, note: form.note, active: !!form.active };
      if (form.pin) body.call_pin = form.pin;
      else if (form.removePin) body.call_pin = "";
      let id = user.id;
      if (isNew) id = (await api.post("/users", body)).id;
      else await api.put(`/users/${id}`, body);
      await api.put(`/users/${id}/audio`, { audio_ids: form.audio_ids });
      toast(isNew ? "Nutzer angelegt" : "Gespeichert");
      onSaved();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal title={isNew ? "Nutzer hinzufügen" : "Nutzer bearbeiten"} onClose={onClose}
      footer={<>
        <Button onClick={onClose}>Abbrechen</Button>
        <Button variant="primary" loading={busy} onClick={save} disabled={!form.name || !form.phone}>Speichern</Button>
      </>}>
      <form onSubmit={save} className="stack">
        <Field label="Name">
          <input className="input" value={form.name} onChange={set("name")} autoFocus placeholder="z. B. Max Mustermann" />
        </Field>
        <Field label="Rufnummer" error={error} hint="Beliebiges Format: 0170 1234567, +49 170 1234567 …">
          <input className={`input mono ${error ? "invalid" : ""}`} value={form.phone} onChange={set("phone")}
            placeholder="+49 170 1234567" inputMode="tel" />
        </Field>
        <Field label="Telefon-PIN für Steuercodes (optional)"
          hint={user.has_pin && !form.removePin
            ? "PIN ist gesetzt – leer lassen, um sie zu behalten."
            : "4–8 Ziffern. Nur nötig, wenn unter Einstellungen → Steuercodes eine PIN verlangt wird."}>
          <div className="row" style={{ flexWrap: "nowrap" }}>
            <input className="input mono" type="password" inputMode="numeric" autoComplete="new-password"
              maxLength={8} value={form.pin} placeholder={user.has_pin ? "••••" : ""}
              onChange={(e) => setForm((f) => ({ ...f, pin: e.target.value.replace(/\D/g, ""), removePin: false }))} />
            {user.has_pin && (
              <Button size="sm" variant="ghost" onClick={() => setForm((f) => ({ ...f, pin: "", removePin: !f.removePin }))}>
                {form.removePin ? "Behalten" : "PIN entfernen"}
              </Button>
            )}
          </div>
        </Field>
        <Field label="Notiz (optional)">
          <input className="input" value={form.note} onChange={set("note")} placeholder="z. B. Lieferant, Hausmeister" />
        </Field>
        <Field label="Abspielen bei Anruf" hint={audio.length ? "Mehrere Dateien werden nacheinander abgespielt." : "Noch keine Audiodateien hochgeladen."}>
          <div className="chips">
            {audio.map((a) => (
              <button type="button" key={a.id} className={`chip ${form.audio_ids.includes(a.id) ? "on" : ""}`}
                onClick={() => toggleAudio(a.id)}>
                {form.audio_ids.includes(a.id) && <Icon name="check" size={13} />}{a.title}
              </button>
            ))}
          </div>
        </Field>
        <div className="row">
          <Toggle checked={form.active} onChange={set("active")} label="Aktiv" />
          <span>Aktiv – darf die Callbox auslösen</span>
        </div>
        <button type="submit" hidden />
      </form>
    </Modal>
  );
}
