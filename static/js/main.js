/**
 * The Hangover - Main JavaScript
 * Handles quantity validation, form enhancements, and cart UX.
 */

(function () {
  'use strict';

  // Age gate: visitors must meet the site's minimum age (wine).
  // The threshold comes from the server (data-min-age on the modal),
  // so changing MINIMUM_AGE in settings changes this check too.
  var AGE_GATE_KEY = 'hangover_age_verified';
  var ageGateModal = document.getElementById('age-gate-modal');
  var MIN_AGE = ageGateModal && ageGateModal.getAttribute('data-min-age')
    ? parseInt(ageGateModal.getAttribute('data-min-age'), 10) || 20
    : 20;
  if (ageGateModal) {
    var ageFormView = document.getElementById('age-gate-form-view');
    var ageDeniedView = document.getElementById('age-gate-denied-view');
    var ageForm = document.getElementById('age-gate-form');
    var dobInput = document.getElementById('age-gate-dob');
    var ageError = document.getElementById('age-gate-error');
    var ageRetryBtn = document.getElementById('age-gate-retry');

    function showAgeGate() {
      ageGateModal.hidden = false;
      document.body.classList.add('age-gate-open');
      // Move keyboard focus into the dialog: a keyboard user must
      // not have to tab through the page behind the modal to reach it.
      dobInput.focus();
    }

    function hideAgeGate() {
      ageGateModal.hidden = true;
      document.body.classList.remove('age-gate-open');
    }

    // Keep Tab inside the dialog while it is open (WCAG 2.2, 2.4.3):
    // the gate has no close button, so focus must cycle between the
    // date field and the submit button (or the retry button).
    ageGateModal.addEventListener('keydown', function (e) {
      if (e.key !== 'Tab' || ageGateModal.hidden) { return; }
      var focusable = ageGateModal.querySelectorAll(
        'input, button, [href], [tabindex]:not([tabindex="-1"])'
      );
      var visible = [];
      for (var i = 0; i < focusable.length; i++) {
        var el = focusable[i];
        if (!el.hidden && el.offsetParent !== null) { visible.push(el); }
      }
      if (visible.length === 0) { return; }
      var first = visible[0];
      var last = visible[visible.length - 1];
      if (e.shiftKey && document.activeElement === first) {
        e.preventDefault();
        last.focus();
      } else if (!e.shiftKey && document.activeElement === last) {
        e.preventDefault();
        first.focus();
      }
    });

    function ageFromDob(dob) {
      var today = new Date();
      var age = today.getFullYear() - dob.getFullYear();
      var monthDiff = today.getMonth() - dob.getMonth();
      if (monthDiff < 0 || (monthDiff === 0 && today.getDate() < dob.getDate())) {
        age--;
      }
      return age;
    }

    // Tell the server too, so wine pages are enforced server-side as
    // well as by this modal. Best-effort: if the request fails, the
    // browser gate still applies and wine pages re-open the modal.
    function postAgeVerification(dobValue) {
      var tokenMatch = document.cookie.match(/(?:^|;)\s*csrftoken=([^;]+)/);
      if (!tokenMatch) { return; }
      var body = new URLSearchParams();
      body.append('date_of_birth', dobValue);
      fetch('/age-verify/', {
        method: 'POST',
        headers: {
          'X-CSRFToken': decodeURIComponent(tokenMatch[1]),
          'Content-Type': 'application/x-www-form-urlencoded'
        },
        body: body.toString(),
        credentials: 'same-origin'
      }).catch(function () {});
    }

    try {
      // A wine page bounced an unverified visitor back here (?verify=1):
      // forget the browser flag so the gate opens again.
      var params = new URLSearchParams(window.location.search);
      if (params.get('verify') === '1') {
        window.localStorage.removeItem(AGE_GATE_KEY);
      }
      if (window.localStorage.getItem(AGE_GATE_KEY) !== '1') {
        showAgeGate();
      }
    } catch (e) {
      showAgeGate();
    }

    if (ageForm) {
      ageForm.addEventListener('submit', function (e) {
        e.preventDefault();
        var dob = dobInput.value ? new Date(dobInput.value + 'T00:00:00') : null;
        if (!dob || isNaN(dob.getTime()) || dob > new Date()) {
          ageError.hidden = false;
          return;
        }
        ageError.hidden = true;
        if (ageFromDob(dob) >= MIN_AGE) {
          try { window.localStorage.setItem(AGE_GATE_KEY, '1'); } catch (err) {}
          postAgeVerification(dobInput.value);
          hideAgeGate();
        } else {
          ageFormView.hidden = true;
          ageDeniedView.hidden = false;
          ageRetryBtn.focus();
        }
      });
    }

    if (ageRetryBtn) {
      ageRetryBtn.addEventListener('click', function () {
        ageDeniedView.hidden = true;
        ageFormView.hidden = false;
        dobInput.value = '';
        dobInput.focus();
      });
    }
  }

  // Mobile menu toggle
  var navToggle = document.querySelector('.nav-toggle');
  var siteHeader = document.querySelector('.site-header');
  if (navToggle && siteHeader) {
    navToggle.addEventListener('click', function () {
      var open = siteHeader.classList.toggle('nav-open');
      navToggle.setAttribute('aria-expanded', open ? 'true' : 'false');
    });
  }

  // Account dropdown menu
  var accountMenu = document.querySelector('.account-menu');
  var accountToggle = document.querySelector('.account-toggle');
  if (accountMenu && accountToggle) {
    accountToggle.addEventListener('click', function (e) {
      e.stopPropagation();
      var open = accountMenu.classList.toggle('open');
      accountToggle.setAttribute('aria-expanded', open ? 'true' : 'false');
    });
    document.addEventListener('click', function (e) {
      if (!accountMenu.contains(e.target)) {
        accountMenu.classList.remove('open');
        accountToggle.setAttribute('aria-expanded', 'false');
      }
    });
  }

  // Ensure quantity inputs are positive integers
  document.querySelectorAll('.quantity-input').forEach(function (input) {
    input.addEventListener('change', function () {
      var val = parseInt(this.value, 10);
      if (isNaN(val) || val < 1) {
        this.value = 1;
      } else {
        this.value = val;
      }
    });
  });

  // Optional: confirm before removing from cart
  document.querySelectorAll('form[action*="/cart/remove/"]').forEach(function (form) {
    form.addEventListener('submit', function (e) {
      if (!confirm('Remove this item from your cart?')) {
        e.preventDefault();
      }
    });
  });

  var postalInput = document.getElementById('postal_code');
  var cityInput = document.getElementById('city');
  var stateInput = document.getElementById('state');
  var countryInput = document.getElementById('country');

  if (postalInput && cityInput && stateInput) {
    postalInput.addEventListener('blur', function () {
      var pincode = this.value.trim();
      if (!pincode || countryInput.value.toLowerCase() !== 'india') {
        return;
      }
      if (!/^[0-9]{6}$/.test(pincode)) {
        return;
      }
      fetch('https://api.postalpincode.in/pincode/' + pincode)
        .then(function (response) { return response.json(); })
        .then(function (data) {
          if (!Array.isArray(data) || data.length === 0) {
            return;
          }
          var result = data[0];
          if (result.Status !== 'Success' || !Array.isArray(result.PostOffice) || result.PostOffice.length === 0) {
            return;
          }
          var office = result.PostOffice[0];
          if (office.District) {
            cityInput.value = office.District;
          }
          if (office.State) {
            stateInput.value = office.State;
          }
        })
        .catch(function () {
          // ignore lookup failure
        });
    });
  }

  // Receipt print button (no inline onclick, so the Content Security
  // Policy can forbid inline event handlers).
  var printButton = document.getElementById('print-receipt');
  if (printButton) {
    printButton.addEventListener('click', function (event) {
      event.preventDefault();
      window.print();
    });
  }
})();

  // Search autocomplete (Phase 5): suggestions from the shop's own
  // catalogue, shown in the search input's datalist. Fires after a
  // short pause so typing does not hammer the server.
  var searchInput = document.getElementById('q');
  if (searchInput && searchInput.dataset.autocompleteUrl) {
    var datalist = document.getElementById('search-suggestions');
    var suggestTimer = null;
    searchInput.addEventListener('input', function () {
      var q = searchInput.value.trim();
      if (suggestTimer) {
        clearTimeout(suggestTimer);
      }
      if (q.length < 2 || !datalist) {
        if (datalist) {
          datalist.innerHTML = '';
        }
        return;
      }
      suggestTimer = setTimeout(function () {
        fetch(searchInput.dataset.autocompleteUrl + '?q=' + encodeURIComponent(q))
          .then(function (response) { return response.json(); })
          .then(function (data) {
            datalist.innerHTML = '';
            (data.suggestions || []).forEach(function (s) {
              var option = document.createElement('option');
              option.value = s.name;
              // Phase 1: a demo-only (restricted) suggestion is
              // labelled in the dropdown, so a wine never looks
              // buyable. The value stays the plain name, so picking
              // it still searches normally.
              option.label = s.is_restricted
                ? s.brand + ' — Demo Only'
                : s.brand;
              datalist.appendChild(option);
            });
          })
          .catch(function () {
            // Suggestions are a convenience; a failed lookup must
            // never break the search box itself.
          });
      }, 250);
    });
  }
