/** The owner's screens: sign in, limits, settings, calls and controls. */
import { request } from "./client";

export interface Me {
  locked: boolean;
  claimed: boolean;
  wallet: string | null;
}

export interface Limits {
  max_per_trade_usd: string;
  max_daily_spend_usd: string;
  max_daily_loss_usd: string;
  max_open_positions: number;
}

export interface LLMSettings {
  enabled: boolean;
  api_base: string;
  model: string;
  fast_model: string;
  strong_model: string;
  has_key: boolean;
}

export interface ModelCheck {
  model: string;
  ok: boolean;
  seconds: number;
  error: string | null;
}

export interface TelegramSettings {
  configured: boolean;
  username: string;
  linked: boolean;
}

export interface Call {
  mint_address: string;
  source: string;
  received_at: string;
  decision: string | null;
  why: string | null;
  review: string | null;
}

export interface WalletLimits {
  max_per_trade: number | string;
  max_daily_spend: number | string;
  max_daily_loss: number | string;
  max_open_positions: number | string;
  fee_reserve: number | string;
}

export type Wallet =
  | { available: false; live: boolean }
  | {
      available: true;
      live: boolean;
      address: string;
      ready: boolean;
      balance_sol: number;
      spent_today_sol: number;
      lost_today_sol: number;
      open_positions: number;
      limits: WalletLimits;
    };

export interface Learning {
  recorded: number;
  settled: number;
  needed: number;
  horizon_minutes: number;
  trained_at: string | null;
  blocking: boolean;
  judged: number;
  judged_needed: number;
  approved_return_pct: number | null;
  all_return_pct: number | null;
}

export const miko = {
  learning: () => request<Learning>("/learning"),
  wallet: () => request<Wallet>("/wallet"),
  setupWallet: () => request<Wallet>("/wallet/setup", "POST"),
  deposit: (sol: string) => request<{ transaction: string }>("/wallet/deposit", "POST", { sol }),
  withdraw: (sol: string) => request<{ signature: string }>("/wallet/withdraw", "POST", { sol }),
  walletLimitsMessage: (limits: WalletLimits) =>
    request<{ message: string }>("/wallet/limits/message", "POST", limits),
  saveWalletLimits: (limits: WalletLimits, signature?: string) =>
    request<Wallet>("/wallet/limits", "PUT", { limits, signature }),

  me: () => request<Me>("/auth/me"),
  nonce: (wallet: string) => request<{ message: string }>("/auth/nonce", "POST", { wallet }),
  verify: (wallet: string, signature: string, setup_code?: string) =>
    request<{ wallet: string }>("/auth/verify", "POST", { wallet, signature, setup_code }),
  logout: () => request("/auth/logout", "POST"),

  limits: () => request<Limits>("/limits"),
  limitsChallenge: (limits: Limits) =>
    request<{ message: string }>("/limits/challenge", "POST", limits),
  saveLimits: (limits: Limits, signature?: string) =>
    request<Limits>("/limits", "PUT", { limits, signature }),

  llm: () => request<LLMSettings>("/settings/llm"),
  saveLlm: (body: object) => request<LLMSettings>("/settings/llm", "PUT", body),
  testLlm: () => request<ModelCheck[]>("/settings/llm/test", "POST"),
  telegram: () => request<TelegramSettings>("/settings/telegram"),
  saveBot: (token: string) => request<TelegramSettings>("/settings/telegram", "PUT", { token }),
  linkCode: () => request<{ command: string }>("/settings/telegram/link-code", "POST"),

  calls: () => request<Call[]>("/calls"),
  control: (action: string, target_id?: string) =>
    request("/controls/execute", "POST", { action, target_id, confirmation: true }),
};
