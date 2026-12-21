import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { miko } from "../api/miko";
import { Button, Card, Field, Notice } from "../components/ui";

const FIELDS = [
  ["api_base", "Provider address", "For example https://openrouter.ai/api/v1"],
  ["model", "Model", "The model ID from your provider."],
  ["fast_model", "Quick model (optional)", "Used by the analysts."],
  ["strong_model", "Best model (optional)", "Used by the critic and the orchestrator."],
] as const;

export const AiForm: React.FC = () => {
  const qc = useQueryClient();
  const { data } = useQuery({ queryKey: ["llm"], queryFn: miko.llm, refetchInterval: false });
  const [edits, setEdits] = useState<Record<string, string>>({});
  const save = useMutation({
    mutationFn: miko.saveLlm,
    onSuccess: (saved) => {
      qc.setQueryData(["llm"], saved);
      setEdits({});
    },
  });
  const test = useMutation({ mutationFn: miko.testLlm });
  if (!data) return <p className="text-sm text-muted">Loading…</p>;
  const value = (name: (typeof FIELDS)[number][0]) => edits[name] ?? data[name];

  return (
    <Card title="Your AI key (optional)">
      <p className="text-sm text-muted">
        Models give a second opinion: they can block or shrink a trade, never make it bigger.
      </p>
      {FIELDS.map(([name, label, hint]) => (
        <Field key={name} label={label} hint={hint} value={value(name)} onChange={(e) => setEdits({ ...edits, [name]: e.target.value })} />
      ))}
      <Field
        label="API key"
        type="password"
        autoComplete="off"
        placeholder={data.has_key ? "Saved. Leave empty to keep it." : ""}
        value={edits.api_key ?? ""}
        onChange={(e) => setEdits({ ...edits, api_key: e.target.value })}
      />
      <div className="flex gap-2">
        <Button
          disabled={save.isPending}
          onClick={() =>
            save.mutate({
              ...Object.fromEntries(FIELDS.map(([name]) => [name, value(name)])),
              api_key: edits.api_key || null,
            })
          }
        >
          Save
        </Button>
        <Button tone="quiet" disabled={test.isPending || !data.enabled} onClick={() => test.mutate()}>Test</Button>
      </div>
      <Notice error={save.error || test.error}>{save.isSuccess ? "Saved." : null}</Notice>
      {test.data?.map((r) => (
        <p key={r.model} className={r.ok ? "text-sm text-success" : "text-sm text-danger"}>
          {r.model}: {r.ok ? `answered in ${r.seconds}s` : `failed (${r.error})`}
        </p>
      ))}
    </Card>
  );
};
