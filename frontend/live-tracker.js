/* Keep public route codes separate from internal GTFS route IDs. */
(function (root) {
  const normalize = value => String(value ?? '').trim().toUpperCase();
  const baseCode = value => normalize(value).replace(/[_\s-]*(?:UP|DOWN)$/, '');
  function matchesRoute(vehicle, query) {
    const key = normalize(query);
    if (!key) return false;
    if (!key.startsWith('CODE:')) return normalize(vehicle.route_id) === key;
    const code = key.slice(5);
    const route = normalize(vehicle.route_short_name || vehicle.display_route || vehicle.route_id);
    return /(?:UP|DOWN)$/.test(code) ? route === code : baseCode(route) === code;
  }
  function feedMessage(data) {
    if (data.synthetic) return 'Demo buses · not real locations';
    if (!data.available) {
      return ({missing_key: 'Live bus locations are not available yet', unauthorized: 'Live bus locations are not available right now',
        timeout: 'Bus locations are taking longer to load', rate_limited: 'Bus updates are paused. Trying again shortly', invalid_feed: 'Could not load bus locations. Trying again'})[data.reason] || 'Bus locations are unavailable. Please try again shortly';
    }
    const fresh = (data.vehicles || []).filter(v => !v.stale).length;
    if (!fresh) return data.vehicles?.length ? 'Bus locations are too old to show' : 'No bus locations to show right now';
    return `${fresh} ${fresh === 1 ? 'bus' : 'buses'} · on the map`;
  }
  const api = {matchesRoute, feedMessage};
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  root.TransitTracker = api;
})(typeof globalThis !== 'undefined' ? globalThis : this);
