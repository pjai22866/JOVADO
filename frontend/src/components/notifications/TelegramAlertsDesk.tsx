"use client";

import { FormEvent, useCallback, useEffect, useState } from "react";
import { AlertControlCenter } from "./AlertControlCenter";
import { MorningBriefRefresh } from "./MorningBriefRefresh";
import {
  addTelegramRecipient,
  ApiError,
  configureTelegramCommandMenu,
  discoverTelegramChats,
  getTelegramStatus,
  processTelegramGcdCommands,
  saveTelegramBotToken,
  sendTelegramResearchAlert,
  sendTelegramTest,
  TelegramStatus,
  updateGcdTelegramPolicy,
  updateTelegramRecipient,
  verifyTelegramBot,
} from "@/lib/api";

type DiscoverableChat = { chat_id: string; label: string; recipient_type: "PERSONAL" | "GROUP" };

function humanError(error: unknown) {
  return error instanceof ApiError ? error.message : "Something went wrong. Please try again.";
}

export function TelegramAlertsDesk() {
  const [data, setData] = useState<TelegramStatus | null>(null);
  const [token, setToken] = useState("");
  const [label, setLabel] = useState("Personal account 1");
  const [chatId, setChatId] = useState("");
  const [foundChats, setFoundChats] = useState<DiscoverableChat[]>([]);
  const [message, setMessage] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [research, setResearch] = useState({ symbol: "", status: "Ready for review", sources: "", reason: "", review_zone: "", invalidation: "", context: "", as_of: new Date().toISOString().slice(0, 10) });
  const [sendPersonalResearch, setSendPersonalResearch] = useState(true);
  const [sendFamilyResearch, setSendFamilyResearch] = useState(true);

  const refresh = useCallback(async () => {
    try {
      setData(await getTelegramStatus());
    } catch (error) {
      setMessage(humanError(error));
    }
  }, []);

  useEffect(() => { void refresh(); }, [refresh]);

  async function connectBot(event: FormEvent) {
    event.preventDefault();
    setBusy("connect"); setMessage(null);
    try {
      const result = await saveTelegramBotToken(token);
      setToken("");
      setMessage(result.message);
      await refresh();
    } catch (error) { setMessage(humanError(error)); }
    finally { setBusy(null); }
  }

  async function verify() {
    setBusy("verify"); setMessage(null);
    try {
      const result = await verifyTelegramBot();
      setMessage(`${result.bot_name} is connected.`);
    } catch (error) { setMessage(humanError(error)); }
    finally { setBusy(null); }
  }

  async function processGcdCommands() {
    setBusy("gcd-commands"); setMessage(null);
    try {
      const result = await processTelegramGcdCommands();
      if (result.replied) setMessage(`${result.replied} GCD reply ${result.replied === 1 ? "was" : "were"} sent.`);
      else if (result.failed) setMessage("The command was received, but TradON could not send the reply. Check the delivery list below.");
      else setMessage("No new GCD command was waiting. Type /gcd in Telegram, then send a stock symbol.");
      await refresh();
    } catch (error) { setMessage(humanError(error)); }
    finally { setBusy(null); }
  }

  async function configureCommandMenu() {
    setBusy("command-menu"); setMessage(null);
    try {
      await configureTelegramCommandMenu();
      setMessage("Telegram command menu is ready in personal and family chats. Type / to see Live, Market, GCD, Seasonality, Flow, Research, Menu, Exit and Help.");
    } catch (error) { setMessage(humanError(error)); }
    finally { setBusy(null); }
  }

  async function findChats() {
    setBusy("discover"); setMessage(null);
    try {
      const result = await discoverTelegramChats();
      setFoundChats(result.chats);
      setMessage(result.chats.length ? "Started chats are ready to add." : "No started chats found yet. Open your bot in Telegram and send /start from each account, then try again.");
    } catch (error) { setMessage(humanError(error)); }
    finally { setBusy(null); }
  }

  async function addRecipient(event: FormEvent) {
    event.preventDefault();
    setBusy("recipient"); setMessage(null);
    try {
      await addTelegramRecipient({ label, chat_id: chatId, recipient_type: "PERSONAL" });
      setLabel(data?.recipients.length ? `Personal account ${data.recipients.length + 1}` : "Personal account 1");
      setChatId(""); setFoundChats([]);
      setMessage("Personal receiver added. Send a test message to confirm this Telegram account.");
      await refresh();
    } catch (error) { setMessage(humanError(error)); }
    finally { setBusy(null); }
  }

  async function addFoundChat(chat: DiscoverableChat) {
    setBusy(`found:${chat.chat_id}`); setMessage(null);
    try {
      await addTelegramRecipient({ label: chat.label, chat_id: chat.chat_id, recipient_type: chat.recipient_type });
      setFoundChats((current) => current.filter((item) => item.chat_id !== chat.chat_id));
      setMessage(`${chat.label} was added.`);
      await refresh();
    } catch (error) { setMessage(humanError(error)); }
    finally { setBusy(null); }
  }

  async function testRecipient(recipientId: string) {
    setBusy(`test:${recipientId}`); setMessage(null);
    try {
      const result = await sendTelegramTest(recipientId);
      setMessage(`Test sent to ${result.recipient}.`);
      await refresh();
    } catch (error) { setMessage(humanError(error)); await refresh(); }
    finally { setBusy(null); }
  }

  async function toggleRecipient(recipientId: string, enabled: boolean) {
    setBusy(`toggle:${recipientId}`); setMessage(null);
    try {
      await updateTelegramRecipient(recipientId, { enabled });
      await refresh();
    } catch (error) { setMessage(humanError(error)); }
    finally { setBusy(null); }
  }

  async function shareResearch(event: FormEvent) {
    event.preventDefault();
    const recipientTypes: ("PERSONAL" | "GROUP")[] = [
      ...(sendPersonalResearch ? ["PERSONAL" as const] : []),
      ...(sendFamilyResearch ? ["GROUP" as const] : []),
    ];
    if (!recipientTypes.length) { setMessage("Choose at least one destination."); return; }
    setBusy("research-share"); setMessage(null);
    try {
      const result = await sendTelegramResearchAlert({ ...research, recipient_types: recipientTypes });
      const sentTo = result.sent.map((recipient) => recipient.recipient).join(", ");
      setMessage(sentTo ? `Research alert sent to ${sentTo}.` : result.failed[0]?.error || "No enabled receiver was available.");
      await refresh();
    } catch (error) { setMessage(humanError(error)); await refresh(); }
    finally { setBusy(null); }
  }

  async function toggleGcdAutomation(enabled: boolean) {
    if (!data) return;
    setBusy("gcd-automation"); setMessage(null);
    try {
      await updateGcdTelegramPolicy({ ...data.gcd_policy, enabled });
      setMessage(enabled ? "GCD calendar and confirmation alerts are now enabled for the next completed after-market refresh." : "GCD automatic alerts are paused. No future messages will be sent until you enable them again.");
      await refresh();
    } catch (error) { setMessage(humanError(error)); }
    finally { setBusy(null); }
  }

  const recipients = data?.recipients ?? [];
  const personalCount = recipients.filter(r => r.recipient_type === "PERSONAL").length;
  const knownChatIds = new Set(recipients.map((recipient) => recipient.chat_id));

  return <div className="mx-auto max-w-7xl px-4 py-7 md:px-6">
    <section className="rounded-2xl border p-5 md:p-7" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface)" }}>
      <p className="text-xs font-bold uppercase tracking-[0.16em]" style={{ color: "var(--accent-up-text)" }}>Private alerts and family research</p>
      <div className="mt-2 flex flex-wrap items-start justify-between gap-4">
        <div><h1 className="text-3xl font-bold">Telegram alerts</h1><p className="mt-2 max-w-3xl text-sm leading-6" style={{ color: "var(--text-secondary)" }}>Personal receivers are your private channel. The family group receives only stock-research alerts that you approve; it never receives portfolio, quantity, entry, exit or P&amp;L data.</p></div>
        <span className="rounded-full px-3 py-2 text-xs font-bold" style={{ backgroundColor: data?.configured ? "var(--accent-dim)" : "color-mix(in srgb, var(--down-text) 16%, transparent)", color: data?.configured ? "var(--accent-up-text)" : "var(--down-text)" }}>{data?.configured ? "BOT CONNECTED" : "BOT NOT CONNECTED"}</span>
      </div>
      <div className="mt-5 rounded-xl border p-4 text-sm" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface-raised)" }}><strong>Safe routing:</strong> Market, GCD and Seasonality use their saved policies. Personal watchlist and health details never go to the family group. Check actual delivery evidence below.</div>
    </section>

    <MorningBriefRefresh />

    <AlertControlCenter />

    {message ? <p className="mt-4 rounded-lg border px-4 py-3 text-sm" role="status" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface)", color: "var(--text-secondary)" }}>{message}</p> : null}

    <section className="mt-5 rounded-2xl border p-5" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface)" }}>
      <div className="flex flex-wrap items-start justify-between gap-4"><div><p className="text-xs font-bold uppercase tracking-[0.16em]" style={{ color: "var(--accent-up-text)" }}>Automatic research workflow</p><h2 className="mt-1 text-xl font-bold">GCD Alert Calendar</h2><p className="mt-2 max-w-3xl text-sm leading-6" style={{ color: "var(--text-secondary)" }}>TradON evaluates this only after a fresh after-market refresh. It uses historical cycle evidence, seasonality, Daily and Weekly alignment, followed by delivery, volume, OBV and price-reaction confirmation. No price levels, orders or personal portfolio data are sent.</p></div><button type="button" onClick={() => void toggleGcdAutomation(!data?.gcd_policy.enabled)} disabled={!data?.configured || busy !== null} className="min-h-11 rounded-lg px-4 text-sm font-bold disabled:opacity-50" style={{ backgroundColor: data?.gcd_policy.enabled ? "var(--surface-raised)" : "var(--accent-up)", color: data?.gcd_policy.enabled ? "var(--text-primary)" : "var(--button-primary-text)", border: data?.gcd_policy.enabled ? "1px solid var(--border)" : undefined }}>{busy === "gcd-automation" ? "Saving…" : data?.gcd_policy.enabled ? "Pause GCD alerts" : "Enable GCD alerts"}</button></div>
      <div className="mt-4 grid gap-3 md:grid-cols-2 xl:grid-cols-4">
        <article className="rounded-xl border p-3" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface-raised)" }}><p className="text-xs font-bold uppercase tracking-[0.12em]" style={{ color: "var(--accent-up-text)" }}>Monthly plan</p><p className="mt-2 text-sm">Next month&apos;s historical GCD calendar arrives once during the final week of this month.</p></article>
        <article className="rounded-xl border p-3" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface-raised)" }}><p className="text-xs font-bold uppercase tracking-[0.12em]" style={{ color: "var(--accent-up-text)" }}>Upcoming</p><p className="mt-2 text-sm">One reminder when a qualified cycle is 3–5 calendar days away.</p></article>
        <article className="rounded-xl border p-3" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface-raised)" }}><p className="text-xs font-bold uppercase tracking-[0.12em]" style={{ color: "var(--accent-up-text)" }}>Focus</p><p className="mt-2 text-sm">0–2 days before the cycle, only when seasonality and both technical views are aligned.</p></article>
        <article className="rounded-xl border p-3" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface-raised)" }}><p className="text-xs font-bold uppercase tracking-[0.12em]" style={{ color: "var(--accent-up-text)" }}>Active priority</p><p className="mt-2 text-sm">One alert per active cycle when OBV, volume, delivery build-up and price reaction provide 3 of 4 confirmations.</p></article>
      </div>
      <div className="mt-4 rounded-xl border p-4 text-sm" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface-raised)" }}><strong>Safety gate:</strong> bullish only · at least 5 historical years · at least 70% win rate · family group gets research-only GCD messages · personal position, capital, quantity, stop, exit and P&amp;L remain excluded.</div>
    </section>

    <div className="mt-5 grid gap-5 xl:grid-cols-[minmax(0,0.92fr)_minmax(0,1.08fr)]">
      <section className="rounded-2xl border p-5" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface)" }}>
        <h2 className="text-lg font-bold">1. Connect your bot</h2>
        {data?.configured ? <div className="mt-3"><p className="text-sm leading-6" style={{ color: "var(--text-secondary)" }}>Your token is saved only in this Mac&apos;s local TradON settings and is never displayed again.</p><button type="button" onClick={() => void verify()} disabled={busy !== null} className="mt-4 min-h-11 rounded-lg px-4 text-sm font-bold disabled:opacity-50" style={{ backgroundColor: "var(--accent-up)", color: "var(--button-primary-text)" }}>{busy === "verify" ? "Checking…" : "Verify bot connection"}</button></div> : <form className="mt-4 space-y-3" onSubmit={connectBot}><p className="text-sm leading-6" style={{ color: "var(--text-secondary)" }}>Create a bot with Telegram&apos;s BotFather, then paste the bot token here. This field is password-protected and clears after saving.</p><label className="block"><span className="mb-1 block text-xs font-semibold" style={{ color: "var(--text-secondary)" }}>Bot token</span><input required type="password" autoComplete="off" value={token} onChange={(event) => setToken(event.target.value)} placeholder="123456:ABC..." className="min-h-11 w-full rounded-lg border px-3 text-sm" style={{ borderColor: "var(--border)", backgroundColor: "var(--input-bg)", color: "var(--text-primary)" }} /></label><button type="submit" disabled={busy !== null || !token.trim()} className="min-h-11 rounded-lg px-4 text-sm font-bold disabled:opacity-50" style={{ backgroundColor: "var(--accent-up)", color: "var(--button-primary-text)" }}>{busy === "connect" ? "Saving…" : "Save local bot connection"}</button></form>}
      </section>

      <section className="rounded-2xl border p-5" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface)" }}>
        <h2 className="text-lg font-bold">2. Add personal receivers</h2>
        <p className="mt-2 text-sm leading-6" style={{ color: "var(--text-secondary)" }}>For two different Telegram accounts, add both here. Before finding a personal account, open the bot from that account and send <strong>/start</strong>. A family group can be discovered after the bot is added there.</p>
        <div className="mt-4 flex flex-wrap gap-2"><button type="button" onClick={() => void findChats()} disabled={!data?.configured || busy !== null} className="min-h-11 rounded-lg border px-4 text-sm font-bold disabled:opacity-50" style={{ borderColor: "var(--accent-up)", color: "var(--accent-up-text)" }}>{busy === "discover" ? "Finding…" : "Find started chats"}</button><span className="self-center text-xs" style={{ color: "var(--text-secondary)" }}>Or add a chat ID manually.</span></div>
        {foundChats.filter((chat) => !knownChatIds.has(chat.chat_id)).length ? <div className="mt-3 space-y-2">{foundChats.filter((chat) => !knownChatIds.has(chat.chat_id)).map((chat) => <div key={chat.chat_id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border p-3" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface-raised)" }}><div><p className="font-semibold">{chat.label}</p><p className="text-xs" style={{ color: "var(--text-secondary)" }}>{chat.recipient_type === "GROUP" ? "Family group" : "Personal account"}</p></div><button type="button" onClick={() => void addFoundChat(chat)} disabled={busy !== null} className="min-h-10 rounded-lg border px-3 text-sm font-bold disabled:opacity-50" style={{ borderColor: "var(--accent-up)", color: "var(--accent-up-text)" }}>{busy === `found:${chat.chat_id}` ? "Adding…" : chat.recipient_type === "PERSONAL" ? "Add personal" : "Add group"}</button></div>)}</div> : null}
        <form className="mt-4 grid gap-3 md:grid-cols-[minmax(0,1fr)_minmax(0,1fr)_auto]" onSubmit={addRecipient}><label><span className="mb-1 block text-xs font-semibold" style={{ color: "var(--text-secondary)" }}>Receiver label</span><input required value={label} onChange={(event) => setLabel(event.target.value)} className="min-h-11 w-full rounded-lg border px-3 text-sm" style={{ borderColor: "var(--border)", backgroundColor: "var(--input-bg)", color: "var(--text-primary)" }} /></label><label><span className="mb-1 block text-xs font-semibold" style={{ color: "var(--text-secondary)" }}>Telegram chat ID</span><input required value={chatId} onChange={(event) => setChatId(event.target.value)} placeholder="Example: 123456789" className="min-h-11 w-full rounded-lg border px-3 text-sm" style={{ borderColor: "var(--border)", backgroundColor: "var(--input-bg)", color: "var(--text-primary)" }} /></label><button type="submit" disabled={busy !== null || !chatId.trim()} className="mt-5 min-h-11 rounded-lg px-4 text-sm font-bold disabled:opacity-50" style={{ backgroundColor: "var(--accent-up)", color: "var(--button-primary-text)" }}>{busy === "recipient" ? "Adding…" : "Add receiver"}</button></form>
      </section>
    </div>

    <section className="mt-5 rounded-2xl border p-5" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface)" }}>
      <div className="flex flex-wrap items-end justify-between gap-3"><div><p className="text-xs font-bold uppercase tracking-[0.16em]" style={{ color: "var(--accent-up-text)" }}>On-demand research</p><h2 className="mt-1 text-xl font-bold">Ask TradON from Telegram</h2><p className="mt-1 max-w-3xl text-sm leading-6" style={{ color: "var(--text-secondary)" }}>Type <strong>/gcd</strong> once, then send any stock symbol until you use <strong>/exit</strong>. You can also send <strong>/gcd RELIANCE</strong> directly, or add <strong>full</strong> for the detailed view.</p></div><span className="rounded-full px-3 py-2 text-xs font-bold" style={{ backgroundColor: "var(--surface-raised)", color: "var(--text-secondary)" }}>RESEARCH ONLY</span></div>
      <div className="mt-4 grid gap-3 md:grid-cols-3"><article className="rounded-xl border p-3" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface-raised)" }}><p className="font-semibold">Private by design</p><p className="mt-1 text-sm" style={{ color: "var(--text-secondary)" }}>An on-demand group query uses the existing member-only reply. Private watchlist and portfolio details never go to the family group.</p></article><article className="rounded-xl border p-3" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface-raised)" }}><p className="font-semibold">Exact symbol only</p><p className="mt-1 text-sm" style={{ color: "var(--text-secondary)" }}>For a spelling mistake, TradON shows confirmed choices. It never guesses a stock result.</p></article><article className="rounded-xl border p-3" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface-raised)" }}><p className="font-semibold">Saved and fresh</p><p className="mt-1 text-sm" style={{ color: "var(--text-secondary)" }}>Replies read one saved Radar record for speed. If the after-market batch is stale, TradON says so instead of showing old confirmation.</p></article></div>
      <div className="mt-4 flex flex-wrap items-center justify-between gap-3 rounded-xl border p-4" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface-raised)" }}><p className="max-w-3xl text-sm leading-6" style={{ color: "var(--text-secondary)" }}>While TradON is open, one lightweight Telegram listener waits for new messages without waking the market-data system. Telegram shows its native <strong>typing…</strong> indicator while a saved research result is being prepared. Use the buttons below to set the slash menu or check immediately after a fresh launch.</p><div className="flex flex-wrap gap-2"><button type="button" onClick={() => void configureCommandMenu()} disabled={!data?.configured || busy !== null} className="min-h-11 rounded-lg border px-4 text-sm font-bold disabled:opacity-50" style={{ borderColor: "var(--accent-up)", color: "var(--accent-up-text)" }}>{busy === "command-menu" ? "Setting menu…" : "Set Telegram / menu"}</button><button type="button" onClick={() => void processGcdCommands()} disabled={!data?.configured || busy !== null} className="min-h-11 rounded-lg px-4 text-sm font-bold disabled:opacity-50" style={{ backgroundColor: "var(--accent-up)", color: "var(--button-primary-text)" }}>{busy === "gcd-commands" ? "Checking…" : "Check Telegram commands now"}</button></div></div>
    </section>

    <section className="mt-5 rounded-2xl border p-5" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface)" }}>
      <div className="flex flex-wrap items-end justify-between gap-3"><div><p className="text-xs font-bold uppercase tracking-[0.16em]" style={{ color: "var(--accent-up-text)" }}>Approved sharing</p><h2 className="mt-1 text-xl font-bold">Send a research alert</h2><p className="mt-1 max-w-3xl text-sm leading-6" style={{ color: "var(--text-secondary)" }}>Use this after you filter or review a stock in GCD, Scanner Workspace, Combined Radar or Watchlist. It creates a research-only message, never a personal trade update.</p></div><span className="rounded-full px-3 py-2 text-xs font-bold" style={{ backgroundColor: "var(--surface-raised)", color: "var(--text-secondary)" }}>USER APPROVAL REQUIRED</span></div>
      <div className="mt-4 grid gap-3 md:grid-cols-2 xl:grid-cols-4">
        <article className="rounded-xl border p-3" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface-raised)" }}><p className="text-xs font-bold uppercase tracking-[0.12em]" style={{ color: "var(--accent-up-text)" }}>Family group</p><p className="mt-2 text-sm">Research source, reason, review zone and general risk reference.</p><p className="mt-2 text-xs" style={{ color: "var(--down-text)" }}>Never: portfolio, quantity, entry record, exits or P&amp;L.</p></article>
        <article className="rounded-xl border p-3" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface-raised)" }}><p className="text-xs font-bold uppercase tracking-[0.12em]" style={{ color: "var(--accent-up-text)" }}>Personal Telegram</p><p className="mt-2 text-sm">Receives the same research idea now. Private portfolio summaries require explicit sharing from the unlocked portfolio.</p></article>
      </div>
      <form className="mt-5 grid gap-3 lg:grid-cols-2" onSubmit={shareResearch}>
        <label><span className="mb-1 block text-xs font-semibold" style={{ color: "var(--text-secondary)" }}>Stock symbol</span><input required value={research.symbol} onChange={(event) => setResearch((value) => ({ ...value, symbol: event.target.value.toUpperCase() }))} placeholder="Example: TEXINFRA" className="min-h-11 w-full rounded-lg border px-3 text-sm" style={{ borderColor: "var(--border)", backgroundColor: "var(--input-bg)", color: "var(--text-primary)" }} /></label>
        <label><span className="mb-1 block text-xs font-semibold" style={{ color: "var(--text-secondary)" }}>Research status</span><select value={research.status} onChange={(event) => setResearch((value) => ({ ...value, status: event.target.value }))} className="min-h-11 w-full rounded-lg border px-3 text-sm" style={{ borderColor: "var(--border)", backgroundColor: "var(--input-bg)", color: "var(--text-primary)" }}><option>Ready for review</option><option>High-priority research</option><option>Watch closely</option><option>Cycle aligned</option></select></label>
        <label><span className="mb-1 block text-xs font-semibold" style={{ color: "var(--text-secondary)" }}>Source / evidence</span><input required value={research.sources} onChange={(event) => setResearch((value) => ({ ...value, sources: event.target.value }))} placeholder="Example: GCD Cycle + CSS + Scanner overlap" className="min-h-11 w-full rounded-lg border px-3 text-sm" style={{ borderColor: "var(--border)", backgroundColor: "var(--input-bg)", color: "var(--text-primary)" }} /></label>
        <label><span className="mb-1 block text-xs font-semibold" style={{ color: "var(--text-secondary)" }}>Review / buy zone</span><input value={research.review_zone} onChange={(event) => setResearch((value) => ({ ...value, review_zone: event.target.value }))} placeholder="Example: Review near ₹96–₹100" className="min-h-11 w-full rounded-lg border px-3 text-sm" style={{ borderColor: "var(--border)", backgroundColor: "var(--input-bg)", color: "var(--text-primary)" }} /></label>
        <label className="lg:col-span-2"><span className="mb-1 block text-xs font-semibold" style={{ color: "var(--text-secondary)" }}>Why it is on the radar</span><textarea required value={research.reason} onChange={(event) => setResearch((value) => ({ ...value, reason: event.target.value }))} placeholder="Example: Bullish GCD window is active and the stock is showing scanner overlap with technical alignment." className="min-h-24 w-full rounded-lg border px-3 py-2 text-sm" style={{ borderColor: "var(--border)", backgroundColor: "var(--input-bg)", color: "var(--text-primary)" }} /></label>
        <label><span className="mb-1 block text-xs font-semibold" style={{ color: "var(--text-secondary)" }}>Invalidation reference</span><input value={research.invalidation} onChange={(event) => setResearch((value) => ({ ...value, invalidation: event.target.value }))} placeholder="Example: Review again below ₹92" className="min-h-11 w-full rounded-lg border px-3 text-sm" style={{ borderColor: "var(--border)", backgroundColor: "var(--input-bg)", color: "var(--text-primary)" }} /></label>
        <label><span className="mb-1 block text-xs font-semibold" style={{ color: "var(--text-secondary)" }}>Context</span><input value={research.context} onChange={(event) => setResearch((value) => ({ ...value, context: event.target.value }))} placeholder="Optional chart or sector context" className="min-h-11 w-full rounded-lg border px-3 text-sm" style={{ borderColor: "var(--border)", backgroundColor: "var(--input-bg)", color: "var(--text-primary)" }} /></label>
        <label><span className="mb-1 block text-xs font-semibold" style={{ color: "var(--text-secondary)" }}>As-of date</span><input value={research.as_of} onChange={(event) => setResearch((value) => ({ ...value, as_of: event.target.value }))} className="min-h-11 w-full rounded-lg border px-3 text-sm" style={{ borderColor: "var(--border)", backgroundColor: "var(--input-bg)", color: "var(--text-primary)" }} /></label>
        <fieldset className="flex flex-wrap items-center gap-4 rounded-lg border px-3" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface-raised)" }}><legend className="sr-only">Recipients</legend><label className="flex min-h-11 items-center gap-2 text-sm font-semibold"><input type="checkbox" checked={sendPersonalResearch} onChange={(event) => setSendPersonalResearch(event.target.checked)} /> Personal</label><label className="flex min-h-11 items-center gap-2 text-sm font-semibold"><input type="checkbox" checked={sendFamilyResearch} onChange={(event) => setSendFamilyResearch(event.target.checked)} /> Family group</label></fieldset>
        <div className="lg:col-span-2 flex flex-wrap items-center justify-between gap-3 rounded-xl border p-4" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface-raised)" }}><p className="max-w-3xl text-xs leading-5" style={{ color: "var(--text-secondary)" }}>Message preview: <strong>TradON • Research candidate</strong> · {research.symbol || "SYMBOL"} — {research.status} · source, reason, optional review zone and invalidation reference · research-only disclaimer. No personal trade or portfolio values are included.</p><button type="submit" disabled={!data?.configured || busy !== null} className="min-h-11 rounded-lg px-4 text-sm font-bold disabled:opacity-50" style={{ backgroundColor: "var(--accent-up)", color: "var(--button-primary-text)" }}>{busy === "research-share" ? "Sending…" : "Send approved research alert"}</button></div>
      </form>
    </section>

    <section className="mt-5 rounded-2xl border p-5" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface)" }}>
      <div className="flex flex-wrap items-end justify-between gap-3"><div><h2 className="text-lg font-bold">Personal delivery list</h2><p className="mt-1 text-sm" style={{ color: "var(--text-secondary)" }}>{personalCount ? "Review receiver settings and actual delivery evidence above." : "No personal receiver has been added yet."}</p></div><span className="rounded-full px-3 py-1.5 text-xs font-bold" style={{ backgroundColor: "var(--surface-raised)", color: "var(--text-secondary)" }}>{personalCount} personal {personalCount === 1 ? "receiver" : "receivers"}</span></div>
      <div className="mt-4 grid gap-3 md:grid-cols-2">{recipients.filter((recipient) => recipient.recipient_type === "PERSONAL").map((recipient) => <article key={recipient.recipient_id} className="rounded-xl border p-4" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface-raised)" }}><div className="flex items-start justify-between gap-3"><div><p className="font-bold">{recipient.label}</p><p className="mt-1 text-xs" style={{ color: "var(--text-secondary)" }}>Chat {recipient.chat_id}</p></div><button type="button" onClick={() => void toggleRecipient(recipient.recipient_id, !recipient.enabled)} disabled={busy !== null} className="rounded-full border px-3 py-1 text-xs font-bold disabled:opacity-50" style={{ borderColor: recipient.enabled ? "var(--accent-up)" : "var(--border)", color: recipient.enabled ? "var(--accent-up-text)" : "var(--text-secondary)" }}>{busy === `toggle:${recipient.recipient_id}` ? "Saving…" : recipient.enabled ? "Enabled" : "Paused"}</button></div><button type="button" onClick={() => void testRecipient(recipient.recipient_id)} disabled={!data?.configured || !recipient.enabled || busy !== null} className="mt-4 min-h-10 rounded-lg border px-3 text-sm font-bold disabled:opacity-50" style={{ borderColor: "var(--accent-up)", color: "var(--accent-up-text)" }}>{busy === `test:${recipient.recipient_id}` ? "Sending…" : "Send test message"}</button></article>)}</div>
    </section>

    {recipients.filter((recipient) => recipient.recipient_type === "GROUP").length ? <section className="mt-5 rounded-2xl border p-5" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface)" }}><div><h2 className="text-lg font-bold">Family group delivery</h2><p className="mt-1 text-sm" style={{ color: "var(--text-secondary)" }}>This group receives approved general research. It never receives private portfolio or position data.</p></div><div className="mt-4 grid gap-3 md:grid-cols-2">{recipients.filter((recipient) => recipient.recipient_type === "GROUP").map((recipient) => <article key={recipient.recipient_id} className="rounded-xl border p-4" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface-raised)" }}><div className="flex items-start justify-between gap-3"><div><p className="font-bold">{recipient.label}</p><p className="mt-1 text-xs" style={{ color: "var(--text-secondary)" }}>Family group · Chat {recipient.chat_id}</p></div><button type="button" onClick={() => void toggleRecipient(recipient.recipient_id, !recipient.enabled)} disabled={busy !== null} className="rounded-full border px-3 py-1 text-xs font-bold disabled:opacity-50" style={{ borderColor: recipient.enabled ? "var(--accent-up)" : "var(--border)", color: recipient.enabled ? "var(--accent-up-text)" : "var(--text-secondary)" }}>{busy === `toggle:${recipient.recipient_id}` ? "Saving…" : recipient.enabled ? "Enabled" : "Paused"}</button></div><button type="button" onClick={() => void testRecipient(recipient.recipient_id)} disabled={!data?.configured || !recipient.enabled || busy !== null} className="mt-4 min-h-10 rounded-lg border px-3 text-sm font-bold disabled:opacity-50" style={{ borderColor: "var(--accent-up)", color: "var(--accent-up-text)" }}>{busy === `test:${recipient.recipient_id}` ? "Sending…" : "Send family test"}</button></article>)}</div></section> : null}

    {data?.recent_deliveries.length ? <section className="mt-5 rounded-2xl border p-5" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface)" }}><h2 className="text-lg font-bold">Recent delivery checks</h2><div className="mt-3 divide-y" style={{ borderColor: "var(--border)" }}>{data.recent_deliveries.map((delivery) => <div key={delivery.delivery_id} className="flex flex-wrap items-center justify-between gap-3 py-3 text-sm"><div><p className="font-semibold">{delivery.category.replaceAll("_", " ")}</p><p className="mt-1 text-xs" style={{ color: "var(--text-secondary)" }}>{delivery.error_message || delivery.message_preview}</p></div><span className="font-bold" style={{ color: delivery.status === "SENT" ? "var(--accent-up-text)" : delivery.status === "FAILED" ? "var(--down-text)" : "var(--text-secondary)" }}>{delivery.status}</span></div>)}</div></section> : null}
  </div>;
}
