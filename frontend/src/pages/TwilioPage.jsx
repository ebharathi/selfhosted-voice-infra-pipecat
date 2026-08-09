import { useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import { api } from "../api.js";
import { useToast } from "../components/ToastProvider.jsx";

export default function TwilioPage() {
  const { orgId } = useParams();
  const toast = useToast();
  const [org, setOrg] = useState(null);
  const [accountSid, setAccountSid] = useState("");
  const [authToken, setAuthToken] = useState("");
  const [phoneNumber, setPhoneNumber] = useState("");
  const [busy, setBusy] = useState(false);

  async function load() {
    const data = await api.getOrganization(orgId);
    setOrg(data);
    setAccountSid(data.twilio_account_id || "");
    setPhoneNumber(data.twilio_phone_number || "");
  }

  useEffect(() => {
    load().catch((err) => toast.error(err.message));
  }, [orgId]);

  async function save(e) {
    e.preventDefault();
    setBusy(true);
    try {
      await api.setTwilioCredentials(orgId, { account_sid: accountSid, auth_token: authToken, phone_number: phoneNumber });
      toast.success("Twilio credentials saved");
      await load();
    } catch (err) {
      toast.error(err.message);
    } finally {
      setBusy(false);
    }
  }

  async function connect() {
    setBusy(true);
    try {
      const result = await api.connectTwilio(orgId);
      toast.success(`Webhook pointed at ${result.voice_url}`);
    } catch (err) {
      toast.error(err.message);
    } finally {
      setBusy(false);
    }
  }

  if (!org) return <p className="muted">Loading…</p>;

  return (
    <div>
      <h2>Twilio</h2>
      <div className="card">
        <form className="stack" onSubmit={save}>
          <input placeholder="Account SID" value={accountSid} onChange={(e) => setAccountSid(e.target.value)} required />
          <input
            type="password"
            placeholder="Auth token"
            value={authToken}
            onChange={(e) => setAuthToken(e.target.value)}
            required
          />
          <input
            placeholder="Phone number (E.164, e.g. +15551234567)"
            value={phoneNumber}
            onChange={(e) => setPhoneNumber(e.target.value)}
            required
          />
          <div className="row">
            <button type="submit" disabled={busy}>
              Save credentials
            </button>
            <button type="button" className="secondary" onClick={connect} disabled={busy}>
              Connect webhook
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
