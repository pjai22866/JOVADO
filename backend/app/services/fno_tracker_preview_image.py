"""Stone Mono evidence pages appended to the existing planning/intraday pages."""
from datetime import date
from app.services.planning_report_images import StonePainter, GREEN, RED, MUTED, TEXT, pp

ABBR={'LONG_BUILDUP':'LB','SHORT_BUILDUP':'SB','SHORT_COVERING':'SC','LONG_UNWINDING':'LU','MIXED':'Mix','PENDING':'Pending'}


def focus_rows(rows):
    result=[]
    for group,sign in [('LONG_BUILDUP',1),('SHORT_BUILDUP',-1)]:
        matches=[]
        for r in rows:
            strength=(r.get('strength') or {}).get('windows',{}).get('5')
            if strength is None or strength*sign<=0: continue
            qualifying=[c for c in r['contracts'] if c['windows']['5'].get('group')==group]
            if qualifying: matches.append({**r, 'selected_contract': qualifying[0]})
        matches.sort(key=lambda r:(-r['selected_contract']['windows']['5']['counts'].get(group,0),r['symbol']))
        result+=matches[:3]
    return result


def current_cycles(candidates, as_of):
    """A stored UPCOMING label cannot override an already elapsed anchor."""
    day=date.fromisoformat(str(as_of)[:10])
    valid=[]
    for c in candidates:
        cycle=c.get('cycle',{})
        try: anchor=date.fromisoformat(str(cycle.get('anchor_date'))[:10])
        except (ValueError,TypeError): continue
        if cycle.get('state')=='UPCOMING' and anchor>=day:
            valid.append(c)
        # ACTIVE needs a verified end date. Do not infer a boundary from duration.
        elif cycle.get('state')=='ACTIVE':
            try: end=date.fromisoformat(str(cycle.get('end_date'))[:10])
            except (ValueError,TypeError): continue
            if anchor<=day<=end:valid.append(c)
    return sorted(valid,key=lambda c:str(c['cycle']['anchor_date']))


