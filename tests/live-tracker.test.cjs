const {test} = require('node:test');
const assert = require('node:assert/strict');
const {matchesRoute, feedMessage} = require('../frontend/live-tracker.js');

const up = {route_id: '2206', route_short_name: '73UP', display_route: '73'};
const down = {route_id: '2205', route_short_name: '73DOWN', display_route: '73'};
const collision = {route_id: '73', route_short_name: '116ADOWN2', display_route: '116ADOWN2'};

test('public codes find buses with internal IDs without numeric collisions or prefix matches', () => {
  assert.equal(matchesRoute(up, 'code:73'), true);
  assert.equal(matchesRoute(down, 'code:73'), true);
  assert.equal(matchesRoute(collision, 'code:73'), false);
  assert.equal(matchesRoute({route_id:'other', route_short_name:'730UP'}, 'code:73'), false);
  assert.equal(matchesRoute({route_id:'', display_route:''}, 'code:73'), false);
});
test('resolved internal IDs retain the selected direction', () => {
  assert.equal(matchesRoute(up, '2206'), true);
  assert.equal(matchesRoute(down, '2206'), false);
  assert.equal(matchesRoute(collision, '73'), true);
  assert.equal(matchesRoute(up, '73'), false);
  assert.equal(matchesRoute(up, 'code:73DOWN'), false);
  assert.equal(matchesRoute(down, 'code:73DOWN'), true);
});
test('feed messages distinguish missing access, empty feeds, stale reports and demos', () => {
  assert.match(feedMessage({available:false, reason:'missing_key'}), /not configured/);
  assert.match(feedMessage({available:false, reason:'unauthorized'}), /denied/);
  assert.match(feedMessage({available:true, vehicles:[]}), /no buses reported/);
  assert.match(feedMessage({available:true, vehicles:[{stale:true}]}), /outdated/);
  assert.match(feedMessage({available:true, vehicles:[{stale:false}, {stale:true}]}), /^1 bus ·/);
  assert.match(feedMessage({synthetic:true}), /simulated/);
});
