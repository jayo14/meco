# 2. Target architecture

## Shape: a modular monolith plus one small signer
No microservices, no Kafka, no Redis. Postgres is the database and the queue.

```
 Telegram / PumpPortal / RPC
          |
   [ingest]  ---> Postgres <--- [api] <--- [web client] <--- Phantom (login, deposit)
                     |
                 [trader]  fast path: safety + model + risk   -> order intent
                     |     slow path: orchestrator + sub-agents -> veto / exit
                     |
                 [signer] (Rust, private socket, holds the only key, enforces limits)
                     |
              Jupiter Swap API / Solana RPC
                 [learner] (offline job: label -> train -> evaluate -> promote)
```

Processes: `api`, `trader`, `listener`, `learner` (Python, one codebase) and `signer` (Rust).

## Why not rewrite everything in Rust
The working code is Python (about 20k lines, 174 tests). A rewrite would use the whole time
budget and change nothing about profit: our delay is in network calls and signal timing, not the
language. Rust goes where its guarantees pay off: the signer now, the arbitrage hot path later.

## Ports (the only abstractions; each has a real second use)
| Port | Implementations |
|------|-----------------|
| `SignalSource` | Telegram user client, Telegram bot group, PumpPortal |
| `MarketData` | DexScreener, Jupiter price/quote |
| `ExecutionVenue` | Paper simulator, Jupiter live |
| `SafetyCheck` | authorities, extensions, holders, deployer, sell simulation |
| `Model` | rules baseline, LightGBM |
| `LLMProvider` | OpenAI-compatible, Anthropic |
| `Notifier` | Telegram, web stream |

Domain code (decision, risk, portfolio) imports ports, never vendors. Paper and live share every
line except `ExecutionVenue`.

## Orchestrator and sub-agents
The median peak is about 120s after a call, so an LLM can never sit between a signal and the order.

**Fast path (no LLM, target under 3s):** parse -> safety checks -> features -> model score ->
risk gateway -> order.

**Slow path (LLM, concurrent):** the orchestrator plans within a token and money budget and
dispatches `research`, `social`, `market`, `deployer` and a `critic` that argues against the trade.
Its output may only **veto a pending order, shrink a size, or exit early** (a ruling that arrives
after entry sells or trims the position). It can never raise a
size, loosen a limit or call the signer.

An **ops agent** watches health and explains incidents. The **learner** is described in doc 4.

Rules for every agent: typed input and output; fixed tool allow-list; token metadata and chat
text are untrusted data; a failed call yields "no opinion", never invented findings.

## Bring your own key
Settings: provider, base URL, key, and a model per role (cheap model for extraction, strong model
for orchestrator and critic), with a daily spend cap. Keys are encrypted at rest, write-only in
the UI and never logged. With no key, Miko runs on rules and the numeric model alone.

## Order lifecycle (no double buys)
`intent -> signed -> submitted -> confirmed | failed | unknown`

One intent has one idempotency key. `unknown` is reconciled against the chain before any retry.
On boot, wallet balances are the truth and the database is corrected to match.

## Speed of exits
Open positions are priced every 1-2s (websocket or Jupiter quote) by a dedicated exit loop with
stop loss, trailing stop, take profit and a maximum hold time. Exits keep running when entries are
paused.

## Future: arbitrage
A separate strategy process using `ExecutionVenue` and the signer's limits. It needs its own
low-latency Rust path and private RPC. Nothing is built for it now.
