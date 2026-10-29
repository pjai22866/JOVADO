/** Display-only financial units. Stored amounts and calculations remain unchanged. */
export type FinancialUnit = 'amount' | 'per-share' | 'shares' | 'ratio' | 'percent' | 'tax-rate' | 'number';
export function financialUnit(label: string, explicitUnit?: string): FinancialUnit {
  if (explicitUnit === 'INR_PER_SHARE') return 'per-share';
  if (explicitUnit === 'COUNT') return 'number';
  if (explicitUnit === 'PERCENT') return 'percent';
  if (explicitUnit === 'RATIO') return 'ratio';
  const key = label.replace(/([a-z])([A-Z])/g,'$1 $2').toLowerCase().replace(/[^a-z0-9]+/g,' ').trim();
  if (/\beps\b|\bper share\b/.test(key)) return 'per-share';
  if (/\baverage shares\b|\bshares number\b|\bshares outstanding\b|\bnumber of shares\b/.test(key) || key === 'share issued') return 'shares';
  if (['roe','roa','roce','roic'].includes(key)) return 'number';
  if (key === 'tax rate for calcs') return 'tax-rate';
  if (/\bratio\b/.test(key)) return 'ratio';
  // Other rates are not assumed to be fractional percentages.
  if (/\brate\b|\bmargin\b|\byield\b|\bpercent(?:age)?\b|\bnumber of\b/.test(key)) return 'number';
  return 'amount';
}

function number(value: number, precision = 2) {
  return value.toLocaleString('en-IN',{minimumFractionDigits:precision,maximumFractionDigits:precision});
}
function currencyNumber(value: number, currency?: string | null, precision = 2) {
  return currency === 'INR'
    ? value.toLocaleString('en-IN',{style:'currency',currency:'INR',minimumFractionDigits:precision,maximumFractionDigits:precision})
    : `${currency ? currency+' ' : ''}${number(value,precision)}`;
}

export function formatFinancialValue(value: number | null | undefined, label: string, currency?: string | null, explicitUnit?: string): string {
  if(value == null || !Number.isFinite(value)) return '—';
  const unit=financialUnit(label,explicitUnit);
  if(unit === 'per-share') return currencyNumber(value,currency);
  if(unit === 'shares') return `${value.toLocaleString('en-IN',{maximumFractionDigits:2})} shares`;
  if(unit === 'number') return value.toLocaleString('en-IN',{maximumFractionDigits:4});
  if(unit === 'ratio') return `${number(value)}×`;
  if(unit === 'percent') return `${number(value)}%`;
  if(unit === 'tax-rate') return `${number(value*100)}%`;
  if(currency !== 'INR') return currencyNumber(value,currency);
  const crore=value/1e7;
  const magnitude=Math.abs(crore);
  // Do not round an actual nonzero amount to a displayed zero.
  if(magnitude > 0 && magnitude < 1e-8) return `${value < 0 ? '−' : ''}<₹0.00000001 Cr`;
  const precision=magnitude > 0 && magnitude < .01 ? Math.min(8,Math.max(2,Math.ceil(-Math.log10(magnitude))+1)) : 2;
  return `${currencyNumber(crore,'INR',precision)} Cr`;
}

export function financialExactValue(value: number | null | undefined, label: string, currency?: string | null, explicitUnit?: string): string | undefined {
  if(value == null || !Number.isFinite(value)) return undefined;
  return financialUnit(label,explicitUnit) === 'amount'
    ? `Stored amount: ${currencyNumber(value,currency,Math.max(2,Math.min(8,(String(value).split('.')[1]??'').length)))}`
    : `Stored value: ${value.toLocaleString('en-IN',{maximumFractionDigits:8})}`;
}
