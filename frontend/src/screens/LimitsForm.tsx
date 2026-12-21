import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ApiError } from "../api/client";
import { Limits, miko } from "../api/miko";
import { signText } from "../lib/phantom";
import { Button, Card, Field, Notice } from "../components/ui";

const FIELDS: [keyof Limits, string, string][] = [
  ["max_per_trade_usd", "Most per trade ($)", "Bigger trades are cut down to this."],
  ["max_daily_spend_usd", "Most bought per day ($)", "Buying stops until midnight UTC."],
  ["max_daily_loss_usd", "Stop for the day after losing ($)", "No new buys after this much loss."],
  ["max_open_positions", "Most open trades", "How many coins Miko may hold at once."],
];

/** Lowering saves at once; raising asks Phantom to sign. */
async function save(limits: Limits) {
  try {
    return await miko.saveLimits(limits);
  } catch (err) {
    if (!(err instanceof ApiError) || err.status !== 403) throw err;
    const { message } = await miko.limitsChallenge(limits);
    return miko.saveLimits(limits, await signText(message));
  }
}

export const LimitsForm: React.FC<{ onSaved?: () => void }> = ({ onSaved }) => {
  const qc = useQueryClient();
  const { data } = useQuery({ queryKey: ["limits"], queryFn: miko.limits, refetchInterval: false });
  const [edits, setEdits] = useState<Partial<Limits>>({});
  const update = useMutation({
    mutationFn: save,
    onSuccess: (saved) => {
      qc.setQueryData(["limits"], saved);
      setEdits({});
      onSaved?.();
    },
  });
  if (!data) return <p className="text-sm text-muted">Loading…</p>;
  const limits = { ...data, ...edits };

  return (
    <Card title="Limits Miko never goes over">
      {FIELDS.map(([name, label, hint]) => (
        <Field
          key={name}
          label={label}
          hint={hint}
          type="number"
          min={1}
          value={limits[name]}
          onChange={(e) => setEdits({ ...edits, [name]: e.target.value })}
        />
      ))}
      <Button onClick={() => update.mutate(limits)} disabled={update.isPending}>Save limits</Button>
      <Notice error={update.error}>{update.isSuccess ? "Saved." : null}</Notice>
    </Card>
  );
};
