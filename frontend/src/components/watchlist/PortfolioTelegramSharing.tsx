"use client";
import { useEffect, useState } from "react";
import { getPortfolioTelegramSharing, savePortfolioTelegramSharing, getTelegramStatus } from "@/lib/api";

export function PortfolioTelegramSharing({portfolioId,token}:{portfolioId:string;token:string}) {
  const [enabled,setEnabled]=useState(false);
  const [recipient,setRecipient]=useState("");
  const [recipients,setRecipients]=useState<{recipient_id:string;label:string}[]>([]);
  const [busy,setBusy]=useState(true);
  const [message,setMessage]=useState("");
  const [loaded, setLoaded] = useState(false);
  useEffect(() => {
    let current = true;
    void Promise.all([getPortfolioTelegramSharing(portfolioId, token), getTelegramStatus().catch(() => null)])
      .then(([sharing, status]) => {
        if (!current) return;
        setEnabled(sharing.enabled);
        setRecipient(sharing.recipient_id || "");
        setRecipients(status?.recipients.filter(r => r.enabled && r.recipient_type === "PERSONAL") ?? []);
        setLoaded(true);
        if (!status && !sharing.enabled) setMessage("Could not load personal recipients.");
      })
      .catch(() => {
        if (current) setMessage("Could not read sharing settings. Unlock the portfolio again and retry.");
      })
      .finally(() => { if (current) setBusy(false); });
    return () => { current = false; };
  }, [portfolioId, token]);
  async function save(next:boolean) {
    setBusy(true);setMessage("");
    try { const result=await savePortfolioTelegramSharing(portfolioId,token,{enabled:next,recipient_id:recipient || null});setEnabled(result.enabled);setMessage(result.enabled?'Weekly summary sharing enabled for the selected personal recipient. No message was sent now.':'Portfolio Telegram sharing disabled.'); }
    catch {setMessage('Could not save sharing. Check your unlock session and personal recipient.');}
    finally {setBusy(false);}
  }
  return <section className="rounded-xl border p-5" style={{borderColor:"var(--border)",backgroundColor:"var(--surface)"}}><h2 className="text-lg font-bold">Private weekly Telegram review</h2><p className="mt-2 text-sm leading-6" style={{color:"var(--text-secondary)"}}>Optional Saturday summary of recorded positions and realised exits. Only the personal receiver you select can receive it; never the family group. Sharing stays enabled after locking until you explicitly disable it.</p><label className="mt-4 block text-sm font-semibold">Personal receiver<select value={recipient} onChange={e=>setRecipient(e.target.value)} disabled={!loaded || busy || enabled} className="mt-2 min-h-11 w-full rounded-lg border px-3" style={{borderColor:"var(--border)",backgroundColor:"var(--input-bg)",color:"var(--text-primary)"}}><option value="">Choose explicitly</option>{recipients.map(r=><option key={r.recipient_id} value={r.recipient_id}>{r.label}</option>)}</select></label><button type="button" onClick={()=>void save(!enabled)} disabled={!loaded || busy || (!enabled && !recipient)} className="mt-4 min-h-11 rounded-lg border px-4 font-semibold disabled:opacity-50" style={{borderColor:"var(--border)"}}>{busy?'Checking…':enabled?'Disable weekly sharing':'Enable for this receiver'}</button><p role="status" className="mt-3 text-sm">{message || (enabled?'Sharing ON for this portfolio.':'Sharing OFF until you choose a receiver and enable it.')}</p></section>;
}
