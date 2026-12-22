import React, { useEffect, useRef, useState } from "react";
import { api } from "../api.js";
import {
  Badge, Button, Card, Empty, Field, Icon, Modal, fmtBytes, fmtDateTime, useLoad, useUi,
} from "../components/ui.jsx";

/** Vorhören im Browser: Datei mit Token laden und abspielen. */
function usePreview() {
  const { toast } = useUi();
  const audioRef = useRef(null);
  const [playing, setPlaying] = useState(null);

  const stop = () => {
    if (audioRef.current) {
      audioRef.current.pause();
      URL.revokeObjectURL(audioRef.current.src);
      audioRef.current = null;
    }
    setPlaying(null);
  };

  const play = async (key, path) => {
    if (playing === key) return stop();
    stop();
    try {
      const url = URL.createObjectURL(await api.blob(path));
      const el = new window.Audio(url);
      audioRef.current = el;
      el.onended = stop;
      setPlaying(key);
      await el.play();
    } catch (e) {
      stop();
      toast(e.message || "Wiedergabe im Browser nicht möglich", "bad");
    }
  };

  useEffect(() => stop, []); // eslint-disable-line react-hooks/exhaustive-deps
  return { playing, play };
}

export default function Audio({ status }) {
  const { toast, confirm } = useUi();
  const audio = useLoad(() => api.get("/audio"), []);
  const ann = useLoad(() => api.get("/announcement"), []);
  const preview = usePreview();
  const [upload, setUpload] = useState(false);
  const [rename, setRename] = useState(null);

  const playOnDevice = async (path, title) => {
    try {
      await api.post(path);
      toast(`„${title}“ wird auf der Callbox abgespielt`);
      setTimeout(status.reload, 1500);
    } catch (e) { toast(e.message, "bad"); }
  };

  const remove = async (a) => {
    const extra = a.users ? ` Sie ist ${a.users} Nutzer${a.users > 1 ? "n" : ""} zugeordnet.` : "";
    if (!await confirm({ title: "Audiodatei löschen?", text: `„${a.title}“ wird gelöscht.${extra}`, confirmLabel: "Löschen", danger: true })) return;
    await api.del(`/audio/${a.id}`);
    toast("Gelöscht");
    audio.reload();
  };

  return (
    <>
      <AnnouncementCard ann={ann} preview={preview} playOnDevice={playOnDevice} />

      <Card flush title="Audiodateien für den Lautsprecher" icon="speaker"
        desc="Diese Dateien spielt die Callbox lokal ab, wenn ein zugeordneter Nutzer anruft."
        actions={<Button variant="primary" icon="upload" onClick={() => setUpload(true)}>Hochladen</Button>}>
        <div className="table-wrap">
          <table className="table">
            <thead><tr><th>Bezeichnung</th><th>Datei</th><th>Nutzer</th><th /></tr></thead>
            <tbody>
              {(audio.data || []).map((a) => (
                <tr key={a.id}>
                  <td style={{ fontWeight: 600 }}>{a.title}</td>
                  <td>
                    <div className="mono small muted">{a.filename}</div>
                    <div className="dim small">
                      {a.exists ? fmtBytes(a.size) : <Badge tone="bad">Datei fehlt</Badge>} · {fmtDateTime(a.created_at)}
                    </div>
                  </td>
                  <td>{a.users ? <Badge>{a.users}</Badge> : <span className="dim">–</span>}</td>
                  <td className="actions">
                    <Button size="sm" variant="ghost" icon={preview.playing === a.id ? "stop" : "headphones"}
                      disabled={!a.exists} onClick={() => preview.play(a.id, `/audio/${a.id}/file`)}
                      title="Im Browser anhören">{preview.playing === a.id ? "Stopp" : "Anhören"}</Button>
                    <Button size="sm" variant="ghost" icon="play" disabled={!a.exists}
                      onClick={() => playOnDevice(`/audio/${a.id}/play`, a.title)} title="Über den Lautsprecher der Callbox">
                      Auf Callbox</Button>
                    <Button size="sm" variant="ghost" icon="edit" onClick={() => setRename(a)} aria-label="Umbenennen" />
                    <Button size="sm" variant="ghost" icon="trash" onClick={() => remove(a)} aria-label="Löschen" />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {audio.data && !audio.data.length && (
            <Empty title="Noch keine Audiodateien">MP3, WAV oder OGG hochladen, z. B. „Tor öffnen“ oder „Gong“.</Empty>
          )}
        </div>
      </Card>

      {upload && <UploadDialog onClose={() => setUpload(false)} onDone={() => { setUpload(false); audio.reload(); }} />}
      {rename && <RenameDialog item={rename} onClose={() => setRename(null)} onDone={() => { setRename(null); audio.reload(); }} />}
    </>
  );
}

function AnnouncementCard({ ann, preview, playOnDevice }) {
  const { toast, confirm } = useUi();
  const inputRef = useRef(null);
  const [busy, setBusy] = useState(false);
  const a = ann.data;

  const upload = async (file) => {
    if (!file) return;
    setBusy(true);
    try {
      const fd = new FormData();
      fd.append("file", file);
      await api.post("/announcement", fd);
      toast("Ansage gespeichert");
      ann.reload();
    } catch (e) { toast(e.message, "bad"); } finally {
      setBusy(false);
      inputRef.current.value = "";
    }
  };

  const remove = async () => {
    if (!await confirm({ title: "Ansage löschen?", text: "Anrufer hören danach nur noch kurz Stille.", confirmLabel: "Löschen", danger: true })) return;
    await api.del("/announcement");
    toast("Ansage gelöscht");
    ann.reload();
  };

  return (
    <Card title="Telefonansage" icon="phone"
      desc="Wird dem Anrufer in der Leitung vorgespielt, bevor aufgelegt wird – z. B. „Ihre Anfrage wurde registriert.“ Nur aktiv im Modus „Annehmen, Ansage abspielen“."
      actions={a?.exists ? <Badge tone="ok" dot>vorhanden</Badge> : <Badge tone="mute">keine Ansage</Badge>}>
      <div className="row">
        <input ref={inputRef} type="file" accept=".mp3,.wav,.ogg" hidden onChange={(e) => upload(e.target.files[0])} />
        <Button icon="upload" loading={busy} onClick={() => inputRef.current.click()}>
          {a?.exists ? "Ersetzen" : "Ansage hochladen"}
        </Button>
        {a?.exists && <>
          <Button variant="ghost" icon={preview.playing === "ann" ? "stop" : "headphones"}
            onClick={() => preview.play("ann", "/announcement/file")}>{preview.playing === "ann" ? "Stopp" : "Anhören"}</Button>
          <Button variant="ghost" icon="play" onClick={() => playOnDevice("/announcement/play", "Ansage")}>Auf Callbox</Button>
          <Button variant="ghost" icon="trash" onClick={remove}>Löschen</Button>
          <span className="dim small">{a.filename} · {fmtBytes(a.size)} · {fmtDateTime(a.updated_at)}</span>
        </>}
      </div>
    </Card>
  );
}

function UploadDialog({ onClose, onDone }) {
  const { toast } = useUi();
  const [title, setTitle] = useState("");
  const [file, setFile] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const pick = (f) => {
    setFile(f);
    if (f && !title) setTitle(f.name.replace(/\.[^.]+$/, "").replace(/[_-]+/g, " "));
  };

  const save = async () => {
    setBusy(true);
    setError("");
    try {
      const fd = new FormData();
      fd.append("title", title);
      fd.append("file", file);
      await api.post("/audio", fd);
      toast("Hochgeladen");
      onDone();
    } catch (e) { setError(e.message); } finally { setBusy(false); }
  };

  return (
    <Modal title="Audiodatei hochladen" onClose={onClose}
      footer={<>
        <Button onClick={onClose}>Abbrechen</Button>
        <Button variant="primary" loading={busy} disabled={!file || !title.trim()} onClick={save}>Hochladen</Button>
      </>}>
      <Field label="Datei" hint="MP3, WAV oder OGG, höchstens 50 MB" error={error}>
        <input className="input" type="file" accept=".mp3,.wav,.ogg" onChange={(e) => pick(e.target.files[0])} />
      </Field>
      <Field label="Bezeichnung">
        <input className="input" value={title} onChange={(e) => setTitle(e.target.value)} placeholder="z. B. Tor öffnen" />
      </Field>
      {file && <div className="dim small"><Icon name="info" size={13} /> {file.name} · {fmtBytes(file.size)}</div>}
    </Modal>
  );
}

function RenameDialog({ item, onClose, onDone }) {
  const { toast } = useUi();
  const [title, setTitle] = useState(item.title);
  const save = async () => {
    try { await api.put(`/audio/${item.id}`, { title }); toast("Umbenannt"); onDone(); }
    catch (e) { toast(e.message, "bad"); }
  };
  return (
    <Modal title="Umbenennen" onClose={onClose}
      footer={<><Button onClick={onClose}>Abbrechen</Button>
        <Button variant="primary" disabled={!title.trim()} onClick={save}>Speichern</Button></>}>
      <Field label="Bezeichnung">
        <input className="input" value={title} autoFocus onChange={(e) => setTitle(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && title.trim() && save()} />
      </Field>
    </Modal>
  );
}
