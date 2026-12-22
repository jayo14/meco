import React, { useEffect, useState } from "react";
import { QueryClient, QueryClientProvider, useQuery, useQueryClient } from "@tanstack/react-query";
import { miko } from "./api/miko";
import { Button } from "./components/ui";
import { Advanced } from "./screens/Advanced";
import { AiForm } from "./screens/AiForm";
import { Calls } from "./screens/Calls";
import { Home } from "./screens/Home";
import { LimitsForm } from "./screens/LimitsForm";
import { Money } from "./screens/Money";
import { Login } from "./screens/Login";
import { RunControl } from "./screens/RunControl";
import { Setup } from "./screens/Setup";
import { TelegramForm } from "./screens/TelegramForm";
import { Trades } from "./screens/Trades";

const queryClient = new QueryClient({
  defaultOptions: { queries: { refetchInterval: 5000, staleTime: 3000, retry: 1 } },
});

const SCREENS: Record<string, React.ReactNode> = {
  Home: <Home />,
  Trades: <Trades />,
  Calls: <Calls />,
  Money: <Money />,
  Limits: <LimitsForm />,
  Settings: (
    <div className="space-y-4">
      <AiForm />
      <TelegramForm />
    </div>
  ),
  Advanced: <Advanced />,
};

const ModeBadge: React.FC = () => {
  const { data } = useQuery({ queryKey: ["wallet"], queryFn: miko.wallet });
  if (!data) return null;
  const tone = data.live
    ? "bg-danger/20 text-danger border-danger"
    : "bg-warning/20 text-warning border-warning/40";
  return (
    <span className={`text-xs px-2 py-0.5 rounded border font-bold ${tone}`}>
      {data.live ? "REAL MONEY" : "PRACTICE"}
    </span>
  );
};

const isSetUp = () => Number(localStorage.getItem("miko.setupStep") ?? 0) >= 3;

const Shell: React.FC = () => {
  const qc = useQueryClient();
  const [screen, setScreen] = useState("Home");
  const [setUp, setSetUp] = useState(isSetUp);
  const { data: me, error, refetch } = useQuery({
    queryKey: ["me"],
    queryFn: miko.me,
    refetchInterval: false,
  });

  // Any rejected request means the session ended: show sign-in again.
  useEffect(() => {
    const onSignedOut = () => void refetch();
    window.addEventListener("miko:signed-out", onSignedOut);
    return () => window.removeEventListener("miko:signed-out", onSignedOut);
  }, [refetch]);

  if (!me) return <p className="p-6 text-sm">{error ? "Miko's server is not answering." : "Loading…"}</p>;
  if (!me.wallet) return <Login me={me} onSignedIn={() => void qc.resetQueries()} />;
  if (!setUp) return <Setup onDone={() => setSetUp(true)} />;

  return (
    <div className="min-h-screen bg-background text-slate-100 font-sans">
      <header className="sticky top-0 z-40 bg-surface border-b border-surface-border px-4 py-3 space-y-3">
        <div className="flex items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <span className="font-bold tracking-wider font-mono">MIKO</span>
            <ModeBadge />
          </div>
          <RunControl />
        </div>
        <nav className="flex flex-wrap gap-2">
          {Object.keys(SCREENS).map((name) => (
            <Button key={name} tone={name === screen ? "primary" : "quiet"} onClick={() => setScreen(name)}>
              {name}
            </Button>
          ))}
          <Button tone="quiet" onClick={() => miko.logout().then(() => qc.resetQueries())}>
            Sign out
          </Button>
        </nav>
      </header>
      <main className="max-w-5xl mx-auto p-4">{SCREENS[screen]}</main>
    </div>
  );
};

export const App: React.FC = () => (
  <QueryClientProvider client={queryClient}>
    <Shell />
  </QueryClientProvider>
);

export default App;
