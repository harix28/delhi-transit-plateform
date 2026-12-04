/* Dedicated cost screen and device-local rider preferences. */
(() => {
  'use strict';
  const money = n => '₹' + n.toLocaleString('en-IN');
  const screen = element('section', '');
  screen.id = 'fare-screen'; screen.className = 'full-screen'; screen.hidden = true;
  screen.innerHTML = `
    <span class="kicker">KNOW BEFORE YOU GO</span><h1>Trip cost</h1>
    <p class="screen-subtitle">One bus or a change along the way. See what each ride costs.</p>
    <div class="cost-mode" role="group" aria-label="Calculation method">
      <button type="button" id="cost-route-mode" aria-pressed="true">Find by stops</button>
      <button type="button" id="cost-distance-mode" aria-pressed="false">Enter distance</button>
    </div>
    <form id="cost-form" class="surface">
      <div id="cost-route-fields">
        <label for="cost-from">From</label><input id="cost-from" list="cost-from-stops" autocomplete="off" placeholder="Search your starting stop" required maxlength="200"><datalist id="cost-from-stops"></datalist>
        <button type="button" id="cost-swap" class="text-button">Swap stops</button>
        <label for="cost-to">To</label><input id="cost-to" list="cost-to-stops" autocomplete="off" placeholder="Search your destination" required maxlength="200"><datalist id="cost-to-stops"></datalist>
        <label for="cost-connections">Route choices</label><select id="cost-connections"><option value="1">Direct and one bus change</option><option value="0">Direct buses only</option></select>
        <label for="cost-depart">Departure time · India</label><input id="cost-depart" type="datetime-local" required>
        <label for="cost-type">Estimate fares for</label><select id="cost-type"><option value="non-ac">Non-AC buses</option><option value="ac">AC buses</option></select>
        <p class="field-hint">Bus type is a fare choice. It does not confirm which type will run.</p>
      </div>
      <div id="cost-distance-fields" hidden>
        <label for="cost-leg-count">How many buses?</label><select id="cost-leg-count"><option value="1">One bus · direct</option><option value="2">Two buses · one change</option></select>
        <div class="cost-distance-leg"><h2>First bus</h2><label for="cost-km-1">Distance on this bus (km)</label><input id="cost-km-1" type="number" min="0.01" max="300" step="0.01" placeholder="e.g. 6.5" disabled required>
          <label for="cost-type-1">Bus type</label><select id="cost-type-1"><option value="non-ac">Non-AC</option><option value="ac">AC</option></select></div>
        <div id="cost-second-leg" class="cost-distance-leg" hidden><h2>Second bus</h2><label for="cost-km-2">Distance on this bus (km)</label><input id="cost-km-2" type="number" min="0.01" max="300" step="0.01" placeholder="e.g. 4" disabled required>
          <label for="cost-type-2">Bus type</label><select id="cost-type-2"><option value="non-ac">Non-AC</option><option value="ac">AC</option></select></div>
      </div>
      <div class="cost-two-columns"><div><label for="cost-passengers">Adult passengers</label><input id="cost-passengers" type="number" min="1" max="20" step="1" value="1" required></div><div><label for="cost-trip">Journey</label><select id="cost-trip"><option value="one-way">One way</option><option value="return">Return estimate</option></select></div></div>
      <button class="primary" id="cost-submit" type="submit">Calculate cost</button>
    </form>
    <p id="cost-status" role="status" aria-live="polite"></p>
    <div id="cost-results" aria-live="polite"></div>
    <details class="cost-explainer surface"><summary>How fares are calculated</summary>
      <p>Each bus needs a separate ticket. Walking has no bus fare. These are adult city-bus estimates; concessions and special services are not included.</p>
      <p>Non-AC: up to 4 km ₹5; up to 10 km ₹10; above 10 km ₹15.</p>
      <p>AC: up to 4 km ₹10; up to 8 km ₹15; up to 12 km ₹20; above 12 km ₹25.</p>
      <p>Route distances are estimated from map geometry and may differ from official fare stages. Confirm the actual fare before boarding. A return estimate doubles the outward cost; return routes and bus types may differ.</p>
      <a href="https://delhitourism.gov.in/transport/city_bus.html" target="_blank" rel="noopener">Published Delhi Tourism fare table</a>
    </details>`;
  $('screen-panels').append(screen);
  let mode = 'route', revision = 0, searchController = null;
  const stopChoices = new Map();
  for (const which of ['from', 'to']) {
    const input = $('cost-' + which); let timer, request = 0;
    input.addEventListener('input', () => {
      clearTimeout(timer); const current = ++request;
      timer = setTimeout(async () => {
        const query = input.value.trim(); if (query.length < 2 || stopChoices.has(query)) return;
        try {
          const data = await get('/stops?' + new URLSearchParams({q:query, limit:12}));
          if (request !== current) return;
          const list = $('cost-' + which + '-stops'); list.replaceChildren();
          for (const stop of data.stops || []) {
            const label = stop.stop_name + ' · ' + stop.stop_id;
            stopChoices.set(label, stop);
            const option = element('option', ''); option.value = label; list.append(option);
          }
          $('cost-status').textContent = data.stops?.length ? 'Choose a matching stop from the suggestions.' : 'No matching stops. Try a nearby stop name, or enter distance instead.';
        } catch { if (request === current) $('cost-status').textContent = 'Stop search is unavailable. You can still use Enter distance.'; }
      }, 250);
    });
  }
  function clearResults() {
    revision++; searchController?.abort(); $('cost-results').replaceChildren();
    $('cost-status').textContent = ''; $('cost-submit').disabled = false;
    $('cost-submit').textContent = 'Calculate cost';
  }
  $('cost-form').addEventListener('input', clearResults);
  $('cost-form').addEventListener('change', clearResults);
  function updateFields() {
    const manual = mode === 'distance', second = $('cost-leg-count').value === '2';
    $('cost-route-fields').hidden = manual; $('cost-distance-fields').hidden = !manual;
    for (const id of ['cost-from','cost-to','cost-depart']) $(id).disabled = manual;
    $('cost-km-1').disabled = !manual; $('cost-km-2').disabled = !manual || !second;
    $('cost-second-leg').hidden = !second;
    $('cost-route-mode').setAttribute('aria-pressed', String(!manual));
    $('cost-distance-mode').setAttribute('aria-pressed', String(manual));
    clearResults();
  }
  $('cost-route-mode').onclick = () => {mode = 'route'; updateFields();};
  $('cost-distance-mode').onclick = () => {mode = 'distance'; updateFields();};
  $('cost-leg-count').onchange = updateFields;
  $('cost-swap').onclick = () => {const from = $('cost-from').value; $('cost-from').value = $('cost-to').value; $('cost-to').value = from; clearResults();};
  window.prepareTripCost = () => {
    if (!$('cost-depart').value) $('cost-depart').value = new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Kolkata',year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hourCycle:'h23'}).format(new Date()).replace(' ','T');
  };
  function resultCard(result, title, option) {
    const card = element('article', ''); card.className = 'surface cost-card';
    card.append(element('span', result.legs.length > 1 ? 'ONE BUS CHANGE' : 'DIRECT · NO BUS CHANGE'), element('h2', title));
    const total = element('strong', money(result.total)); total.className = 'cost-total'; card.append(total);
    card.append(element('p', result.passengers + ' adult' + (result.passengers === 1 ? '' : 's') + ' · ' + (result.returnTrip ? 'outward + return estimate' : 'one way')));
    result.legs.forEach((leg, i) => {
      const row = element('div', ''); row.className = 'cost-leg';
      row.append(element('strong', 'Bus ' + (i + 1) + (leg.route ? ' · ' + leg.route : '')));
      if (leg.from && leg.to) row.append(element('p', leg.from + ' to ' + leg.to));
      row.append(element('p', leg.km.toFixed(2) + ' km · ' + (leg.type === 'ac' ? 'AC' : 'Non-AC') + ' · ' + money(leg.fare) + ' per adult'));
      card.append(row);
      if (i < result.legs.length - 1) card.append(element('p', 'Change buses at ' + (leg.to || 'your connecting stop') + '. Buy a new ticket for the next bus.'));
    });
    card.append(element('p', 'Per adult, one way: ' + result.legs.map(l => money(l.fare)).join(' + ') + ' = ' + money(result.perPerson)));
    if (result.passengers > 1 || result.returnTrip) card.append(element('p', money(result.perPerson) + ' × ' + result.passengers + ' adult' + (result.passengers > 1 ? 's' : '') + (result.returnTrip ? ' × 2 directions' : '') + ' = ' + money(result.total)));
    if (option) {
      card.append(element('p', 'Approx. ' + Math.round(option.total_min) + ' minutes, including ' + Math.ceil(option.walk_min || 0) + ' minutes walking. Walking has no bus fare.'));
      card.append(element('p', 'Bus distances are estimated from the route map.'));
    }
    return card;
  }
  $('cost-form').onsubmit = async event => {
    event.preventDefault(); clearResults(); const version = revision;
    const passengers = Number($('cost-passengers').value), returning = $('cost-trip').value === 'return';
    try {
      if (mode === 'distance') {
        const legs = Array.from({length:Number($('cost-leg-count').value)}, (_, i) => ({km:Number($('cost-km-' + (i+1)).value),type:$('cost-type-' + (i+1)).value}));
        $('cost-results').append(resultCard(TripCost.total(legs,passengers,returning),'Your trip estimate'));
        $('cost-status').textContent = 'Calculated using the distances you entered.';
        $('cost-results').scrollIntoView({block:'start'}); return;
      }
      const from = stopChoices.get($('cost-from').value), to = stopChoices.get($('cost-to').value);
      if (!from || !to) throw Error('Choose both stops from the search suggestions.');
      if (from.stop_id === to.stop_id) throw Error('Choose a different destination.');
      searchController = new AbortController();
      $('cost-submit').disabled = true; $('cost-submit').textContent = 'Finding costs…';
      $('cost-status').textContent = 'Checking scheduled routes. This can take a moment.';
      const params = {from:from.stop_lat+','+from.stop_lon,to:to.stop_lat+','+to.stop_lon,depart:$('cost-depart').value,mode:'fastest',max_options:10,max_walk_m:$('journey-walk').value};
      const query = async maxTransfers => {
        const response = await fetch('/journeys?' + new URLSearchParams({...params,max_transfers:maxTransfers}),{signal:searchController.signal});
        const data = await response.json();
        if (!response.ok) throw Error(typeof data.detail === 'string' ? data.detail : 'Route search is unavailable. Try Enter distance.');
        return data;
      };
      // Keep direct candidates even when connecting journeys fill the fastest-results list.
      const batches = await Promise.all($('cost-connections').value === '0' ? [query('0')] : [query('0'),query('1')]);
      if (version !== revision) return;
      const seen = new Set();
      const data = {synthetic:batches.some(batch=>batch.synthetic),options:batches.flatMap(batch=>batch.options || []).filter(option=>{
        const key = JSON.stringify((option.legs?.length ? option.legs : [option]).map(leg=>[leg.route_id,leg.direction,leg.board,leg.alight,leg.trip_id]));
        if (seen.has(key)) return false; seen.add(key); return true;
      })};
      const found = []; let unavailable = 0;
      for (const option of data.options || []) {
        try {found.push({option,cost:TripCost.journey(option,$('cost-type').value,passengers,returning)});} catch {unavailable++;}
      }
      for (const connecting of [false,true]) {
        const group = found.filter(item => (item.cost.legs.length > 1) === connecting).sort((a,b)=>a.cost.total-b.cost.total);
        $('cost-results').append(element('h2',connecting?'With one bus change':'Direct buses'));
        if (!group.length) $('cost-results').append(element('p',connecting && $('cost-connections').value==='0'?'Not included in this search.':'No priced options found in this search.'));
        group.forEach((item,i) => $('cost-results').append(resultCard(item.cost,(i===0?'Lowest estimate found · ':'') + item.cost.legs.map(l=>l.route).join(' + '),item.option)));
      }
      $('cost-status').textContent = (data.synthetic ? 'Demo data. ' : '') + (found.length ? 'Estimates for the scheduled options found, sorted by cost within each group. This is a limited search; other routes may exist.' : 'No priced route found at this time. Try another departure time or Enter distance.') + (unavailable ? ' Some options had no usable route distance.' : '');
      $('cost-results').scrollIntoView({block:'start'});
    } catch (error) {
      if (version === revision && error.name !== 'AbortError') $('cost-status').textContent = error.message;
    } finally {
      if (version === revision) { $('cost-submit').disabled = false; $('cost-submit').textContent = 'Calculate cost'; }
    }
  };

  // Put everyday profile settings ahead of optional account registration.
  const profile = $('profile-screen');
  const settings = element('form',''); settings.id = 'rider-settings'; settings.className = 'surface';
  settings.innerHTML = `<h2>Make it yours</h2><p>No sign-in needed. These settings stay on this device.</p>
    <label for="local-rider-name">Your name</label><input id="local-rider-name" autocomplete="name" maxlength="40" placeholder="What should we call you?">
    <label for="profile-home">Home stop</label><input id="profile-home" maxlength="100" placeholder="e.g. Kashmere Gate">
    <label for="profile-work">Work or college stop</label><input id="profile-work" maxlength="100" placeholder="e.g. AIIMS">
    <label for="profile-priority">Preferred journey</label><select id="profile-priority"><option value="fastest">Fastest journey</option><option value="comfortable">Less crowded journey</option></select>
    <label for="profile-walk">Walk to each stop</label><select id="profile-walk"><option value="200">Up to 200 m</option><option value="400">Up to 400 m</option><option value="800">Up to 800 m</option></select>
    <label class="setting-check"><input type="checkbox" id="profile-large-text">Larger text</label>
    <label class="setting-check"><input type="checkbox" id="profile-reduce-motion">Reduce animations</label>
    <button type="submit" class="primary">Save preferences</button><p id="local-profile-status" role="status"></p>`;
  $('auth-entry').before(settings);
  const shortcuts = element('div',''); shortcuts.className = 'surface profile-shortcuts';
  shortcuts.innerHTML = `<h2>Your travel tools</h2><button type="button" id="profile-saved" class="settings-row"><span><strong>Saved stops & recent searches</strong><small>Keep your regular stops close</small></span></button><button type="button" id="profile-cost" class="settings-row"><span><strong>Trip cost calculator</strong><small>Direct journeys and bus changes</small></span></button><button type="button" id="profile-use-home" class="text-button">Plan a trip home</button><button type="button" id="profile-use-work" class="text-button">Plan a trip to work or college</button><button type="button" id="profile-clear-history" class="text-button">Clear recent searches</button><p id="profile-tools-status" role="status"></p>`;
  settings.after(shortcuts);
  $('profile-saved').onclick = () => showScreen('saved'); $('profile-cost').onclick = () => showScreen('fare');
  const savedBack = element('button','Back to Profile'); savedBack.type='button';savedBack.className='text-button';savedBack.onclick=()=>showScreen('profile');$('saved-screen').prepend(savedBack);
  let prefs = readSaved('transit.riderSettings',{});
  if (!prefs || typeof prefs !== 'object' || Array.isArray(prefs)) prefs = {};
  $('local-rider-name').value = readSaved('transit.name','');
  for (const key of ['home','work']) $('profile-'+key).value = typeof prefs[key] === 'string' ? prefs[key] : '';
  $('profile-priority').value = ['fastest','comfortable'].includes(prefs.priority) ? prefs.priority : 'fastest';
  $('profile-walk').value = ['200','400','800'].includes(prefs.walk) ? prefs.walk : '800';
  $('profile-large-text').checked = prefs.largeText === true; $('profile-reduce-motion').checked = prefs.reduceMotion === true;
  function applyPreferences() {
    appShell.classList.toggle('large-text',$('profile-large-text').checked);
    appShell.classList.toggle('reduce-motion',$('profile-reduce-motion').checked);
    $('journey-priority').value = $('profile-priority').value; $('journey-walk').value = $('profile-walk').value;
  }
  applyPreferences();
  settings.onsubmit = event => {
    event.preventDefault();
    const name = $('local-rider-name').value.trim();
    const next = {home:$('profile-home').value.trim(),work:$('profile-work').value.trim(),priority:$('profile-priority').value,walk:$('profile-walk').value,largeText:$('profile-large-text').checked,reduceMotion:$('profile-reduce-motion').checked};
    const nameSaved = saveLocal('transit.name',name), settingsSaved = saveLocal('transit.riderSettings',next);
    prefs = next; applyPreferences(); renderAccount();
    $('local-profile-status').textContent = nameSaved && settingsSaved ? 'Preferences saved on this device.' : 'Applied for now. Browser storage is unavailable; some settings may not persist.';
  };
  for (const key of ['home','work']) $('profile-use-'+key).onclick = () => {
    if (!prefs[key]) { $('profile-tools-status').textContent = 'Add and save your '+key+' stop above first.'; return; }
    showScreen('plan'); $('destination-search').value = prefs[key]; $('destination-search').dispatchEvent(new Event('input',{bubbles:true}));
    $('destination-search').focus();
  };
  $('profile-clear-history').onclick = () => { $('clear-recents').click(); renderSaved(); $('profile-tools-status').textContent = recent.length ? 'Browser storage is unavailable. Recent searches could not be cleared.' : 'Recent searches cleared.'; };
  // Keep the first screen focused on the two stops and one main action.
  const busSearch = $('bus-search-card'); const busDetails = element('details',''); busDetails.className='bus-search-disclosure';
  busDetails.append(element('summary','Track a bus by route number')); busSearch.before(busDetails);busDetails.append(busSearch);
  const shortcutsBox = $('user-routes-box'); if (shortcutsBox) { const detail=element('details','');detail.className='regular-routes-disclosure';detail.append(element('summary','Your regular routes'));shortcutsBox.before(detail);detail.append(shortcutsBox); }
  const costShortcut = element('button','Just checking the price? Calculate trip cost');costShortcut.type='button';costShortcut.className='text-button planner-cost-shortcut';costShortcut.onclick=()=>showScreen('fare');$('find-bus-btn').after(costShortcut);
  // Copy uses familiar words; keep API/provider details inside journey options.
  document.querySelector('#screen-intro p').textContent = 'Choose where you start and where you want to go.';
  const advanced = document.querySelector('.planner-advanced');
  if (advanced) advanced.addEventListener('toggle',()=>{ if(advanced.open) $('journey-priority').focus(); });
})();
