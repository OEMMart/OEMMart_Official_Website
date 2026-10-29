// Reuse the existing website's Apollo integration on the production domain only.
(function () {
  'use strict';
  if (!['oemmart.com', 'www.oemmart.com'].includes(window.location.hostname)) return;
  var tracker = document.createElement('script');
  tracker.src = 'https://assets.apollo.io/micro/website-tracker/tracker.iife.js';
  tracker.async = true;
  tracker.onload = function () {
    if (window.trackingFunctions && window.trackingFunctions.onLoad) {
      window.trackingFunctions.onLoad({ appId: '682f281424e6360015a48cfa' });
    }
  };
  document.head.appendChild(tracker);
})();