def render_context(data, options, now):
    out=[];rows=data['rows'];day=data['as_of']
    p=StonePainter();p.header('F&O Activity Map · 5-session view',now,day,'Evidence 1 / 3')
    p.panel(30,130,1440,126,'All stocks · front and next expiry OI changes kept separate')
    p.text(46,174,f'{len(rows)} stocks · all expiries retained in data · alphabetical order',25,bold=True)
    p.text(46,215,'LB long buildup | SB short buildup | SC short covering | LU long unwinding | grey = mixed / pending',18,MUTED,width=1408)
    for i,r in enumerate(rows):
        col=i%10;line=i//10;x=30+col*144;y=280+line*53;v=r['front']['windows']['5'];g=v.get('group','PENDING')
        positive=g in ('LONG_BUILDUP','SHORT_COVERING');negative=g in ('SHORT_BUILDUP','LONG_UNWINDING')
        strength=min(abs(v.get('oi_change_pct',0)),50)/50
        base=(46,125,91) if positive else (184,58,58) if negative else (180,180,175)
        white=(250,250,248);alpha=.10+.28*strength if positive or negative else .12
        fill=tuple(round(a*alpha+b*(1-alpha)) for a,b in zip(base,white))
        p.draw.rounded_rectangle((x,y,x+138,y+47),radius=5,fill=fill)
        p.text(x+6,y+3,r['symbol'],15,bold=True,width=126)
        p.text(x+6,y+20,f"Front {ABBR[g]} {pp(v.get('oi_change_pct'))}%",11,GREEN if positive else RED if negative else MUTED,width=126)
        next_w=r['contracts'][1]['windows']['5'] if len(r['contracts'])>1 else {}
        p.text(x+6,y+34,f"Next {ABBR[next_w.get('group','PENDING')]} {pp(next_w.get('oi_change_pct'))}%",11,MUTED,width=126)
    p.panel(30,1470,1440,80)
    p.text(46,1485,'Colour = futures price direction; tint = capped absolute 5D OI change. OI growth alone is not bullish.',18,width=1408)
    p.text(46,1515,'Expiry proximity matters: near and next contracts remain separate. Tiny sign changes are not filtered yet.',17,MUTED,width=1408)
    p.footer('DESIGN PREVIEW · Completed data only · No investor identity inferred · No Telegram delivery enabled')
    out.append(p.png())
    selected=focus_rows(rows)
    p=StonePainter();p.header('F&O Focus · Independent confirmations',now,day,'Evidence 2 / 3')
    p.panel(30,130,1440,112,'Selection shown explicitly')
    p.text(46,173,'Up to 3 LB + positive 5D vs Nifty; up to 3 SB + negative 5D vs Nifty.',22,bold=True,width=1408)
    p.text(46,210,'Nearest qualifying expiry per stock; sorted by matching daily buildup count, then symbol. Not a trade score.',17,MUTED,width=1408)
    for i,r in enumerate(selected):
        x=30+(i%2)*726;y=265+(i//2)*415;f=r['selected_contract'];s=r['strength'];d=r['delivery'];season=r['seasonality'];g=r['gcd'];w=f['windows']['5'];w10=f['windows']['10']
        p.panel(x,y,714,398,r['symbol']+' · '+ABBR[w['group']])
        lines=[f"Expiry {f['expiry']}"+(' · rollover watch' if f['rollover_watch'] else ''),
          f"5D Price {pp(w.get('price_change_pct'))}% · OI {pp(w.get('oi_change_pct'))}% · {w['counts'].get(w['group'],0)}/5 {ABBR[w['group']]} sessions",
          f"10D {ABBR[w10.get('group','PENDING')]} · Price {pp(w10.get('price_change_pct'))}% · OI {pp(w10.get('oi_change_pct'))}%",
          'Last 3 sessions: '+' → '.join(ABBR[a] for a in w['last_three']),
          f"vs Nifty: 5D {pp(s['windows']['5'])}pp · 10D {pp(s['windows']['10'])}pp",
          'Sector 5D: '+(' / '.join(name.replace('Nifty ','')+' '+pp(v.get('5'))+'pp' for name,v in s['sector_windows'].items()) or 'Membership pending'),
          f"Delivery {d.get('data_as_of')}: 5D/prior15D {d.get('short_trend')} · OBV {d.get('obv',{}).get('trend')}"]
        if 'mean_pct' in season:lines.append(f"Month {season['month']} history: mean {float(season['mean_pct']):+.2f}% · {season['years']} years · last {season['last_year']}")
        else:lines.append('Seasonality: Pending history')
        cs=(g.get('payload') or {}).get('candidates',[])
        eligible=current_cycles(cs,day)
        if eligible:
            cycle=eligible[0]['cycle'];lines.append(f"GCD {g['as_of']}: {cycle.get('direction')} · {cycle.get('state')} · {cycle.get('anchor_date')}")
            lines.append('Validation '+str(cycle.get('validation',{}).get('status','Pending'))+f' · {len(cs)} cycles retained in data')
        else:
            lines.append(f"GCD {g['as_of']}: Current window not date-verified" if cs else f"GCD {g['as_of']}: No stored candidate")
            if cs:lines.append(f'{len(cs)} stored cycles retained; elapsed/unverified windows excluded')
        for j,line in enumerate(lines):p.text(x+15,y+51+j*32,line,17,MUTED if j in (0,6,7,8,9) else TEXT,width=684)
    p.footer('DESIGN PREVIEW · Delivery = canonical weighted calculation · Monthly history is context, not current intraday flow')
    out.append(p.png())
    p=StonePainter();p.header('F&O Strike Watch · Dated option activity',now,day,'Evidence 3 / 3')
    p.panel(30,130,1440,114,options['symbol']+' · completed option archive')
    p.text(46,174,f"Session {options['as_of']} vs {options['prior_session']} · Expiry and strike matched exactly",22,bold=True,width=1408)
    p.text(46,210,'Existing OI and new OI change are separate. This page does not claim live options coverage.',18,MUTED,width=1408)
    for i,e in enumerate(options['expiries'][:3]):
        y=265+i*410
        for x,title,key in [(30,'Largest existing OI','largest_existing'),(756,'Largest absolute OI change','largest_changes')]:
            p.panel(x,y,714,390,str(e['expiry'])+' · '+title)
            for xx,t in [(x+16,'Strike / side'),(x+235,'OI units'),(x+395,'Change units'),(x+560,'Volume*')]:p.text(xx,y+52,t,15,MUTED,True)
            for j,r in enumerate(e[key]):
                yy=y+88+j*43
                p.text(x+16,yy,f"{float(r['strike']):g} {r['option_type']}",19,bold=True)
                p.text(x+235,yy,f"{r['oi']:,}",17)
                p.text(x+395,yy,f"{r['oi_change']:+,}" if r['oi_change'] is not None else 'Pending',17,GREEN if (r['oi_change'] or 0)>0 else RED if (r['oi_change'] or 0)<0 else MUTED)
                p.text(x+560,yy,str(r['volume']) if r['volume'] is not None else 'Pending',16,width=135)
            p.text(x+16,y+355,'Six rows shown; all strikes retained in evidence JSON.',15,MUTED,width=680)
    p.footer('DESIGN PREVIEW · *Volume in stored source units, normalisation pending · IV/spread/live snapshot collection pending')
    out.append(p.png())
    return out
