import { ArrowRight } from "lucide-react";
import { useNavigate } from "react-router-dom";
import { api } from "../api/client";
import { useWorkspaceStore } from "../store/useWorkspaceStore";

export const TAB_PATHS = [
  "/catalog",
  "/backtest",
  "/charts",
  "/research",
  "/blind",
  "/paper",
] as const;

interface NextStepButtonProps {
  targetTabIndex: number;
  label: string;
  snapshotId?: string;
}

export function NextStepButton({ targetTabIndex, label, snapshotId }: NextStepButtonProps) {
  const navigate = useNavigate();
  const selectedSnapshotId = useWorkspaceStore((s) => s.selectedSnapshotId);
  const setSelectedSnapshotId = useWorkspaceStore((s) => s.setSelectedSnapshotId);
  const setCockpitMode = useWorkspaceStore((s) => s.setCockpitMode);

  const handleClick = async () => {
    const snap = snapshotId ?? selectedSnapshotId;
    if (snap) setSelectedSnapshotId(snap);
    setCockpitMode(false);
    try {
      await api.putSelection({
        selected_snapshot_id: snap || undefined,
        active_tab_index: targetTabIndex,
        cockpit_mode: false,
      });
    } catch {
      // navigate even if background sync fails
    }
    navigate(TAB_PATHS[targetTabIndex] ?? "/catalog");
  };

  return (
    <button type="button" className="btn btn-primary" onClick={handleClick}>
      <span>{label}</span>
      <ArrowRight size={15} aria-hidden="true" />
    </button>
  );
}
