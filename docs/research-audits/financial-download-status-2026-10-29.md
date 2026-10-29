# Financial data download — હાલની સ્થિતિ

તપાસનો સમય (UTC): 2026-10-29T10:07:24.676246+00:00

- NSE EQ universe: 2725 companies.
- Provider income history સાચવાયેલી companies: 311.
- Provider queue: 2384 બાકી; 308 partial; 28 unavailable; 5 retry.
- Official source URLsમાંથી સફળ downloads: 174; SHA256 પ્રમાણે 173 અલગ PDF files.
- Official downloads: L&T 32, HDFC Bank 141, TCS 1 (આ TCS annual report અગાઉ પણ archiveમાં હતો). એક જ PDFના એકથી વધુ links હોઈ શકે.
- Original source downloads: આશરે 416 MiB. Reports ઉપરાંત earnings presentations અને investor documents પણ સામેલ છે.

## શું ચાલુ છે?

સમગ્ર NSE provider queueનો બાકી run ચાલુ છે. દરેક company વચ્ચે 15 secondsનું અંતર છે. તાજેતરના requestsમાં આશરે 18.5 secondsનો કુલ સમય લાગ્યો હતો; બાકી queue માટે આશરે 12–15 hours લાગી શકે. Source response, retries, system sleep અને networkને કારણે સમય બદલાય છે. Run મહત્તમ 24 hours માટે bounded છે; source outage આવે તો વહેલો અટકી શકે. Saved queue ફરી શરૂ કરી શકાય છે.

Registered issuer sourcesની આ batch પૂર્ણ થઈ છે. આ NSEની બધી companiesની official-report collection પૂર્ણ થઈ હોવાનો દાવો નથી. દરેક companyની source-discovery સ્થિતિ CSVમાં દેખાય છે.

## શું બાકી છે?

TCSની main financials page/datasheet અને Infosysની archive page પર HTTP403 મળ્યો છે. આ entries blocked તરીકે નોંધાયેલી છે; કોઈ block bypass કરેલો નથી. અન્ય companies માટે official sources શોધવાનું અને તેમની history ભેગી કરવાનું બાકી છે.

Downloaded PDFsના numerical values હજી ચકાસીને import કરેલા નથી. PDF count એટલે quarter coverage નહીં. Reporting basis, EPS adjustments અને financial figuresની review પછી જ એ calculationમાં જશે.

[Company-wise inventory](financial-download-inventory-2026-10-29.csv)

આ report ઉપરના સમયનો snapshot છે. Download run આગળ વધે તેમ counts બદલાશે.
