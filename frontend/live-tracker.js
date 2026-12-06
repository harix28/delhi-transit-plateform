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
    if (data.synthetic) return 'Demo fleet · simulated';
    if (!data.available) {
      return ({missing_key: 'Live GPS is not configured', unauthorized: 'GPS provider access denied',
        timeout: 'GPS provider timed out', rate_limited: 'GPS provider rate limit · waiting to retry', invalid_feed: 'GPS feed could not be read'})[data.reason] || 'Live GPS temporarily unavailable';
    }
    const fresh = (data.vehicles || []).filter(v => !v.stale).length;
    if (!fresh) return data.vehicles?.length ? 'No fresh GPS positions · last reports are outdated' : 'GPS connected · no buses reported';
    return `${fresh} ${fresh === 1 ? 'bus' : 'buses'} · live GPS`;
  }
  const api = {matchesRoute, feedMessage};
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  root.TransitTracker = api;
})(typeof globalThis !== 'undefined' ? globalThis : this);
