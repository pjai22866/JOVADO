import Link from "next/link";
import type {CurrentFuture,HomeLive} from "@/lib/home-live";
import s from "./TwinPulseHome.module.css";
export type FocusNews={checked_at?:string;events:{title:string;starts_at:string;ends_on?:string;time_precision?:string;source:string;url?:string}[];issues:string[]};
const labels:Record<string,string>={CURRENT:"Current quotes",UNMAPPED:"Reference not mapped",AMBIGUOUS_MAPPING:"Ambiguous reference",NO_QUOTE:"Quote not returned",INVALID_QUOTE:"Invalid quote",UNVERIFIED_TIME:"Quote time unverified",PREVIOUS_SESSION:"Earlier-session trade",STALE_TRADE:"Last trade over 5 minutes old"};
const date=(v:string)=>new Date(v+"T12:00:00Z").toLocaleDateString("en-IN",{timeZone:"UTC",day:"2-digit",month:"short",year:"numeric"});
export function HomeResearchFocus({snapshot,futures,news,newsFailed,now}:{snapshot:HomeLive|null;futures:CurrentFuture[];news?:FocusNews;newsFailed:boolean;now:number}){
 const focus=snapshot?.focus;
 if(!focus)return null;
 const coverage=snapshot?.coverage_detail;
 const closing=focus.mode==="CLOSING";
 const verified=futures.filter(r=>r.classification_verified===true&&(closing?r.as_of?.slice(0,10)===snapshot?.session_date:now-Date.parse(r.quote_as_of||"")>=0&&now-Date.parse(r.quote_as_of||"")<=300000));
 const counts=Object.fromEntries(["LONG_BUILDUP","SHORT_BUILDUP","SHORT_COVERING","LONG_UNWINDING"].map(key=>[key,verified.filter(r=>r.group===key).length]));
 const newsAge=now-Date.parse(news?.checked_at||"");
 const newsReady=!newsFailed&&news&&newsAge>=0&&newsAge<=180000;
 const todayUS=new Intl.DateTimeFormat("en-CA",{timeZone:"America/New_York"}).format(now);
 const events=newsReady?news.events.filter(r=>r.starts_at.length===10?(r.ends_on||r.starts_at)>=todayUS&&Date.parse(r.starts_at)<=now+14*86400000:Date.parse(r.starts_at)>=now&&Date.parse(r.starts_at)<=now+14*86400000).slice(0,2):[];
 return <section className={`${s.panel} ${s.deskPanel}`} aria-label="Research focus summary"><header className={s.sectionHead}><div><p className={s.eyebrow}>Your research checklist</p><h2>{closing?"Closing review focus":"What deserves attention now"}</h2><p className={s.meta}>{closing?date(snapshot!.session_date!):new Date(focus.as_of||"").toLocaleString("en-IN",{timeZone:"Asia/Kolkata"})+" IST"} · Evidence for review</p></div></header><div className={s.focusGrid}>
 {focus.cards.map(card=><article key={card.key} className={s.focusItem}><h3>{card.title}</h3>{card.lines.map(line=><p key={line}>{line}</p>)}<Link className={s.textLink} href={card.href}>Inspect ↗</Link></article>)}
 <article className={s.focusItem}><h3>F&O interest</h3>{verified.length?<><p>{counts.LONG_BUILDUP} long buildup · {counts.SHORT_BUILDUP} short buildup</p><p>{counts.SHORT_COVERING} short covering · {counts.LONG_UNWINDING} long unwinding</p><small>{verified.length} contracts with verified classification, including other groups. Same-contract price/OI evidence.</small></>:<p>Matching price/OI evidence is not verified.</p>}<Link className={s.textLink} href="/research/market-maps">Inspect positioning ↗</Link></article>
 <article className={s.focusItem}><h3>Events & missing context</h3>{events.map(r=><p key={r.title+r.starts_at}>{r.title} · {r.starts_at.length===10?`${date(r.starts_at)}${r.ends_on&&r.ends_on!==r.starts_at?" – "+date(r.ends_on):""} (US dates; time not supplied)`:new Date(r.starts_at).toLocaleString("en-IN",{timeZone:"Asia/Kolkata"})+" IST"}{r.url&&<Link href={r.url}> · {r.source} ↗</Link>}</p>)}{!newsReady?<p>Calendar refresh is unverified.</p>:!events.length?<p>No upcoming events verified by the connected calendars.</p>:null}{newsReady&&news.issues.length>0&&<p className={s.caution}>Calendar/source coverage is incomplete; see the dated news section.</p>}<small>This is not complete market-moving news coverage.</small></article>
 </div>{coverage&&<details className={s.source}><summary>Coverage · {coverage.groups.CURRENT?.count||0}/{coverage.universe} current · {coverage.mapped} mapped</summary><div className={s.focusGrid}>{Object.entries(coverage.groups).map(([key,value])=><div key={key}><strong>{labels[key]||key}: {value.count}</strong>{value.examples.length>0&&<p className={s.meta}>Examples: {value.examples.join(", ")}</p>}</div>)}</div><p>{coverage.scope}</p></details>}<details className={s.source}><summary>How this checklist is read</summary>{focus.cards.map(card=><p key={card.key}><strong>{card.title}:</strong> {card.scope}</p>)}<p>{focus.scope}</p></details></section>;
}
