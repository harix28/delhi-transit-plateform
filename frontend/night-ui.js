/* Shared visual headers. Existing controls retain their original event handlers. */
(() => {
  function brand() {
    const row = element('div', ''); row.className = 'night-brand';
    row.innerHTML = icon('bus'); row.append(element('span', 'DELHI TRANSIT'), element('small', 'City bus guide'));
    return row;
  }
  function decorateIntro() {
    const intro = $('screen-intro');
    if (!intro || !intro.children.length || intro.querySelector('.night-brand')) return;
    intro.prepend(brand());
  }
  window.decorateNightScreens = decorateIntro;
  decorateIntro();
  for (const name of ['fare','profile','saved','help']) {
    const panel = $(name+'-screen'); if (!panel) continue;
    const title = panel.querySelector(':scope > h1'); if (!title) continue;
    const hero = element('div',''); hero.className = 'night-hero';
    const kicker = panel.querySelector(':scope > .kicker');
    const subtitle = title.nextElementSibling?.matches('.screen-subtitle') ? title.nextElementSibling : null;
    title.before(hero); hero.append(brand());
    if (kicker) hero.append(kicker);
    hero.append(title); if (subtitle) hero.append(subtitle);
  }
  const mapBar = document.querySelector('.full-map-controls-bar');
  if (mapBar) {
    const title = element('h1','City in motion'); title.className='map-page-heading';mapBar.prepend(title);
    const hint = element('p','Tap a bus to track it. Zoom in for route numbers.');hint.className='map-page-hint';mapBar.append(hint);
  }
})();
