import { useEffect, useState } from "react";
import { Navigate, Outlet, Route, Routes } from "react-router-dom";
import { api } from "./api.js";
import Login from "./pages/Login.jsx";
import Organizations from "./pages/Organizations.jsx";
import OrgShell from "./pages/OrgShell.jsx";
import SquadDetailPage from "./pages/SquadDetailPage.jsx";
import SquadsPage from "./pages/SquadsPage.jsx";
import ToolsPage from "./pages/ToolsPage.jsx";
import TwilioPage from "./pages/TwilioPage.jsx";

function RequireAuth() {
  const [authed, setAuthed] = useState(null); // null = checking

  useEffect(() => {
    api
      .me()
      .then(() => setAuthed(true))
      .catch(() => setAuthed(false));
  }, []);

  if (authed === null) return null;
  if (!authed) return <Navigate to="/login" replace />;
  return <Outlet />;
}

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<Login />} />
      <Route element={<RequireAuth />}>
        <Route path="/" element={<Organizations />} />
        <Route path="/organizations/:orgId" element={<OrgShell />}>
          <Route index element={<Navigate to="squads" replace />} />
          <Route path="squads" element={<SquadsPage />} />
          <Route path="squads/:squadId" element={<SquadDetailPage />} />
          <Route path="tools" element={<ToolsPage />} />
          <Route path="twilio" element={<TwilioPage />} />
        </Route>
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
