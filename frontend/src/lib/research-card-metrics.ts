import type { CompanyFinancials } from './api.ts';
import type { FnoContextReport } from '../types/research-v2.ts';
const finite = (value: unknown): number | null => value == null || value === '' || !Number.isFinite(Number(value)) ? null : Number(value);

type Statement = CompanyFinancials['statements'][string];
function cell(statement: Statement | undefined, labels: string[], index: number) {
  if (statement?.status !== 'READY' || index < 0) return null;
  const row = labels.map(label => statement.rows.find(r => r.label === label)).find(Boolean);
  return finite(row?.values[index]);
}
function priorYearIndex(statement: Statement | undefined) {
  const latest = statement?.periods[0];
  if (!latest) return -1;
  const target = new Date(latest + 'T00:00:00Z');
  target.setUTCFullYear(target.getUTCFullYear() - 1);
  return statement!.periods.findIndex((p, i) => i > 0 && Math.abs(Date.parse(p) - target.getTime()) <= 7 * 86400000);
}
export function comparableGrowth(current: number | null, prior: number | null) {
  // Growth from a loss or a zero baseline is not a conventional positive YoY percentage.
  return current != null && prior != null && prior > 0 ? (current / prior - 1) * 100 : null;
}

export function adverseMove(value: unknown) {
  const n = finite(value);
  return n == null ? 'Unavailable' : `${n === 0 ? '' : '−'}${Math.abs(n).toFixed(2)}%`;
}
export function financialCardMetrics(data: CompanyFinancials | null) {
  const q = data?.statements.quarterly_income;
  const cash = data?.statements.annual_cash;
  const balance = data?.statements.annual_balance;
  const prior = priorYearIndex(q), priorBalance = priorYearIndex(balance);
  const revenue = cell(q, ['Total Revenue'], 0), previousRevenue = cell(q, ['Total Revenue'], prior);
  const profit = cell(q, ['Net Income'], 0), previousProfit = cell(q, ['Net Income'], prior);
  const operating = cell(q, ['Operating Income'], 0), previousOperating = cell(q, ['Operating Income'], prior);
  const margin = operating != null && revenue != null && revenue > 0 ? operating / revenue * 100 : null;
  const previousMargin = previousOperating != null && previousRevenue != null && previousRevenue > 0 ? previousOperating / previousRevenue * 100 : null;
  const debt = cell(balance, ['Total Debt'], 0), previousDebt = cell(balance, ['Total Debt'], priorBalance);
  const revenueGrowth = comparableGrowth(revenue, previousRevenue), profitGrowth = comparableGrowth(profit, previousProfit);
  const operatingCash = cell(cash, ['Operating Cash Flow', 'Total Cash From Operating Activities'], 0);
  const freeCash = cell(cash, ['Free Cash Flow'], 0);
  const summary = revenueGrowth == null || profitGrowth == null ? 'Comparable quarterly growth is incomplete; inspect the reported statements.' : `Revenue ${revenueGrowth >= 0 ? 'grew' : 'fell'} ${Math.abs(revenueGrowth).toFixed(1)}% and net profit ${profitGrowth >= 0 ? 'grew' : 'fell'} ${Math.abs(profitGrowth).toFixed(1)}% YoY.${operatingCash == null ? '' : ` Annual operating cash flow was ${operatingCash >= 0 ? 'positive' : 'negative'}.`}`;
  return { revenue, previousRevenue, profit, previousProfit, revenueGrowth, profitGrowth, margin, marginChange: margin == null || previousMargin == null ? null : margin - previousMargin, quarter: q?.periods[0], priorQuarter: prior >= 0 ? q?.periods[prior] : null,
    operatingCash, freeCash, cashPeriod: cash?.periods[0], debt, previousDebt, debtPeriod: balance?.periods[0], previousDebtPeriod: priorBalance >= 0 ? balance?.periods[priorBalance] : null, summary };
}

export function verifiedFuturesCard(fno?: FnoContextReport) {
  const b = fno?.futures.buildup;
  const verified = b?.status === 'READY' && !!b.contract_id && !!b.expiry && !!b.previous_date && !!b.current_date && b.previous_date < b.current_date && b.current_date === fno?.futures.confirmed_date;
  return { verified, expiry: b?.expiry ?? fno?.futures.front_expiry ?? null, previousDate: b?.previous_date ?? null, currentDate: b?.current_date ?? fno?.futures.confirmed_date ?? null,
    price: verified ? finite(b?.futures_price_change_pct) : null, oi: verified ? finite(b?.open_interest_change_pct) : null, positioning: verified ? b!.positioning : null };
}

export function futuresTrendAlignment(positioning: string | null, trend?: {status: string; state: string}) {
  if (!positioning || trend?.status !== 'READY') return 'Unavailable';
  if (['MIXED','NO_MATERIAL_CHANGE'].includes(positioning)) return 'Neutral';
  const bullish = ['LONG_BUILDUP','SHORT_COVERING'].includes(positioning);
  const bearish = ['SHORT_BUILDUP','LONG_UNWINDING'].includes(positioning);
  if (!bullish && !bearish) return 'Unavailable';
  if (!['BULLISH','BEARISH'].includes(trend.state)) return 'Mixed trend';
  return (bullish && trend.state === 'BULLISH') || (bearish && trend.state === 'BEARISH') ? 'Confirms' : 'Contradicts';
}

/** Same-period observations only; agreement does not establish accounting equivalence. */
export function compareFinancialSources(a: CompanyFinancials, b: CompanyFinancials) {
  const differences: Array<{section: string; period: string; label: string; selected: number; reference: number; selectedUnit?: string; referenceUnit?: string}> = [];
  let compared = 0;
  if (!a.currency || a.currency !== b.currency) return {compared, differences, currencyMatches:false};
  for (const [section, statement] of Object.entries(a.statements)) {
    const other = b.statements[section];
    if (!other) continue;
    const labels = new Map(other.rows.map(row=>[row.label,row]));
    for (const row of statement.rows) {
      const referenceRow = labels.get(row.label);
      if (!referenceRow) continue;
      const values = referenceRow.values;
      statement.periods.forEach((period,index)=>{
        const otherIndex=other.periods.indexOf(period);
        const selected=row.values[index];
        const reference=otherIndex < 0 ? null : values[otherIndex];
        if(selected == null || reference == null || !Number.isFinite(selected) || !Number.isFinite(reference)) return;
        compared += 1;
        if(Math.abs(selected-reference)>Math.max(0.000001,Math.max(Math.abs(selected),Math.abs(reference))*1e-10)) differences.push({section,period,label:row.label,selected,reference,...(row.unit?{selectedUnit:row.unit}:{}),...(referenceRow.unit?{referenceUnit:referenceRow.unit}:{})});
      });
    }
  }
  return {compared,differences,currencyMatches:true};
}
