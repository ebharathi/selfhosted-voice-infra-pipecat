import { useParams } from "react-router-dom";
import FlowView from "./FlowView.jsx";

export default function SquadDetailPage() {
  const { orgId, squadId } = useParams();

  return (
    <div className="squad-detail-page">
      <h2>Squad</h2>
      <FlowView squadId={squadId} orgId={orgId} />
    </div>
  );
}
