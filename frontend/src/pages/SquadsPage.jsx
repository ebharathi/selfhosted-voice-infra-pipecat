import { useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { api } from "../api.js";
import Dialog from "../components/Dialog.jsx";
import { useToast } from "../components/ToastProvider.jsx";

function SquadDialog({ orgId, squad, onClose, onSaved }) {
  const toast = useToast();
  const isEdit = !!squad;
  const [type, setType] = useState(squad?.type || "inbound");
  const [name, setName] = useState(squad?.name || "");
  const [isActive, setIsActive] = useState(squad?.is_active ?? true);
  const [busy, setBusy] = useState(false);

  async function submit(e) {
    e.preventDefault();
    setBusy(true);
    try {
      if (isEdit) {
        await api.updateSquad(orgId, squad.id, { type, name: name || null, is_active: isActive });
        toast.success("Squad saved");
      } else {
        await api.createSquad(orgId, { type, name: name || null });
        toast.success("Squad created");
      }
      await onSaved();
      onClose();
    } catch (err) {
      toast.error(err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog title={isEdit ? "Edit squad" : "New squad"} onClose={onClose}>
      <form className="stack" onSubmit={submit}>
        <select value={type} onChange={(e) => setType(e.target.value)}>
          <option value="inbound">inbound</option>
          <option value="outbound">outbound</option>
        </select>
        <input placeholder="Name (optional)" value={name} onChange={(e) => setName(e.target.value)} />
        {isEdit && (
          <label className="row">
            <input type="checkbox" checked={isActive} onChange={(e) => setIsActive(e.target.checked)} />
            is_active
          </label>
        )}
        <button type="submit" disabled={busy}>
          {busy ? "Saving…" : isEdit ? "Save squad" : "Create squad"}
        </button>
      </form>
    </Dialog>
  );
}

export default function SquadsPage() {
  const { orgId } = useParams();
  const navigate = useNavigate();
  const toast = useToast();
  const [squads, setSquads] = useState(null);
  const [dialogSquad, setDialogSquad] = useState(undefined); // undefined = closed, null = create, object = edit

  async function load() {
    setSquads(await api.listSquads(orgId));
  }

  useEffect(() => {
    setSquads(null);
    load().catch((err) => toast.error(err.message));
  }, [orgId]);

  return (
    <div>
      <div className="row" style={{ justifyContent: "space-between" }}>
        <h2>Squads</h2>
        <button onClick={() => setDialogSquad(null)}>+ New squad</button>
      </div>

      {squads?.length === 0 && <p className="muted">No squads yet — create one.</p>}

      {squads?.length > 0 && (
        <div className="card">
          <table>
            <thead>
              <tr>
                <th>Type</th>
                <th>Name</th>
                <th>Active</th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              {squads.map((squad) => (
                <tr key={squad.id}>
                  <td>{squad.type}</td>
                  <td>{squad.name || "—"}</td>
                  <td>{squad.is_active ? "yes" : "no"}</td>
                  <td className="row" style={{ gap: 16 }}>
                    <button className="link" onClick={() => setDialogSquad(squad)}>
                      Edit
                    </button>
                    <button className="link" onClick={() => navigate(`/organizations/${orgId}/squads/${squad.id}`)}>
                      Open
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {dialogSquad !== undefined && (
        <SquadDialog orgId={orgId} squad={dialogSquad} onClose={() => setDialogSquad(undefined)} onSaved={load} />
      )}
    </div>
  );
}
