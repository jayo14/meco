/** Plain building blocks for the owner's screens, meant to be restyled later. */
import React from "react";
import { cn } from "../lib/utils";

export const Card: React.FC<{ title: string; children: React.ReactNode }> = ({ title, children }) => (
  <section className="bg-surface-card border border-surface-border rounded-xl p-5 space-y-3">
    <h2 className="text-sm font-bold text-slate-100">{title}</h2>
    {children}
  </section>
);

const TONES = {
  primary: "bg-primary/15 text-primary border-primary/40",
  danger: "bg-danger/20 text-danger border-danger",
  quiet: "bg-surface text-slate-300 border-surface-border",
};

export const Button: React.FC<
  React.ButtonHTMLAttributes<HTMLButtonElement> & { tone?: keyof typeof TONES }
> = ({ tone = "primary", className, ...props }) => (
  <button
    type="button"
    {...props}
    className={cn(
      "px-3 py-2 rounded-lg border text-sm font-semibold disabled:opacity-50",
      TONES[tone],
      className
    )}
  />
);

export const Field: React.FC<
  React.InputHTMLAttributes<HTMLInputElement> & { label: string; hint?: string }
> = ({ label, hint, ...props }) => (
  <label className="block space-y-1">
    <span className="text-xs font-semibold text-slate-300">{label}</span>
    <input
      {...props}
      className="w-full bg-surface border border-surface-border rounded-lg px-3 py-2 text-sm text-slate-100"
    />
    {hint && <span className="block text-xs text-muted">{hint}</span>}
  </label>
);

export const Notice: React.FC<{ error?: unknown; children?: React.ReactNode }> = ({
  error,
  children,
}) => {
  if (error) return <p role="alert" className="text-sm text-danger">{(error as Error).message}</p>;
  return children ? <p className="text-sm text-success">{children}</p> : null;
};
