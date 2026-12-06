/* Compact app shell. Existing transit controls retain their handlers. */
(() => {
  const marks = {
    coin:'<circle cx="12" cy="12" r="9"/><path d="M8 7h8M8 10h8M10 7c4 0 5 6-1 6l6 5"/>',
    gps:'<circle cx="12" cy="12" r="6"/><circle cx="12" cy="12" r="2"/><path d="M12 2v4m0 12v4M2 12h4m12 0h4"/>',
    swap:'<path d="M8 4v16m-4-4 4 4 4-4M16 20V4m-4 4 4-4 4 4"/>',
    snow:'<path d="M12 2v20M3.3 7l17.4 10M3.3 17 20.7 7M9 4l3 3 3-3M9 20l3-3 3 3"/>',
    stop:'<path d="M6 21h12M12 21V4M6 4h12v9H6zM9 7h6m-6 3h4"/>',
    work:'<rect x="3" y="7" width="18" height="14" rx="2"/><path d="M8 7V3h8v4M3 12h18M10 12v3h4v-3"/>',
    history:'<path d="M4 9a8 8 0 1 1 1 9M4 3v6h6M12 7v6l4 2"/>'
  };
  function uiIcon(name) {return marks[name] ? '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'+marks[name]+'</svg>' : icon(name);}
  const topbar = element('div', ''); topbar.className = 'brandbar';
  const wordmark = element('div', ''); wordmark.className = 'brandbar-wordmark';
  wordmark.innerHTML = icon('bus');
  const brandCopy=element('div','');brandCopy.className='brandbar-copy';brandCopy.append(element('span','Delhi Transit'),element('small','Delhi bus network'));wordmark.append(brandCopy);
  const profileButton = element('button', ''); profileButton.type = 'button';
  profileButton.setAttribute('aria-label', 'Open profile'); profileButton.innerHTML = icon('profile');
  profileButton.onclick = () => showScreen('profile'); topbar.append(wordmark, profileButton);
  document.querySelector('.workspace').before(topbar);
  const screenNames={plan:'Plan a journey',fare:'Trip cost',map:'Live map',nearby:'Nearby stops',profile:'Your profile',saved:'Saved stops',help:'Help & data guide'};
  const appTitle=element('span','');appTitle.className='app-section-title';topbar.prepend(appTitle);
  const railBrand=wordmark.cloneNode(true);railBrand.classList.add('rail-brand');rail.before(railBrand);
  const railFooter=element('div','');railFooter.className='rail-footer';railFooter.innerHTML=uiIcon('stop');railFooter.append(element('span','Delhi city buses'));rail.after(railFooter);
  function compactHeading() {
    const current=appShell.dataset.screen;
    appTitle.textContent=screenNames[current]||'Delhi Transit';
    for(const [key,button] of Object.entries(tabs)){
      const selected=key===current||(key==='profile'&&['saved','help'].includes(current));
      button.classList.toggle('selected',selected);
      if(selected)button.setAttribute('aria-current','page');else button.removeAttribute('aria-current');
    }
    const intro = $('screen-intro'); if (!intro) return;
    const title = intro.querySelector('h1'), subtitle = intro.querySelector('p');
    if (title) {
      title.textContent=current==='nearby'?'Nearby stops':'Where are you going?';
    }
    if (subtitle) subtitle.textContent = current === 'nearby' ? 'Find a stop and check its next departures.' : 'Choose two stops to find your bus.';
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
  const bookingTitle=element('div','');bookingTitle.className='booking-card-title';
  const bookingLabel=element('span','');bookingLabel.innerHTML=icon('bus');bookingLabel.append(element('span','Plan a journey'));bookingTitle.append(bookingLabel,element('small','Delhi city buses'));fields.before(bookingTitle);
  $('fetch-location').innerHTML=uiIcon('gps');$('swap-locations').innerHTML=uiIcon('swap');
  document.querySelector('.dest-icon').innerHTML=icon('nearby');
  for(const [value,label,mark] of [['all','All buses','bus'],['ac','AC','snow'],['non-ac','Non-AC','bus']]) {
    const chip=document.querySelector('input[name="bus-type"][value="'+value+'"] + span');if(chip){chip.innerHTML=uiIcon(mark);chip.append(document.createTextNode(label));}
  }
  $('pickup-search').placeholder='Choose starting stop';$('destination-search').placeholder='Where are you headed?';
  const searchButton=$('find-bus-btn');searchButton.replaceChildren();searchButton.innerHTML=icon('plan');searchButton.append(element('span','Find my bus'));
  const regularRoutes = document.querySelector('.regular-routes-disclosure');
  const busSearch = document.querySelector('.bus-search-disclosure');
  if (busSearch) $('journey-planner-card').after(busSearch);
  if (regularRoutes && busSearch) busSearch.after(regularRoutes);
  const toolHeading=element('div','');toolHeading.className='tools-heading';toolHeading.append(element('h2','Quick actions'));
  const toolGrid=element('div','');toolGrid.className='tool-grid';
  for(const [name,label,copy,mark] of [['track','Track your bus','Find it by route or bus number','bus'],['fare','Know your fare','Direct or connecting journeys','coin']]) {
    const tile=element('button','');tile.type='button';tile.className='tool-tile';tile.innerHTML=uiIcon(mark);const copyBox=element('span','');copyBox.className='tool-copy';copyBox.append(element('strong',label),element('small',copy));tile.append(copyBox);
    tile.onclick=()=>{if(name==='fare')showScreen('fare');else{busSearch.hidden=false;busSearch.open=true;busSearch.scrollIntoView({block:'start'});$('bus-route-search').focus();}};toolGrid.append(tile);
  }
  $('journey-planner-card').after(toolHeading,toolGrid);if(busSearch)busSearch.hidden=true;
  const costShortcut = document.querySelector('.planner-cost-shortcut');
  if (costShortcut) costShortcut.textContent = 'Check trip cost';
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
  for(const [id,mark] of [['profile-saved','saved'],['profile-cost','coin'],['profile-use-home','home'],['profile-use-work','work'],['profile-clear-history','history']]) {
    const button=$(id);if(button)button.insertAdjacentHTML('afterbegin',uiIcon(mark));
  }
  window.TransitUI={busIcon:icon('bus'),stopIcon:uiIcon('stop'),enhanceJourneyCard(card){
    const action=card.querySelector('.btn-open-checkpoint-timeline');if(action){action.replaceChildren();action.innerHTML=icon('plan');action.append(element('span','View route & stops'));}
  }};
  for(const iconBox of document.querySelectorAll('.stop-icon-col'))iconBox.innerHTML=uiIcon('stop');
  const mapBar=document.querySelector('.full-map-controls-bar');
  if(mapBar){const title=element('h1','Live buses');title.className='map-page-heading';mapBar.prepend(title);const hint=element('p','Tap a bus for its route and stops.');hint.className='map-page-hint';mapBar.append(hint);}
  // Keep the desktop context visible while long journey results scroll.
  const sidebar=element('div','');sidebar.className='desktop-journey-hub';
  const contextNodes=[$('screen-intro'),toolHeading,toolGrid,regularRoutes,busSearch,$('recent-destinations-wrapper')].filter(Boolean);
  const originalPositions=contextNodes.map(node=>{const anchor=document.createComment('layout position');node.before(anchor);return {node,anchor};});
  const wideLayout=window.matchMedia('(min-width: 960px)');
  function arrangeContext(){
    if(wideLayout.matches){document.querySelector('.nearby-sheet').prepend(sidebar);for(const {node} of originalPositions)sidebar.append(node);}
    else{for(const {node,anchor} of originalPositions)anchor.after(node);sidebar.remove();}
  }
  wideLayout.addEventListener('change',arrangeContext);arrangeContext();
  // Use one icon family for utility actions in every sheet.
  const utilityIcons={close:'<path d="m6 6 12 12M18 6 6 18"/>',refresh:'<path d="M20 7v5h-5M4 17v-5h5M6 7a7 7 0 0 1 12-2l2 2M4 17l2 2a7 7 0 0 0 12-2"/>',split:'<rect x="3" y="3" width="18" height="18" rx="3"/><path d="M3 12h18"/>'};
  for(const [id,name] of [['close-tracker-btn','close'],['btn-tracker-split-map','split'],['tracker-refresh-btn','refresh']]) {
    const button=$(id);if(button)button.innerHTML='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'+utilityIcons[name]+'</svg>';
  }
  const swap=$('cost-swap');if(swap){swap.innerHTML=uiIcon('swap');swap.append(element('span','Swap stops'));}
  for(const row of document.querySelectorAll('.settings-row')){const arrow=element('span','›');arrow.className='settings-chevron';arrow.setAttribute('aria-hidden','true');row.append(arrow);}
})();
