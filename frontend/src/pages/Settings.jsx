import React, { useEffect, useMemo, useState } from "react";
import { api } from "../api.js";
import { Button, Card, Icon, Notice, Segmented, Toggle, useLoad, useUi } from "../components/ui.jsx";

export default function Settings({ reloadPublic }) {
  const { toast } = useUi();
  const res = useLoad(() => api.get("/settings"), []);
  const [draft, setDraft] = useState(null);
  const [errors, setErrors] = useState({});
  const [busy, setBusy] = useState(false);

  useEffect(() => { if (res.data && !draft) setDraft(res.data.values); }, [res.data, draft]);

  const saved = res.data?.values;
  const changed = useMemo(() => {
    if (!draft || !saved) return [];
    return Object.keys(draft).filter((k) => JSON.stringify(draft[k]) !== JSON.stringify(saved[k]));
  }, [draft, saved]);

  // Ungespeicherte Änderungen beim Verlassen der Seite melden
  useEffect(() => {
    if (!changed.length) return undefined;
    const warn = (e) => { e.preventDefault(); e.returnValue = ""; };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [changed.length]);

  if (!res.data || !draft) return null;
  const { groups, schema, audio_devices: devices } = res.data;

  const set = (key, value) => {
    setDraft((d) => ({ ...d, [key]: value }));
    setErrors((e) => ({ ...e, [key]: undefined }));
  };

  const save = async () => {
    setBusy(true);
    try {
      const values = Object.fromEntries(changed.map((k) => [k, draft[k]]));
      const out = await api.put("/settings", { values });
      res.setData({ ...res.data, values: out.values });
      setDraft(out.values);
      setErrors({});
      toast("Einstellungen gespeichert – sofort aktiv");
      if (values.device_name) reloadPublic?.();
    } catch (e) {
      if (e.fields) setErrors(e.fields);
      toast(e.message, "bad");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="settings-layout">
      <nav className="settings-nav">
        {groups.map((g) => (
          <a key={g.id} href={`#/settings/${g.id}`} onClick={(e) => {
            e.preventDefault();
            document.getElementById(`group-${g.id}`)?.scrollIntoView({ behavior: "smooth", block: "start" });
          }}><Icon name={g.icon} size={16} />{g.label}</a>
        ))}
      </nav>
      <div>
        <Notice>Änderungen wirken sofort nach dem Speichern – ein Neustart ist nicht nötig.</Notice>
        {groups.map((g) => (
          <Card key={g.id} id={`group-${g.id}`} title={g.label} icon={g.icon}>
            {schema.filter((s) => s.group === g.id).map((spec) => {
              const disabled = (g.id === "quiet" && spec.key !== "quiet_enabled" && !draft.quiet_enabled)
                || (["alive_day", "alive_time"].includes(spec.key) && !draft.alive_enabled)
                || (g.id === "codes" && spec.key !== "dtmf_enabled" && !draft.dtmf_enabled)
                || (spec.key === "answer_mode" && draft.dtmf_enabled);
              return (
                <div key={spec.key} className={`setting ${changed.includes(spec.key) ? "changed" : ""}`}
                  style={{ opacity: disabled ? 0.5 : 1 }}>
                  <div>
                    <div className="label">{spec.label}</div>
                    {spec.help && <div className="help">{spec.help}</div>}
                    {errors[spec.key] && <div className="small" style={{ color: "var(--bad)", marginTop: 4 }}>{errors[spec.key]}</div>}
                  </div>
                  <div className="control">
                    <Control spec={spec} value={draft[spec.key]} onChange={(v) => set(spec.key, v)}
                      devices={devices} disabled={disabled} invalid={!!errors[spec.key]} />
                  </div>
                </div>
              );
            })}
            {g.id === "monitor" && <MonitorPanel unsaved={changed.includes("admin_numbers")} />}
          </Card>
        ))}

        {changed.length > 0 && (
          <div className="savebar">
            <Icon name="info" size={17} style={{ color: "var(--warn)" }} />
            <span>{changed.length === 1 ? "1 ungespeicherte Änderung" : `${changed.length} ungespeicherte Änderungen`}</span>
            <div style={{ marginLeft: "auto" }} className="row">
              <Button variant="ghost" onClick={() => { setDraft(saved); setErrors({}); }}>Verwerfen</Button>
              <Button variant="primary" icon="check" loading={busy} onClick={save}>Speichern</Button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

function Control({ spec, value, onChange, devices, disabled, invalid }) {
  const cls = `input ${invalid ? "invalid" : ""}`;
  switch (spec.type) {
    case "bool":
      return <Toggle checked={value} onChange={onChange} disabled={disabled} label={spec.label} />;

    case "select":
      if (spec.options.length <= 4 && spec.options.every((o) => o.label.length < 14)) {
        return <Segmented value={value} options={spec.options} onChange={onChange} />;
      }
      return (
        <select className="select" value={value} disabled={disabled} onChange={(e) => onChange(e.target.value)}>
          {spec.options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
        </select>
      );

    case "number":
      return (
        <div className="row" style={{ flexWrap: "nowrap" }}>
          <input className={cls} type="number" style={{ width: 120, textAlign: "right" }}
            min={spec.min} max={spec.max} step={spec.step} value={value ?? ""} disabled={disabled}
            onChange={(e) => onChange(e.target.value === "" ? "" : Number(e.target.value))} />
          {spec.unit && <span className="dim" style={{ minWidth: 34 }}>{spec.unit}</span>}
        </div>
      );

    case "range":
      return (
        <div className="row" style={{ flexWrap: "nowrap", width: "100%" }}>
          <input type="range" min={spec.min} max={spec.max} step={spec.step} value={value}
            disabled={disabled} onChange={(e) => onChange(Number(e.target.value))} />
          <span className="mono" style={{ minWidth: 52, textAlign: "right" }}>{value} {spec.unit}</span>
        </div>
      );

    case "time":
      return <input className={cls} type="time" style={{ width: 130 }} value={value} disabled={disabled}
        onChange={(e) => onChange(e.target.value)} />;

    case "audio_device": {
      const list = devices?.length ? devices : [{ value: "default", label: "Standardgerät (default)" }];
      const known = list.some((d) => d.value === value);
      return (
        <select className="select" value={value} disabled={disabled} onChange={(e) => onChange(e.target.value)}>
          {!known && <option value={value}>{value} (aktuell)</option>}
          {list.map((d) => <option key={d.value} value={d.value}>{d.label}</option>)}
        </select>
      );
    }

    case "phone_list":
      return <textarea className={cls} rows={2} style={{ width: "100%", resize: "vertical" }}
        placeholder="0170 1234567, +49 171 7654321" value={value ?? ""} disabled={disabled}
        onChange={(e) => onChange(e.target.value)} />;

    default:
      return <input className={cls} value={value ?? ""} disabled={disabled} onChange={(e) => onChange(e.target.value)} />;
  }
}

const KIND = { alive: "Lebenszeichen", test: "Test-Meldung", restart: "Neustart-Meldung" };

function MonitorPanel({ unsaved }) {
  const { toast } = useUi();
  const sys = useLoad(() => api.get("/system"), []);
  const [busy, setBusy] = useState(false);
  const last = sys.data?.engine?.alive_last;

  const sendTest = async () => {
    setBusy(true);
    try {
      const { command_id: id } = await api.post("/monitor/test-sms");
      let result = null;
      for (let i = 0; i < 90 && (!result || result === "running"); i++) {
        await new Promise((r) => setTimeout(r, 1000));
        result = (await api.get(`/engine/commands/${id}`)).result;
      }
      if (result && result.startsWith("sent")) {
        const [ok, total] = result.slice(5).split("/").map(Number);
        toast(`Test-SMS an ${ok} von ${total} Empfängern gesendet`, ok === total ? "ok" : "bad");
      } else {
        toast(result ? `Senden fehlgeschlagen (${result})` : "Callbox antwortet nicht – läuft die Engine?", "bad");
      }
      sys.reload();
    } catch (e) {
      toast(e.message, "bad");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="setting" style={{ alignItems: "center" }}>
      <div>
        <div className="label">Letzte Meldung</div>
        <div className="help">
          {last ? (
            <>
              {KIND[last.kind] || last.kind} am {new Date(last.at).toLocaleString("de-DE")} –{" "}
              <span style={{ color: last.ok === last.total && last.total ? "var(--ok)" : "var(--bad)" }}>
                {last.ok} von {last.total} zugestellt
              </span>
            </>
          ) : "Noch keine Meldung gesendet."}
        </div>
      </div>
      <div className="control">
        <Button icon="send" loading={busy} disabled={unsaved} onClick={sendTest}
          title={unsaved ? "Erst Empfänger speichern" : undefined}>Test-SMS jetzt senden</Button>
      </div>
    </div>
  );
}
