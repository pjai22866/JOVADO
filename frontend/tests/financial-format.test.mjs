import {test} from 'node:test';
import assert from 'node:assert/strict';
import {formatFinancialValue,financialExactValue} from '../src/lib/financial-format.ts';

test('rupee financial amounts display in crore while the exact value stays available',()=>{
 assert.equal(formatFinancialValue(2670210000000,'Total Revenue','INR'),'₹2,67,021.00 Cr');
 assert.equal(formatFinancialValue(-128450000000,'Investing Cash Flow','INR'),'-₹12,845.00 Cr');
 assert.equal(formatFinancialValue(0,'Net Income','INR'),'₹0.00 Cr');
 assert.match(financialExactValue(2670210000000,'Total Revenue','INR'),/26,70,21,00,00,000/);
 assert.equal(formatFinancialValue(null,'Total Revenue','INR'),'—');
 assert.notEqual(formatFinancialValue(1,'Net Income','INR'),'₹0.00 Cr');
});

test('EPS, shares and ratios cannot be accidentally divided by one crore',()=>{
 assert.equal(formatFinancialValue(136.01,'Diluted EPS','INR'),'₹136.01');
 assert.equal(formatFinancialValue(10,'Basic EPS','INR'),'₹10.00');
 assert.equal(formatFinancialValue(3618087518,'Ordinary Shares Number','INR'),'3,61,80,87,518 shares');
 assert.equal(formatFinancialValue(.25,'Tax Rate For Calcs','INR'),'25.00%');
 assert.equal(formatFinancialValue(.87,'Debt / Equity Ratio','INR'),'0.87×');
 assert.equal(formatFinancialValue(18.2,'ROE','INR','PERCENT'),'18.20%');
 assert.equal(formatFinancialValue(50000000,'Share Capital','INR'),'₹5.00 Cr');
});

test('foreign or unspecified currency never gets relabelled as rupees',()=>{
 assert.equal(formatFinancialValue(10000000,'Total Revenue','USD'),'USD 1,00,00,000.00');
 assert.equal(formatFinancialValue(10000000,'Total Revenue',null),'1,00,00,000.00');
 assert.equal(formatFinancialValue(Infinity,'Total Revenue','INR'),'—');
});
