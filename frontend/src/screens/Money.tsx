import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ApiError } from "../api/client";
import { miko, Wallet, WalletLimits } from "../api/miko";
import { Button, Card, Field, Notice } from "../components/ui";
import { sendTransaction, signText } from "../lib/phantom";

type ReadyWallet = Extract<Wallet, { available: true }>;

const LIMITS: [keyof WalletLimits, string, string][] = [
  ["max_per_trade", "Most per trade (SOL)", "The trading wallet refuses anything bigger."],
  ["max_daily_spend", "Most bought per day (SOL)", "Buying stops until midnight UTC."],
  ["max_daily_loss", "Stop for the day after losing (SOL)", "Selling is never blocked."],
  ["max_open_positions", "Most open trades", "How many coins it may hold at once."],
  ["fee_reserve", "Always keep for fees (SOL)", "Never spent, so there is enough to sell."],
];

const Transfers: React.FC<{ wallet: ReadyWallet }> = ({ wallet }) => {
  const qc = useQueryClient();
  const refresh = () => qc.invalidateQueries({ queryKey: ["wallet"] });
  const [amount, setAmount] = useState("");
  const add = useMutation({
    mutationFn: async () => sendTransaction((await miko.deposit(amount)).transaction),
    onSuccess: refresh,
  });
  const takeOut = useMutation({ mutationFn: () => miko.withdraw(amount), onSuccess: refresh });
  const busy = !Number(amount) || add.isPending || takeOut.isPending;

  return (
    <Card title="Trading wallet">
      <div className="text-3xl font-mono">{wallet.balance_sol.toFixed(4)} SOL</div>
      <p className="text-xs text-muted break-all">{wallet.address}</p>
      <Field label="Amount (SOL)" type="number" min={0} step="0.01" value={amount}
        onChange={(e) => setAmount(e.target.value)}
        hint="Put in only what you are prepared to lose completely." />
      <div className="flex gap-2">
        <Button onClick={() => { takeOut.reset(); add.mutate(); }} disabled={busy}>Add from Phantom</Button>
        <Button tone="quiet" onClick={() => { add.reset(); takeOut.mutate(); }} disabled={busy}>
          Withdraw to Phantom
        </Button>
      </div>
      <p className="text-xs text-muted">
        Withdrawals only ever go to your own Phantom address. Coins still held must be sold first.
      </p>
      <Notice error={add.error ?? takeOut.error}>
        {add.isSuccess ? "Sent. The balance updates in a few seconds." : null}
        {takeOut.isSuccess ? "Withdrawal sent." : null}
      </Notice>
    </Card>
  );
};

/** Lowering saves at once; raising asks Phantom to sign the signer's own wording. */
async function saveLimits(limits: WalletLimits) {
  try {
    return await miko.saveWalletLimits(limits);
  } catch (err) {
    if (!(err instanceof ApiError) || !err.message.includes("signature")) throw err;
    const { message } = await miko.walletLimitsMessage(limits);
    return miko.saveWalletLimits(limits, await signText(message));
  }
}

const HardLimits: React.FC<{ wallet: ReadyWallet }> = ({ wallet }) => {
  const qc = useQueryClient();
  const [edits, setEdits] = useState<Partial<WalletLimits>>({});
  const update = useMutation({
    mutationFn: saveLimits,
    onSuccess: (saved) => {
      qc.setQueryData(["wallet"], saved);
      setEdits({});
    },
  });
  const limits = { ...wallet.limits, ...edits };

  return (
    <Card title="Hard limits on real money">
      <p className="text-xs text-muted">
        Enforced by the program that holds the wallet key, so nothing else can get around them.
      </p>
      {LIMITS.map(([name, label, hint]) => (
        <Field key={name} label={label} hint={hint} type="number" min={0} step="0.01"
          value={limits[name]} onChange={(e) => setEdits({ ...edits, [name]: e.target.value })} />
      ))}
      <Button onClick={() => update.mutate(limits)} disabled={update.isPending}>Save limits</Button>
      <Notice error={update.error}>{update.isSuccess ? "Saved." : null}</Notice>
    </Card>
  );
};

export const Money: React.FC = () => {
  const qc = useQueryClient();
  const { data, error } = useQuery({ queryKey: ["wallet"], queryFn: miko.wallet });
  const setup = useMutation({
    mutationFn: miko.setupWallet,
    onSuccess: (wallet) => qc.setQueryData(["wallet"], wallet),
  });

  if (!data) return <Notice error={error}>Loading…</Notice>;
  if (!data.available) {
    return (
      <Card title="Trading wallet">
        <p className="text-sm text-muted">
          Real money is not set up on your server. Miko is practising, which costs nothing. See
          docs/DEPLOY.md when you are ready.
        </p>
      </Card>
    );
  }
  if (!data.ready) {
    return (
      <Card title="Create your trading wallet">
        <p className="text-sm text-muted">
          Miko trades from its own wallet, never from your Phantom. It can only ever send money
          back to the Phantom address you are signed in with, and that cannot be changed later.
        </p>
        <Button onClick={() => setup.mutate()} disabled={setup.isPending}>Create wallet</Button>
        <Notice error={setup.error} />
      </Card>
    );
  }
  return (
    <div className="space-y-4">
      {!data.live && (
        <p className="text-sm text-warning">
          Miko is still practising and will not trade this money until you turn on live trading on
          your server (docs/DEPLOY.md).
        </p>
      )}
      <Transfers wallet={data} />
      <HardLimits wallet={data} />
    </div>
  );
};
