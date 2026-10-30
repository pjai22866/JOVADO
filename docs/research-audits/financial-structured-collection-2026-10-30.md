# જરૂરી official financial data collection — 30 October 2026

બંને original-data collection processes backgroundમાં ચાલુ કર્યાં છે. આ snapshotનું કામ downloads અને evidence archive છે. Financials tableમાં unreviewed figures import કર્યા નથી અને scores/calculations ready ગણ્યાં નથી.

## Source selection

- NSEના public legacy તથા Integrated Filing indexesની 26 requests/snapshots સફળ રહ્યાં; કુલ 103,724 source entries તપાસવામાં આવી.
- Dated inventoryના 2,144 instruments માટે 33,299 distinct required XML URLs પસંદ થયા. Latest publication, એક preferred reporting basis, 20 quarter targets અને છ ઉપલબ્ધ annual fiscal ends આધારિત selection છે.
- Consolidated history હોય ત્યાં તે basis પસંદ કર્યો છે; consolidated ન હોય ત્યાં standalone. બંને basis ભેળવ્યા નથી. બીજા basisની source references index snapshotsમાં જાળવી છે.
- 492 unheld instruments માટે selected NSE XML ન મળતાં BSE fallback શરૂ કર્યો છે. BSE exact ticker, scrip code અને ISIN match પછી official inline-XBRL HTML/XML લે છે. તેના હાલના index windowથી સંપૂર્ણ જૂની history પ્રમાણિત થતી નથી.
- ETF/type hints અને unresolved identity casesને normal company download failure ગણ્યા નથી. કેટલાક BSE-only instruments પણ local EQ masterમાં છે. Abbottની original filingમાં NSE Symbol NOTLISTED છે; master correction અલગ reviewનો વિષય છે.
- આ processesથી **નવો PDF download: 0**. પહેલાની 174 files યથાવત્ છે. Structured sourcesમાં ચોક્કસ gap રહે ત્યારે જ જરૂરી PDF પસંદ કરવાનો રહેશે.

## Progress snapshot

30 October 2026, આશરે 09:15 IST:

| Store | Parsed original documents saved | Identity review originals | Schema/data review originals | Selected queue pending |
|---|---:|---:|---:|---:|
| NSE | 1,042 | 89 | 5 | 32,163 |
| BSE | 195 | — | 2 | Discovery ચાલુ |

આંકડા background activityથી વધતા રહેશે. BSEએ ત્યારે 18 instruments માટે source collection કર્યું હતું; 7 identity reviews અને 9 no-structured-link cases અલગ હતા. No-structured-linkનો અર્થ કે દુનિયામાં ક્યાંય report નથી એવો નથી.

તે પહેલાંની 09:13 ISTની live verificationમાં **1,156 saved originals**નાં SHA256 અને successful parsed-facts sidecars ચકાસ્યાં: failures 0. ત્યાર પછી પણ બંને jobsએ નવા records સાચવ્યા હોવાનું logs/statusમાં ચકાસ્યું. Resume, wrong-company rejection, schema review, same-URL publication revisions, duplicate selection, source restrictions અને backup માટે **20 focused tests પાસ** છે. Diff whitespace checks પણ પાસ છે.

તાજેતરના 100 NSE downloads આશરે 129 secondsમાં થયાં. તે ગતિએ બાકીના selected NSE batchનો અંદાજ લગભગ 12 કલાક છે. Network, access rejections, sleep અને document reviewથી સમય બદલાશે; તેને completion promise ગણવો નહીં.

## History અને recovery

- Original XML/inline-XBRL bytes lossless gzipમાં સાચવાય છે. Raw facts JSONમાં source values, context dates, units અને rounding attributes રહે છે; monetary scaling કે EPS comparison આપમેળે મંજૂર નથી.
- Source URL, source index, publication, checksum અને download/review states durable SQLite ledgersમાં છે. Already-saved originals checksum મેળ ખાતો હોય તો ફરી download થતા નથી.
- જૂના symbolવાળી filingની original copy જાળવાય છે, પરંતુ alias મંજૂર થયા વિના તેને હાલના symbolના calculationsમાં સ્વીકારવામાં આવતી નથી.
- બંને jobsના locks છૂટ્યા પછી એક one-shot finalizer archive ફરી ચકાસશે અને local recovery ZIP બનાવશે. તેમાં raw evidence, index metadata, પહેલાનાં original files અને consistent SQLite snapshots આવશે. ZIP CRC અને આખા ZIPનો SHA256 ચકાસાશે.
- Backup આ જ disk પર છે. PostgreSQL backup અને independent/off-device recovery અલગ છે; આ ZIPને સંપૂર્ણ app restore test તરીકે રજૂ કરાતો નથી.

## હાલની live files

- [NSE progress](/Users/jaimin/Documents/Codex/2026-09-04/jovado/data/financials/official-structured-status.json)
- [BSE progress](/Users/jaimin/Documents/Codex/2026-09-04/jovado/data/financials/official-bse-status.json)
- [Latest live verification](/Users/jaimin/Documents/Codex/2026-09-04/jovado/data/financials/official-collection-live-verification.json)
- [Stock-wise source/period gaps](/Users/jaimin/Documents/Codex/2026-09-04/jovado/data/financials/structured-period-coverage.json)
- [Operations guide](/Users/jaimin/Documents/Codex/2026-09-04/jovado/docs/operations/financial-history.md)

Collection path: `data/financials/`. Both collectors are one-shot bounded local workers with a 24-hour ceiling, not a newly installed daily schedule. The finalizer waits for them and writes `official-collection-final-audit.json` and a ZIP under `data/financials/backups/`. If a source blocks or the run stops with queued items, that final report will retain the gaps; it will not label Financials complete.

Mac અને internet ચાલુ રાખવા જરૂરી છે. હવે app launcher ફરી ખોલવાની જરૂર નથી. Sleep/offline દરમિયાન transfer થઈ શકશે નહીં. Raw collection પછી company identity, reporting basis, units, discrete-quarter/YTD distinction અને EPS comparability review કરીને જ canonical Financials import અને calculation verification પૂરાં કરવાના છે.
