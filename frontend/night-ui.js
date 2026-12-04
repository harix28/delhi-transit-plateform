/* Compact app shell. Existing transit controls retain their handlers. */
(() => {
  const topbar = element('div', ''); topbar.className = 'brandbar';
  const wordmark = element('div', ''); wordmark.className = 'brandbar-wordmark';
  wordmark.innerHTML = icon('bus'); wordmark.append(element('span', 'Delhi Transit'));
  const profileButton = element('button', ''); profileButton.type = 'button';
  profileButton.setAttribute('aria-label', 'Open profile'); profileButton.innerHTML = icon('profile');
  profileButton.onclick = () => showScreen('profile'); topbar.append(wordmark, profileButton);
  document.querySelector('.workspace').before(topbar);
  function compactHeading() {
    const intro = $('screen-intro'); if (!intro) return;
    const title = intro.querySelector('h1'), subtitle = intro.querySelector('p');
    if (title) title.textContent = appShell.dataset.screen === 'nearby' ? 'Nearby stops' : 'Where are you going?';
    if (subtitle) subtitle.textContent = appShell.dataset.screen === 'nearby' ? 'Find a stop and check its next buses.' : 'Choose your stops. We’ll find your bus.';
  }
  window.decorateNightScreens = compactHeading; compactHeading();
  const subtitles = {fare:'Check the fare before you travel.',saved:'Your regular stops, ready when you are.',help:'A quick guide to travelling with the app.'};
  for (const name of ['fare','profile','saved','help']) {
    const panel = $(name+'-screen'), title = panel?.querySelector(':scope > h1');
    if (!title) continue;
    const heading = element('div',''); heading.className = 'page-heading';
    const subtitle = title.nextElementSibling?.matches('.screen-subtitle') ? title.nextElementSibling : null;
    title.before(heading); heading.append(title);
    if (subtitle) {subtitle.textContent = subtitles[name] || subtitle.textContent; heading.append(subtitle);}
  }
  const fields = element('div',''); fields.className = 'route-fields';
  $('pickup-field-wrap').before(fields);
  for (const selector of ['#pickup-field-wrap','.route-connector-row','#dest-field-wrap']) {
    const field = document.querySelector(selector); if (field) fields.append(field);
  }
  const regularRoutes = document.querySelector('.regular-routes-disclosure');
  const busSearch = document.querySelector('.bus-search-disclosure');
  if (busSearch) $('journey-planner-card').after(busSearch);
  if (regularRoutes && busSearch) busSearch.after(regularRoutes);
  const costShortcut = document.querySelector('.planner-cost-shortcut');
  if (costShortcut) costShortcut.textContent = 'Check trip cost';
  const quick = element('div',''); quick.className = 'quick-places';
  const quickStatus = element('p',''); quickStatus.className = 'quick-places-status'; quickStatus.setAttribute('role','status');
  for (const [key,label] of [['home','Home'],['work','Work / college']]) {
    const button = element('button',''); button.type='button';button.innerHTML=icon(key==='home'?'home':'saved');button.append(element('span',label));
    button.onclick = () => {
      const saved = readSaved('transit.riderSettings',{});
      if (!saved || typeof saved[key] !== 'string' || !saved[key].trim()) {
        quickStatus.textContent = 'Add your '+key+' stop in Profile to use this shortcut.'; return;
      }
      $('destination-search').value=saved[key];$('destination-search').dispatchEvent(new Event('input',{bubbles:true}));$('destination-search').focus();
    };
    quick.append(button);
  }
  $('journey-planner-card').before(quick,quickStatus);
  function groupFields(ids, title, host, className) {
    const detail = element('details',''); detail.className=className;
    detail.append(element('summary',title));
    for (const id of ids) {
      const input = $(id); if (!input) continue;
      const label = document.querySelector('label[for="'+id+'"]');
      if (label) detail.append(label); detail.append(input);
    }
    host.append(detail); return detail;
  }
  const routeOptions = groupFields(['cost-connections','cost-depart','cost-type'],'Route & departure options',$('cost-route-fields'),'cost-route-options');
  const fareHint = $('cost-route-fields').querySelector('.field-hint');if(fareHint)routeOptions.append(fareHint);
  const extraOptions = element('details','');extraOptions.className='cost-extra-options';extraOptions.append(element('summary','Passengers & return trip'));
  const passengerFields=document.querySelector('.cost-two-columns'); passengerFields.before(extraOptions);extraOptions.append(passengerFields);
  const auth = $('auth-entry'), authDetail=element('details','');authDetail.className='profile-group';authDetail.append(element('summary','Sign in to your account'));auth.before(authDetail);authDetail.append(auth);
  new MutationObserver(()=>{authDetail.hidden=auth.hidden;}).observe(auth,{attributes:true,attributeFilter:['hidden']});
  const profileSettings=$('rider-settings'), settingsDetail=element('details','');settingsDetail.className='profile-group';settingsDetail.append(element('summary','Travel & display preferences'));profileSettings.before(settingsDetail);settingsDetail.append(profileSettings);
  const mapPreferences=$('profile-preferences').closest('.surface');
  if(mapPreferences)settingsDetail.append(mapPreferences);
  const tools=document.querySelector('.profile-shortcuts');if(tools)settingsDetail.before(tools);
  const mapBar=document.querySelector('.full-map-controls-bar');
  if(mapBar){const title=element('h1','Live buses');title.className='map-page-heading';mapBar.prepend(title);const hint=element('p','Tap a bus for its route and stops.');hint.className='map-page-hint';mapBar.append(hint);}
})();
