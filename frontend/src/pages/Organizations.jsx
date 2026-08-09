import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api.js";
import { useToast } from "../components/ToastProvider.jsx";

export default function Organizations() {
  const navigate = useNavigate();
  const toast = useToast();
  const [orgs, setOrgs] = useState(null);
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);

  async function load() {
    setOrgs(await api.listOrganizations());
  }

  useEffect(() => {
    load().catch((err) => toast.error(err.message));
  }, []);

  async function createOrg(e) {
    e.preventDefault();
    setBusy(true);
    try {
      await api.createOrganization(name);
      toast.success("Organization created");
      setName("");
      await load();
    } catch (err) {
      toast.error(err.message);
    } finally {
      setBusy(false);
    }
  }

  async function logout() {
    await api.logout().catch(() => {});
    navigate("/login", { replace: true });
  }

  return (
    <div style={{ maxWidth: 900, margin: "0 auto", padding: 24 }}>
      <div className="row" style={{ justifyContent: "space-between", marginBottom: 16 }}>
        <h1 style={{ fontSize: 20, margin: 0 }}>pipecat-voice admin</h1>
        <button className="link-danger" onClick={logout}>
          Sign out
        </button>
      </div>

      <div className="card">
        <h2>Create organization</h2>
        <form className="row" onSubmit={createOrg}>
          <input placeholder="Name" value={name} onChange={(e) => setName(e.target.value)} required />
          <button type="submit" disabled={busy}>
            Create
          </button>
        </form>
      </div>

      <div className="card">
        <h2>Organizations</h2>
        {orgs === null && <p className="muted">Loading…</p>}
        {orgs?.length === 0 && <p className="muted">No organizations yet.</p>}
        {orgs?.length > 0 && (
          <table>
            <thead>
              <tr>
                <th>Name</th>
                <th>Twilio number</th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              {orgs.map((org) => (
                <tr key={org.id}>
                  <td>{org.name || "(unnamed)"}</td>
                  <td>{org.twilio_phone_number || "—"}</td>
                  <td>
                    <button className="link" onClick={() => navigate(`/organizations/${org.id}`)}>
                      Manage
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}
