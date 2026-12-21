import React from "react";
import { useQuery } from "@tanstack/react-query";
import { miko } from "../api/miko";
import { Card } from "../components/ui";
import { truncateMint } from "../lib/utils";

export const Calls: React.FC = () => {
  const { data = [] } = useQuery({ queryKey: ["calls"], queryFn: miko.calls });

  return (
    <Card title="Contracts from Telegram">
      {data.length === 0 && <p className="text-sm text-muted">No calls have arrived yet.</p>}
      <ul className="divide-y divide-surface-border">
        {data.map((call, index) => (
          <li key={index} className="py-2 text-sm space-y-1">
            <div className="flex justify-between gap-3">
              <span className="font-mono text-slate-100">{truncateMint(call.mint_address)}</span>
              <span className="text-muted">{call.source}</span>
              <span className="text-muted">{new Date(call.received_at).toLocaleString()}</span>
            </div>
            <div>{call.decision ? call.decision.replace(/_/g, " ").toLowerCase() : "waiting for data"}</div>
            {call.why && <div className="text-xs text-muted">{call.why}</div>}
            {call.review && <div className="text-xs text-muted">Models: {call.review}</div>}
          </li>
        ))}
      </ul>
    </Card>
  );
};
