import React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiClient } from "../api/client";
import { miko } from "../api/miko";
import { Button } from "../components/ui";

/** Start and Stop, on every screen. Stop halts buying; open trades are still managed. */
export const RunControl: React.FC = () => {
  const qc = useQueryClient();
  const { data } = useQuery({ queryKey: ["control"], queryFn: apiClient.getControlState });
  const change = useMutation({
    mutationFn: async (start: boolean) => {
      if (!start) return miko.control("emergency_stop");
      await miko.control("reset_emergency_stop");
      return miko.control("resume_trading");
    },
    onSettled: () => qc.invalidateQueries(),
  });
  if (!data) return null;
  const running = !data.emergency_stop_active && !data.is_paper_trading_paused;

  return (
    <div className="flex items-center gap-3">
      <span className={running ? "text-sm text-success" : "text-sm text-danger"}>
        {change.error ? (change.error as Error).message : running ? "Running" : "Stopped"}
      </span>
      {running ? (
        <Button tone="danger" disabled={change.isPending} onClick={() => change.mutate(false)}>Stop</Button>
      ) : (
        <Button disabled={change.isPending} onClick={() => change.mutate(true)}>Start</Button>
      )}
    </div>
  );
};
