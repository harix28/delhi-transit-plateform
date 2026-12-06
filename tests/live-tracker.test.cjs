const {test} = require('node:test');
const assert = require('node:assert/strict');
const {matchesRoute, feedMessage} = require('../frontend/live-tracker.js');
const vm = require('node:vm');
const fs = require('node:fs');
const path = require('node:path');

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
  assert.match(feedMessage({available:false, reason:'missing_key'}), /not available yet/);
  assert.match(feedMessage({available:false, reason:'unauthorized'}), /not available right now/);
  assert.match(feedMessage({available:true, vehicles:[]}), /No bus locations/);
  assert.match(feedMessage({available:true, vehicles:[{stale:true}]}), /too old/);
  assert.match(feedMessage({available:true, vehicles:[{stale:false}, {stale:true}]}), /^1 bus ·/);
  assert.match(feedMessage({synthetic:true}), /not real locations/);
});

test('one-second tracker updates reuse the shared feed without a second fetch', async () => {
  const source = fs.readFileSync(path.join(__dirname, '../frontend/rider.js'), 'utf8');
  const polling = source.slice(source.indexOf('function startAutoTrackerPolling()'), source.indexOf('const closeTrackerBtn'));
  let tick, interval;
  const updates = [];
  const fresh = {id:'BUS1', timestamp:1001, stale:false};
  const context = vm.createContext({
    trackerAutoTimer:null, trackerFeedRevision:-1, feedRevision:1, feedRequest:null,
    currentTrackedVehicle:{id:'BUS1',timestamp:1000}, vehicles:[fresh],
    currentTrackedRouteId:'2206',currentTrackedRouteName:'73',currentTrackedSegments:null,
    document:{hidden:false}, $:()=>({hidden:false}),
    setInterval:(fn,ms)=>{tick=fn;interval=ms;return 1;},clearInterval(){},
    openBusTracker:async (...args)=>updates.push(args)
  });
  vm.runInContext(polling, context);
  context.startAutoTrackerPolling();
  assert.equal(interval,1000);
  await tick();
  assert.equal(updates.length,0,'unchanged feed should not redraw');
  context.feedRevision=2;
  await tick();
  assert.equal(updates.length,1);
  assert.equal(updates[0][0],fresh);
  assert.equal(updates[0][4],true,'update the open tracker in place');
});

test('tracker opens route details while historical crowding is still pending and ignores an obsolete response', async () => {
  const source = fs.readFileSync(path.join(__dirname, '../frontend/rider.js'), 'utf8');
  const tracker = source.slice(source.indexOf('let currentTrackedVehicle'), source.indexOf('// Auto-Streaming Live Bus Tracker'));
  let finishCrowding;
  const pendingCrowding = new Promise(resolve => {finishCrowding = resolve;});
  const node = () => ({textContent:'', dataset:{}, replaceChildren(){}, setAttribute(){}, querySelectorAll(){return [];}});
  const nodes = Object.fromEntries(['bus-tracker-sheet','tracker-route-num','tracker-bus-reg','tracker-current-station','tracker-next-eta','stations-timeline-list','tracker-crowding-note'].map(id => [id,node()]));
  nodes['bus-tracker-sheet'].hidden = true;
  const requests = [];
  const context = vm.createContext({Intl, URLSearchParams, Map,
    $: id => nodes[id], element: () => node(), formatRoute: String,
    safeSetText: (id,text) => {nodes[id].textContent=text;},
    history:{pushState(){}},
    get: url => {requests.push(url); return url.startsWith('/crowding/') ? pendingCrowding : Promise.resolve({route_id:'2206',stops:[]});}
  });
  vm.runInContext(tracker, context);
  let completed = false;
  const opening = context.openBusTracker({id:'BUS1',route_id:'2206',timestamp:1000}, '2206', '73').then(() => {completed=true;});
  await new Promise(setImmediate);
  assert.equal(completed,true,'station loading must not await historical crowding');
  assert.equal(nodes['tracker-route-num'].textContent,'73');
  assert.ok(requests.some(url => url.startsWith('/transit/routes/2206/stops')));
  nodes['bus-tracker-sheet'].dataset.trackedRoute = 'another-route';
  finishCrowding({segments:[{level:'seats'}],coverage:1,confidence:'high'});
  await opening;
  await new Promise(setImmediate);
  assert.equal(vm.runInContext('currentTrackedSegments',context),null,'old crowding must not overwrite a different route');
});
