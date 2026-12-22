import React, { useState } from "react";
import { api, token } from "../api.js";
import { Button, Field, Icon, Notice } from "../components/ui.jsx";

export default function Login({ deviceName, onLogin }) {
  const [username, setUsername] = useState("admin");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const res = await api.post("/auth/login", { username, password });
      token.set(res.token);
      onLogin();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="login">
      <form className="card" onSubmit={submit}>
        <div className="brand-logo"><Icon name="phone" size={22} /></div>
        <h1 style={{ textAlign: "center", margin: "0 0 4px", fontSize: 21 }}>{deviceName}</h1>
        <p className="muted" style={{ textAlign: "center", margin: "0 0 22px" }}>Bitte anmelden</p>
        {error && <Notice tone="bad">{error}</Notice>}
        <div className="stack">
          <Field label="Benutzername">
            <input className="input" value={username} autoComplete="username"
              onChange={(e) => setUsername(e.target.value)} />
          </Field>
          <Field label="Passwort">
            <input className="input" type="password" value={password} autoFocus autoComplete="current-password"
              onChange={(e) => setPassword(e.target.value)} />
          </Field>
          <Button variant="primary" type="submit" loading={busy} style={{ marginTop: 6 }}>Anmelden</Button>
        </div>
      </form>
    </div>
  );
}
