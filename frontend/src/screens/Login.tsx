import React, { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { Me, miko } from "../api/miko";
import { connectWallet, hasPhantom, signText } from "../lib/phantom";
import { Button, Card, Field, Notice } from "../components/ui";

export const Login: React.FC<{ me: Me; onSignedIn: () => void }> = ({ me, onSignedIn }) => {
  const [setupCode, setSetupCode] = useState("");
  const signIn = useMutation({
    mutationFn: async () => {
      const wallet = await connectWallet();
      const { message } = await miko.nonce(wallet);
      await miko.verify(wallet, await signText(message), setupCode.trim() || undefined);
    },
    onSuccess: onSignedIn,
  });

  return (
    <div className="max-w-md mx-auto mt-16 px-4">
      <Card title="Sign in to Miko">
        {me.locked ? (
          <p className="text-sm">Set API_AUTH_TOKEN on your server, then restart Miko.</p>
        ) : !hasPhantom() ? (
          <p className="text-sm">
            Install the <a className="text-primary underline" href="https://phantom.com/download" target="_blank" rel="noreferrer">Phantom wallet</a>, then reload this page.
          </p>
        ) : (
          <>
            <p className="text-sm text-muted">
              Phantom asks you to sign a message. It moves no money. Never type your seed phrase here.
            </p>
            {!me.claimed && (
              <Field
                label="Setup code"
                hint="The API_AUTH_TOKEN from your server. Needed only the first time."
                type="password"
                value={setupCode}
                onChange={(e) => setSetupCode(e.target.value)}
              />
            )}
            <Button onClick={() => signIn.mutate()} disabled={signIn.isPending}>
              Connect Phantom
            </Button>
            <Notice error={signIn.error} />
          </>
        )}
      </Card>
    </div>
  );
};
