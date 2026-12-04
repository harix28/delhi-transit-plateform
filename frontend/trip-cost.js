/* Adult city-bus estimates. Fare stages and special-service charges can differ. */
(function (root) {
  'use strict';
  function fare(km, type = 'non-ac') {
    if (!Number.isFinite(km) || km <= 0) throw Error('Enter a distance greater than zero for each bus.');
    if (!['ac', 'non-ac'].includes(type)) throw Error('Choose AC or Non-AC.');
    return type === 'ac' ? (km <= 4 ? 10 : km <= 8 ? 15 : km <= 12 ? 20 : 25)
      : (km <= 4 ? 5 : km <= 10 ? 10 : 15);
  }
  function total(legs, passengers = 1, returnTrip = false) {
    if (!Number.isInteger(passengers) || passengers < 1 || passengers > 20) throw Error('Choose between 1 and 20 passengers.');
    if (!Array.isArray(legs) || !legs.length) throw Error('Add a bus leg.');
    const breakdown = legs.map(leg => ({...leg, fare: fare(leg.km, leg.type)}));
    const perPerson = breakdown.reduce((sum, leg) => sum + leg.fare, 0);
    const oneWay = perPerson * passengers;
    return {legs: breakdown, perPerson, oneWay, total: oneWay * (returnTrip ? 2 : 1), passengers, returnTrip};
  }
  function distance(leg) {
    const points = leg.geometry;
    if (!Array.isArray(points) || points.length < 2) return null;
    let km = 0;
    for (let i = 1; i < points.length; i++) {
      const a = points[i - 1], b = points[i];
      if (![a?.[0], a?.[1], b?.[0], b?.[1]].every(Number.isFinite)) return null;
      const rad = Math.PI / 180;
      const h = Math.sin((b[0] - a[0]) * rad / 2) ** 2 + Math.cos(a[0] * rad) * Math.cos(b[0] * rad) * Math.sin((b[1] - a[1]) * rad / 2) ** 2;
      km += 12742 * Math.asin(Math.sqrt(Math.min(1, h)));
    }
    return km > 0 ? km : null;
  }
  function journey(option, type, passengers = 1, returnTrip = false) {
    const legs = option.legs?.length ? option.legs : [option];
    return total(legs.map(leg => {
      const km = distance(leg);
      if (km === null) throw Error('Route distance is unavailable. Use the distance calculator instead.');
      return {km, type, route: leg.route, from: leg.board?.name, to: leg.alight?.name};
    }), passengers, returnTrip);
  }
  const api = {fare, total, distance, journey};
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.TripCost = api;
})(typeof globalThis !== 'undefined' ? globalThis : this);
