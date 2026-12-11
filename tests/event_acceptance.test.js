// Synthetic private-event round-trip (no files from or writes to a real event).
const assert = require('node:assert/strict');
const C = require('../src/core.js');
const S = C.emptyState();
S.setupDone = true;
S.eventName = 'SYNTHETISCH – Cortana Kasse QA';
S.startCash = { 2000:2, 1000:3, 500:4, 200:10, 100:10, 50:10 };
const mark = S.nextId++, ticket = S.nextId++;
S.articles.push(
  {id:mark,name:'Marke',price:200,refund:200,stock:100,active:true,packs:[5,10]},
  {id:ticket,name:'Abendkasse',price:1500,refund:null,stock:null,active:true,packs:[]}
);
const sale = (id,qty) => ({articleId:id,qty,kind:'sale'});
const ret = (qty) => ({articleId:mark,qty,kind:'return'});
function cash(s, expected) { assert.equal(C.derive(s).cashTotal,expected); }
function transfer(s) {
  const t = JSON.parse(JSON.stringify(s));
  assert.equal(C.validate(t),null);
  assert.deepEqual(t,s);
  assert.deepEqual(C.derive(t),C.derive(s));
  return t;
}
cash(S,12500);
assert.deepEqual(C.makeChange(3000,C.derive(S).cash),{2000:1,1000:1});
C.bookSale(S,[sale(mark,20),sale(ticket,2)],{10000:1},{2000:1,1000:1});
cash(S,19500);
C.bookRedeem(S,mark,12);
assert.equal(C.derive(S).open,8);
C.bookSale(S,[ret(4)],{},{200:4});
cash(S,18700);
assert.equal(C.derive(S).open,4);
const D = transfer(S);
C.bookTokenTip(D,[ret(3)]);
cash(D,18700);
assert.equal(C.derive(D).open,1);
assert.equal(C.derive(D).tokenTips,600);
assert.equal(C.addTx(D,{type:'expense',cat:'Getränke',note:'QA Getränke',flow:-1340,cashOut:{1000:1,200:2}}).diff,-60);
cash(D,17300);
C.addTx(D,{type:'deposit',flow:5000,cashIn:{5000:1}});
cash(D,22300);
C.addTx(D,{type:'withdrawal',flow:-2000,cashOut:{2000:1}});
cash(D,20300);
C.addTx(D,{type:'exchange',flow:0,cashIn:{1000:1},cashOut:{500:2}});
cash(D,20300);
C.bookSale(D,[sale(ticket,1)],{1000:1,500:1,100:1},{},100);
cash(D,21900);
D.costs.push({id:D.nextId++,cat:'Location',note:'QA Miete',amount:4000,ts:1});
cash(D,21900);
// Individually calculated physical cash inventory (prior to count).
const counted = {10000:1,5000:1,1000:3,500:3,200:3,100:11,50:10};
assert.equal(C.bookCount(D,counted).diff,-200);
const expected = {cashTotal:21700,sales:8500,refunds:800,revenue:7100,costTotal:5340,
  diffs:-260,result:1500,resultIfAllReturned:1300,tips:700,tipsCash:100,tokenTips:600,
  open:1,openValue:200};
const verify = s => {
  const d = C.derive(s);
  for(const [key,value] of Object.entries(expected)) assert.equal(d[key],value,key);
  assert.equal(d.arts[mark].stock,84);
  assert.deepEqual(C.clean(d.cash),counted);
  assert.equal(d.arts[ticket].sold,3);
  const c = C.toCsv(s);
  for(const row of ['Ergebnis;15,00','Kassenbestand laut App;217,00',
    'Marke;2,00;2,00;20;4;12;3;1;40,00;8,00;84',
    'Trinkgeld für Helfer (nicht im Ergebnis);7,00']) assert.ok(c.includes(row),row);
};
verify(D);
const R=transfer(D);
verify(R);
// Correction/storno restores all financial and stock totals, not transaction audit history.
const t=C.bookSale(R,[sale(mark,2)],{100:4},{});
cash(R,22100);
C.correctTx(R,t.id,{lines:[{...t.lines[0],qty:1}]},{},{100:2});
cash(R,21900);
assert.equal(t.history.length,1);
assert.equal(t.history[0].flow,400);
assert.equal(t.flow,200);
C.voidTx(R,t.id);
assert.equal(t.voided,true);
verify(R);
verify(transfer(R));
console.log('PASS: synthetic end-to-end core, 2 JSON transfers, denomination inventory, CSV, correction and storno.');
console.log(JSON.stringify(expected));
