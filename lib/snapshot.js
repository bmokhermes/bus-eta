/* One cached JSON-snapshot loader, replacing the copy-pasted
   loadX/loadFood/loadParks/loadFuel/loadSched/loadPlaces pattern in app.js
   (each spelled: if cache return; if (!pending) pending = fetch...catch
   fallback). Concurrent calls share one request; failures cache the
   fallback so a flaky network doesn't refetch on every render. */
(function (root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  else root.Snapshot = api;
})(typeof self !== 'undefined' ? self : this, function () {
  'use strict';

  function createLoader(opts) {
    const o = opts || {};
    const doFetch = o.fetchFn || ((u) => fetch(u));
    let cache = null, pending = null;
    async function load() {
      if (cache) return cache;
      if (!pending) {
        pending = (async () => {
          try {
            const r = await doFetch(o.url);
            if (!r || !r.ok) throw new Error('snapshot ' + o.url + ' ' + (r && r.status));
            const raw = await r.json();
            cache = o.parse ? o.parse(raw) : raw;
          } catch {
            cache = o.fallback ? o.fallback() : [];
          }
          return cache;
        })();
      }
      return pending;
    }
    load.reset = () => { cache = null; pending = null; };
    return load;
  }

  return { createLoader };
});
