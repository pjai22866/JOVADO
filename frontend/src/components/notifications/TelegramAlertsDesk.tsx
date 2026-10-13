"use client";

import { FormEvent, useCallback, useEffect, useState } from "react";
import {
  addTelegramRecipient,
  ApiError,
  discoverTelegramChats,
  getTelegramStatus,
  saveTelegramBotToken,
  sendTelegramTest,
  TelegramStatus,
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

  const recipients = data?.recipients ?? [];
  const knownChatIds = new Set(recipients.map((recipient) => recipient.chat_id));

  return <div className="mx-auto max-w-7xl px-4 py-7 md:px-6">
    <section className="rounded-2xl border p-5 md:p-7" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface)" }}>
      <p className="text-xs font-bold uppercase tracking-[0.16em]" style={{ color: "var(--accent-up-text)" }}>Personal notification setup</p>
      <div className="mt-2 flex flex-wrap items-start justify-between gap-4">
        <div><h1 className="text-3xl font-bold">Telegram alerts</h1><p className="mt-2 max-w-3xl text-sm leading-6" style={{ color: "var(--text-secondary)" }}>Connect one bot to your own Telegram accounts first. The same account on two phones needs only one receiver because Telegram already keeps both devices in sync.</p></div>
        <span className="rounded-full px-3 py-2 text-xs font-bold" style={{ backgroundColor: data?.configured ? "var(--accent-dim)" : "color-mix(in srgb, var(--down-text) 16%, transparent)", color: data?.configured ? "var(--accent-up-text)" : "var(--down-text)" }}>{data?.configured ? "BOT CONNECTED" : "BOT NOT CONNECTED"}</span>
      </div>
      <div className="mt-5 rounded-xl border p-4 text-sm" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface-raised)" }}><strong>Safe start:</strong> Automatic scanner and trade alerts are off. First confirm a test message on every personal receiver. Family-group delivery can be added later without changing these personal receivers.</div>
    </section>

    {message ? <p className="mt-4 rounded-lg border px-4 py-3 text-sm" role="status" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface)", color: "var(--text-secondary)" }}>{message}</p> : null}

    <div className="mt-5 grid gap-5 xl:grid-cols-[minmax(0,0.92fr)_minmax(0,1.08fr)]">
      <section className="rounded-2xl border p-5" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface)" }}>
        <h2 className="text-lg font-bold">1. Connect your bot</h2>
        {data?.configured ? <div className="mt-3"><p className="text-sm leading-6" style={{ color: "var(--text-secondary)" }}>Your token is saved only in this Mac&apos;s local JOVADO settings and is never displayed again.</p><button type="button" onClick={() => void verify()} disabled={busy !== null} className="mt-4 min-h-11 rounded-lg px-4 text-sm font-bold disabled:opacity-50" style={{ backgroundColor: "var(--accent-up)", color: "var(--button-primary-text)" }}>{busy === "verify" ? "Checking…" : "Verify bot connection"}</button></div> : <form className="mt-4 space-y-3" onSubmit={connectBot}><p className="text-sm leading-6" style={{ color: "var(--text-secondary)" }}>Create a bot with Telegram&apos;s BotFather, then paste the bot token here. This field is password-protected and clears after saving.</p><label className="block"><span className="mb-1 block text-xs font-semibold" style={{ color: "var(--text-secondary)" }}>Bot token</span><input required type="password" autoComplete="off" value={token} onChange={(event) => setToken(event.target.value)} placeholder="123456:ABC..." className="min-h-11 w-full rounded-lg border px-3 text-sm" style={{ borderColor: "var(--border)", backgroundColor: "var(--input-bg)", color: "var(--text-primary)" }} /></label><button type="submit" disabled={busy !== null || !token.trim()} className="min-h-11 rounded-lg px-4 text-sm font-bold disabled:opacity-50" style={{ backgroundColor: "var(--accent-up)", color: "var(--button-primary-text)" }}>{busy === "connect" ? "Saving…" : "Save local bot connection"}</button></form>}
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
      <div className="flex flex-wrap items-end justify-between gap-3"><div><h2 className="text-lg font-bold">Personal delivery list</h2><p className="mt-1 text-sm" style={{ color: "var(--text-secondary)" }}>{recipients.length ? "Test every enabled receiver before we turn on any market alert." : "No personal receiver has been added yet."}</p></div><span className="rounded-full px-3 py-1.5 text-xs font-bold" style={{ backgroundColor: "var(--surface-raised)", color: "var(--text-secondary)" }}>{recipients.length} personal {recipients.length === 1 ? "receiver" : "receivers"}</span></div>
      <div className="mt-4 grid gap-3 md:grid-cols-2">{recipients.filter((recipient) => recipient.recipient_type === "PERSONAL").map((recipient) => <article key={recipient.recipient_id} className="rounded-xl border p-4" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface-raised)" }}><div className="flex items-start justify-between gap-3"><div><p className="font-bold">{recipient.label}</p><p className="mt-1 text-xs" style={{ color: "var(--text-secondary)" }}>Chat {recipient.chat_id}</p></div><button type="button" onClick={() => void toggleRecipient(recipient.recipient_id, !recipient.enabled)} disabled={busy !== null} className="rounded-full border px-3 py-1 text-xs font-bold disabled:opacity-50" style={{ borderColor: recipient.enabled ? "var(--accent-up)" : "var(--border)", color: recipient.enabled ? "var(--accent-up-text)" : "var(--text-secondary)" }}>{busy === `toggle:${recipient.recipient_id}` ? "Saving…" : recipient.enabled ? "Enabled" : "Paused"}</button></div><button type="button" onClick={() => void testRecipient(recipient.recipient_id)} disabled={!data?.configured || !recipient.enabled || busy !== null} className="mt-4 min-h-10 rounded-lg border px-3 text-sm font-bold disabled:opacity-50" style={{ borderColor: "var(--accent-up)", color: "var(--accent-up-text)" }}>{busy === `test:${recipient.recipient_id}` ? "Sending…" : "Send test message"}</button></article>)}</div>
    </section>

    {recipients.filter((recipient) => recipient.recipient_type === "GROUP").length ? <section className="mt-5 rounded-2xl border p-5" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface)" }}><div><h2 className="text-lg font-bold">Family group delivery</h2><p className="mt-1 text-sm" style={{ color: "var(--text-secondary)" }}>This group receives nothing automatically yet. Send one controlled test first.</p></div><div className="mt-4 grid gap-3 md:grid-cols-2">{recipients.filter((recipient) => recipient.recipient_type === "GROUP").map((recipient) => <article key={recipient.recipient_id} className="rounded-xl border p-4" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface-raised)" }}><div className="flex items-start justify-between gap-3"><div><p className="font-bold">{recipient.label}</p><p className="mt-1 text-xs" style={{ color: "var(--text-secondary)" }}>Family group · Chat {recipient.chat_id}</p></div><button type="button" onClick={() => void toggleRecipient(recipient.recipient_id, !recipient.enabled)} disabled={busy !== null} className="rounded-full border px-3 py-1 text-xs font-bold disabled:opacity-50" style={{ borderColor: recipient.enabled ? "var(--accent-up)" : "var(--border)", color: recipient.enabled ? "var(--accent-up-text)" : "var(--text-secondary)" }}>{busy === `toggle:${recipient.recipient_id}` ? "Saving…" : recipient.enabled ? "Enabled" : "Paused"}</button></div><button type="button" onClick={() => void testRecipient(recipient.recipient_id)} disabled={!data?.configured || !recipient.enabled || busy !== null} className="mt-4 min-h-10 rounded-lg border px-3 text-sm font-bold disabled:opacity-50" style={{ borderColor: "var(--accent-up)", color: "var(--accent-up-text)" }}>{busy === `test:${recipient.recipient_id}` ? "Sending…" : "Send family test"}</button></article>)}</div></section> : null}

    {data?.recent_deliveries.length ? <section className="mt-5 rounded-2xl border p-5" style={{ borderColor: "var(--border)", backgroundColor: "var(--surface)" }}><h2 className="text-lg font-bold">Recent delivery checks</h2><div className="mt-3 divide-y" style={{ borderColor: "var(--border)" }}>{data.recent_deliveries.map((delivery) => <div key={delivery.delivery_id} className="flex flex-wrap items-center justify-between gap-3 py-3 text-sm"><div><p className="font-semibold">{delivery.category.replaceAll("_", " ")}</p><p className="mt-1 text-xs" style={{ color: "var(--text-secondary)" }}>{delivery.error_message || delivery.message_preview}</p></div><span className="font-bold" style={{ color: delivery.status === "SENT" ? "var(--accent-up-text)" : delivery.status === "FAILED" ? "var(--down-text)" : "var(--text-secondary)" }}>{delivery.status}</span></div>)}</div></section> : null}
  </div>;
}
