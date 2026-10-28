import type {HomeLive} from './home-live';
export function homeChanges(before:HomeLive|null, after:HomeLive, watchlist:string[]=[]):string[]{
 if(!before?.usable||!after.usable||before.session_date!==after.session_date||before.checked_at===after.checked_at)return [];
 const a=Date.parse(before.checked_at||''),b=Date.parse(after.checked_at||'');
 if(!Number.isFinite(a)||!Number.isFinite(b)||b<=a||b-a>90000)return [];
 const rows:string[]=[];
 for(const current of after.sectors?.all||[]){const previous=before.sectors?.all.find(r=>r.index_name===current.index_name);if(!previous)continue;
 if(previous.relative_move_pct<=0 && current.relative_move_pct>=0.1)rows.push(`${current.index_name} now leads Nifty by ${current.relative_move_pct.toFixed(2)}pp.`);
 if(previous.relative_move_pct>=0 && current.relative_move_pct<=-0.1)rows.push(`${current.index_name} now trails Nifty by ${Math.abs(current.relative_move_pct).toFixed(2)}pp.`);
 }
 for(const symbol of watchlist){
  const old=before.stocks?.find(r=>r.symbol===symbol),current=after.stocks?.find(r=>r.symbol===symbol);
  if(old?.above_vwap!=null && current?.above_vwap!=null && old.above_vwap!==current.above_vwap)
   rows.push(`${symbol} moved ${current.above_vwap?"above":"below"} VWAP in the observed snapshots.`);
 }
 return rows.slice(0,8);
}
