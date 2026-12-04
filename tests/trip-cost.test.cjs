const {test} = require('node:test');
const assert = require('node:assert/strict');
const cost = require('../frontend/trip-cost.js');
test('adult fares respect every distance boundary, including AC 10–12 km', () => {
  for (const [km, nonAC, ac] of [[0.1,5,10],[4,5,10],[4.001,10,15],[8,10,15],[8.001,10,20],[10,10,20],[10.001,15,20],[12,15,20],[12.001,15,25]]) {
    assert.equal(cost.fare(km), nonAC); assert.equal(cost.fare(km,'ac'), ac);
  }
});
test('connecting buses charge separately, then multiply passengers and return estimate', () => {
  const result = cost.total([{km:3,type:'non-ac'},{km:3,type:'ac'}],3,true);
  assert.equal(result.perPerson,15); assert.equal(result.oneWay,45); assert.equal(result.total,90);
  assert.deepEqual(result.legs.map(l=>l.fare),[5,10]);
});
test('invalid distances, passenger counts and missing geometry cannot produce a fare', () => {
  for (const km of [0,-1,NaN,Infinity,'4']) assert.throws(()=>cost.fare(km));
  for (const n of [0,21,1.5,NaN]) assert.throws(()=>cost.total([{km:3,type:'ac'}],n));
  assert.throws(()=>cost.journey({stops:12},'ac'));
});
test('route estimates sum bus geometry separately without charging transfer walking', () => {
  const result = cost.journey({legs:[
    {geometry:[[28,77],[28.01,77]],route:'A'},
    {geometry:[[28.1,77],[28.11,77]],route:'B'}
  ]},'non-ac',2);
  assert.equal(result.perPerson,10); assert.equal(result.total,20);
  assert.equal(result.legs[0].route,'A');
});
