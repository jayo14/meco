import React, { useState } from "react";
import { Button } from "../components/ui";
import { AiForm } from "./AiForm";
import { LimitsForm } from "./LimitsForm";
import { TelegramForm } from "./TelegramForm";

const STEPS = [
  { title: "Set your limits", body: <LimitsForm /> },
  { title: "Add your AI key", body: <AiForm /> },
  { title: "Connect Telegram", body: <TelegramForm /> },
];

/** First run. The place is remembered, so closing the tab does not start over. */
export const Setup: React.FC<{ onDone: () => void }> = ({ onDone }) => {
  const [step, setStep] = useState(() => Number(localStorage.getItem("miko.setupStep") ?? 0));
  const go = (next: number) => {
    localStorage.setItem("miko.setupStep", String(next));
    if (next >= STEPS.length) onDone();
    else setStep(next);
  };
  const current = STEPS[Math.min(step, STEPS.length - 1)];

  return (
    <div className="max-w-xl mx-auto p-4 space-y-4">
      <h1 className="text-lg font-bold">
        Step {step + 1} of {STEPS.length}: {current.title}
      </h1>
      <p className="text-sm text-muted">Miko starts in Practice mode: no real money is used.</p>
      {current.body}
      <div className="flex justify-between">
        <Button tone="quiet" disabled={step === 0} onClick={() => go(step - 1)}>Back</Button>
        <Button onClick={() => go(step + 1)}>{step === STEPS.length - 1 ? "Finish" : "Next"}</Button>
      </div>
    </div>
  );
};
