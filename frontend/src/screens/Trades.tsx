import React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiClient, PaperPosition } from "../api/client";
import { miko } from "../api/miko";
import { Button, Card, Notice } from "../components/ui";
import { cn, formatMoney, truncateMint } from "../lib/utils";

const chartUrl = (mint: string) => `https://dexscreener.com/solana/${mint}`;

const Row: React.FC<{ trade: PaperPosition; onSell?: () => void }> = ({ trade, onSell }) => {
  const result = onSell ? trade.unrealised_pnl_usd : trade.realised_pnl_usd;
  return (
    <li className="flex items-center justify-between gap-3 py-2 text-sm">
      <a className="font-mono text-primary underline" href={chartUrl(trade.token_mint)} target="_blank" rel="noreferrer">
        {trade.token_symbol || truncateMint(trade.token_mint)}
      </a>
      <span className="text-muted">
        {onSell ? `${formatMoney(trade.capital_committed)} in` : trade.exit_reason?.replace(/_/g, " ")}
      </span>
      <span className={cn("font-mono", result >= 0 ? "text-success" : "text-danger")}>
        {formatMoney(result)}
      </span>
      {onSell && <Button tone="quiet" onClick={onSell}>Sell</Button>}
    </li>
  );
};

export const Trades: React.FC = () => {
  const qc = useQueryClient();
  const { data = [] } = useQuery({ queryKey: ["positions"], queryFn: () => apiClient.getPaperPositions() });
  const sell = useMutation({
    mutationFn: ({ action, id }: { action: string; id?: string }) => miko.control(action, id),
    onSettled: () => qc.invalidateQueries(),
  });
  const open = data.filter((p) => p.status !== "closed");
  const closed = data.filter((p) => p.status === "closed");

  return (
    <div className="space-y-4">
      <Card title={`Open (${open.length})`}>
        <ul className="divide-y divide-surface-border">
          {open.map((p) => (
            <Row
              key={p.position_id}
              trade={p}
              onSell={() =>
                window.confirm("Sell this practice trade now?") &&
                sell.mutate({ action: "close_position", id: p.position_id })
              }
            />
          ))}
        </ul>
        {open.length > 0 && (
          <Button
            tone="danger"
            disabled={sell.isPending}
            onClick={() => window.confirm("Sell every open trade now?") && sell.mutate({ action: "sell_all" })}
          >
            Sell everything
          </Button>
        )}
        <Notice error={sell.error} />
      </Card>
      <Card title={`Closed (${closed.length})`}>
        <ul className="divide-y divide-surface-border">
          {closed.map((p) => <Row key={p.position_id} trade={p} />)}
        </ul>
      </Card>
    </div>
  );
};
