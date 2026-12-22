import React from "react";
import { useQuery } from "@tanstack/react-query";
import { apiClient } from "../api/client";
import { miko } from "../api/miko";
import { Card } from "../components/ui";
import { formatMoney } from "../lib/utils";

const Stat: React.FC<{ label: string; value: string }> = ({ label, value }) => (
  <div>
    <div className="text-xs text-muted">{label}</div>
    <div className="text-2xl font-mono text-slate-100">{value}</div>
  </div>
);

export const Home: React.FC = () => {
  const { data } = useQuery({ queryKey: ["overview"], queryFn: apiClient.getOverview });
  const wallet = useQuery({ queryKey: ["wallet"], queryFn: miko.wallet });
  const live = wallet.data?.live ?? false;
  if (!data) return <p className="text-sm text-muted">Loading…</p>;
  const profit = data.realised_pnl_usd + data.unrealised_pnl_usd - data.total_fees_paid_usd;

  return (
    <Card title="Am I up or down?">
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-4">
        <Stat label={live ? "Balance" : "Practice balance"} value={formatMoney(data.portfolio_net_equity)} />
        <Stat label="Profit after fees" value={formatMoney(profit)} />
        <Stat label="Open trades" value={String(data.open_paper_positions_count)} />
        <Stat label="Closed trades" value={String(data.closed_paper_positions_count)} />
      </div>
      <p className="text-xs text-muted">
        {live ? "These are real trades with your money." : "Practice mode: no real money is used."}
      </p>
    </Card>
  );
};
