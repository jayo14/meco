import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { miko } from "../api/miko";
import { Button, Card, Field, Notice } from "../components/ui";

export const TelegramForm: React.FC = () => {
  const qc = useQueryClient();
  const { data } = useQuery({ queryKey: ["telegram"], queryFn: miko.telegram });
  const [token, setToken] = useState("");
  const save = useMutation({
    mutationFn: miko.saveBot,
    onSuccess: (saved) => {
      qc.setQueryData(["telegram"], saved);
      setToken("");
    },
  });
  const code = useMutation({ mutationFn: miko.linkCode });

  return (
    <Card title="Telegram group">
      <ol className="list-decimal pl-5 text-sm text-muted space-y-1">
        <li>In Telegram, open @BotFather, send /newbot and copy the token.</li>
        <li>Still in @BotFather, send /setprivacy, pick your bot and choose Disable.</li>
        <li>Paste the token below, add the bot to your group, then send the link command there.</li>
      </ol>
      <p className="text-xs text-muted">
        Telegram hides other bots' messages from your bot. If your calls are posted by a bot, use the
        channel reader instead (see env.md).
      </p>
      <Field
        label="Bot token"
        type="password"
        autoComplete="off"
        placeholder={data?.configured ? `Saved: @${data.username}` : ""}
        value={token}
        onChange={(e) => setToken(e.target.value)}
      />
      <div className="flex gap-2">
        <Button disabled={!token || save.isPending} onClick={() => save.mutate(token)}>Save bot</Button>
        <Button tone="quiet" disabled={!data?.configured} onClick={() => code.mutate()}>Get link command</Button>
      </div>
      {code.data && !data?.linked && (
        <p className="text-sm">
          Send this in your group within 10 minutes: <code className="font-mono text-primary">{code.data.command}</code>
        </p>
      )}
      <Notice error={save.error || code.error}>{data?.linked ? "Linked to your group." : null}</Notice>
    </Card>
  );
};
