(function () {
  var toggle = document.getElementById("menu-toggle");
  var menu = document.getElementById("mobile-menu");
  var iconOpen = document.getElementById("icon-open");
  var iconClose = document.getElementById("icon-close");
  if (toggle && menu) {
    toggle.addEventListener("click", function () {
      var open = menu.classList.toggle("open");
      toggle.setAttribute("aria-expanded", open ? "true" : "false");
      toggle.setAttribute("aria-label", open ? "Close Menu" : "Open Menu");
      if (iconOpen) iconOpen.hidden = open;
      if (iconClose) iconClose.hidden = !open;
    });

    menu.querySelectorAll("a").forEach(function (link) {
      link.addEventListener("click", function () {
        menu.classList.remove("open");
        toggle.setAttribute("aria-expanded", "false");
        toggle.setAttribute("aria-label", "Open Menu");
        if (iconOpen) iconOpen.hidden = false;
        if (iconClose) iconClose.hidden = true;
      });
    });
  }
})();

(function () {
  var LOOP_MS = 32000;
  var DRAG_CLICK_PX = 6;
  var WHEEL_RESUME_MS = 90;
  var reduced = window.matchMedia("(prefers-reduced-motion: reduce)");

  function trackOf(el) {
    return el.querySelector(".fragment-track, .article-track");
  }

  function animOf(track) {
    if (!track || typeof track.getAnimations !== "function") return null;
    var list = track.getAnimations();
    return list.length ? list[0] : null;
  }

  function loopWidth(track) {
    return track ? track.scrollWidth / 2 : 0;
  }

  function scrub(track, dxPx) {
    var anim = animOf(track);
    var half = loopWidth(track);
    if (!anim || half <= 0) return;
    var duration = LOOP_MS;
    var timing = anim.effect && anim.effect.getTiming ? anim.effect.getTiming() : null;
    if (timing && typeof timing.duration === "number" && timing.duration > 0) {
      duration = timing.duration;
    }
    // Swipe left (dx < 0) advances the right→left drift; swipe right rewinds.
    var next = (anim.currentTime || 0) - (dxPx / half) * duration;
    next = ((next % duration) + duration) % duration;
    anim.currentTime = next;
  }

  function play(track) {
    var anim = animOf(track);
    if (anim && anim.playState !== "running") anim.play();
  }

  function pause(track) {
    var anim = animOf(track);
    if (anim && anim.playState === "running") anim.pause();
  }

  function initMarquee(el) {
    if (reduced.matches) return;
    if (el.getAttribute("data-marquee-bound") === "1") {
      play(trackOf(el));
      return;
    }

    var track = trackOf(el);
    if (!track) return;
    el.setAttribute("data-marquee-bound", "1");

    var pointerId = null;
    var startX = 0;
    var lastX = 0;
    var dragged = false;
    var scrolling = false;
    var wheelTimer = null;

    function startScroll(event) {
      if (pointerId !== null) return;
      if (event.pointerType === "mouse" && event.button !== 0) return;
      // Do not capture yet — capture on plain click breaks desktop <a> navigation.
      pointerId = event.pointerId;
      startX = event.clientX;
      lastX = event.clientX;
      dragged = false;
      scrolling = false;
    }

    function moveScroll(event) {
      if (event.pointerId !== pointerId) return;
      var x = event.clientX;
      if (!scrolling) {
        if (Math.abs(x - startX) <= DRAG_CLICK_PX) return;
        scrolling = true;
        dragged = true;
        pause(track);
        el.classList.add("is-dragging");
        try {
          el.setPointerCapture(pointerId);
        } catch (err) { /* ignore */ }
        lastX = x;
        return;
      }
      var dx = x - lastX;
      lastX = x;
      if (dx) scrub(track, dx);
    }

    function endScroll(event) {
      if (pointerId === null) return;
      if (event && event.pointerId != null && event.pointerId !== pointerId) return;
      var wasScrolling = scrolling;
      var id = pointerId;
      pointerId = null;
      scrolling = false;
      el.classList.remove("is-dragging");
      try {
        el.releasePointerCapture(id);
      } catch (err) { /* ignore */ }
      // User stopped scrolling → infinite motion continues from here.
      if (wasScrolling) play(track);
    }

    function onWheel(event) {
      var delta = Math.abs(event.deltaX) > Math.abs(event.deltaY)
        ? event.deltaX
        : event.deltaY;
      if (!delta) return;
      event.preventDefault();
      pause(track);
      scrub(track, -delta);
      el.classList.add("is-dragging");
      if (wheelTimer) window.clearTimeout(wheelTimer);
      wheelTimer = window.setTimeout(function () {
        el.classList.remove("is-dragging");
        play(track);
      }, WHEEL_RESUME_MS);
    }

    function onClickCapture(event) {
      if (!dragged) return;
      event.preventDefault();
      event.stopPropagation();
      dragged = false;
    }

    el.addEventListener("pointerdown", startScroll);
    el.addEventListener("pointermove", moveScroll);
    el.addEventListener("pointerup", endScroll);
    el.addEventListener("pointercancel", endScroll);
    el.addEventListener("wheel", onWheel, { passive: false });
    el.addEventListener("click", onClickCapture, true);

    // Ensure the infinite loop is running.
    play(track);
  }

  document.querySelectorAll("[data-marquee]").forEach(function (el) {
    if (el.closest("[data-fragments-gallery], [data-blog-gallery]")) return;
    initMarquee(el);
  });

  window.olifeInitMarquees = function (root) {
    var scope = root || document;
    scope.querySelectorAll("[data-marquee]").forEach(initMarquee);
  };
})();

(function () {
  var gallery = document.querySelector("[data-fragments-gallery]");
  if (!gallery) return;

  var dataEl = document.getElementById("fragments-gallery-data");
  if (!dataEl) return;

  var items = [];
  try {
    items = JSON.parse(dataEl.textContent || "[]");
  } catch (err) {
    items = [];
  }
  if (!items.length) return;

  var batch = parseInt(gallery.getAttribute("data-batch-size") || "6", 10) || 6;
  var hasNext = gallery.getAttribute("data-has-next") === "1";
  var nextUrl = gallery.getAttribute("data-next-url") || "";
  var visible = Math.min(batch, items.length);
  var moreBtn = gallery.querySelector("[data-fragments-more]");
  var olderBtn = gallery.querySelector("[data-fragments-older]");
  var endNote = gallery.querySelector("[data-fragments-end]");
  var rows = gallery.querySelector("[data-fragments-rows]");

  function esc(value) {
    return String(value == null ? "" : value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function cardHtml(item, tabIndex) {
    var tab = tabIndex == null ? "" : ' tabindex="' + tabIndex + '"';
    return (
      '<li>' +
        '<a href="' + esc(item.href) + '" class="fragment-card"' + tab + '>' +
          '<img src="' + esc(item.image) + '" alt="' + esc(item.alt) + '">' +
          '<span class="fragment-card-meta">' +
            '<span class="fragment-card-date">' + esc(item.date) + "</span>" +
          "</span>" +
        "</a>" +
      "</li>"
    );
  }

  function fillSet(ul, list, clone) {
    if (!ul) return;
    var html = "";
    for (var i = 0; i < list.length; i++) {
      html += cardHtml(list[i], clone ? -1 : null);
    }
    // Keep the loop wide enough to scroll even with 1–2 items.
    while (list.length && html.split("</li>").length - 1 < 4) {
      for (var j = 0; j < list.length; j++) {
        html += cardHtml(list[j], -1);
        if (html.split("</li>").length - 1 >= 4) break;
      }
    }
    ul.innerHTML = html || "<li class=\"fragments-empty-slot\"></li>";
  }

  function renderRows() {
    var slice = items.slice(0, visible);
    var rowA = [];
    var rowB = [];
    for (var i = 0; i < slice.length; i++) {
      (i % 2 === 0 ? rowA : rowB).push(slice[i]);
    }
    if (!rowB.length && rowA.length > 1) {
      rowB = rowA.splice(Math.ceil(rowA.length / 2));
    }
    if (!rowB.length && rowA.length) {
      rowB = rowA.slice();
    }

    var tracks = rows.querySelectorAll(".fragment-track");
    var packs = [rowA, rowB];
    for (var r = 0; r < tracks.length; r++) {
      var live = tracks[r].querySelector('[data-set="live"]');
      var clone = tracks[r].querySelector('[data-set="clone"]');
      fillSet(live, packs[r] || [], false);
      fillSet(clone, packs[r] || [], true);
    }

    if (typeof window.olifeInitMarquees === "function") {
      window.olifeInitMarquees(rows);
    }
    syncControls();
  }

  function syncControls() {
    var allShown = visible >= items.length;
    if (moreBtn) {
      if (!allShown) {
        moreBtn.hidden = false;
        moreBtn.textContent = "See more";
      } else {
        moreBtn.hidden = true;
      }
    }
    if (olderBtn) {
      olderBtn.hidden = !(allShown && hasNext && nextUrl);
    }
    if (endNote) {
      endNote.hidden = !(allShown && !hasNext);
    }
  }

  if (moreBtn) {
    moreBtn.addEventListener("click", function () {
      visible = Math.min(items.length, visible + batch);
      renderRows();
    });
  }

  renderRows();
})();

(function () {
  var gallery = document.querySelector("[data-blog-gallery]");
  if (!gallery) return;

  var dataEl = document.getElementById("blog-gallery-data");
  if (!dataEl) return;

  var items = [];
  try {
    items = JSON.parse(dataEl.textContent || "[]");
  } catch (err) {
    items = [];
  }
  if (!items.length) return;

  var batch = parseInt(gallery.getAttribute("data-batch-size") || "6", 10) || 6;
  var hasNext = gallery.getAttribute("data-has-next") === "1";
  var nextUrl = gallery.getAttribute("data-next-url") || "";
  var visible = Math.min(batch, items.length);
  var moreBtn = gallery.querySelector("[data-blog-more]");
  var olderBtn = gallery.querySelector("[data-blog-older]");
  var endNote = gallery.querySelector("[data-blog-end]");
  var rows = gallery.querySelector("[data-blog-rows]");

  function esc(value) {
    return String(value == null ? "" : value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function cardHtml(item, tabIndex) {
    var tab = tabIndex == null ? "" : ' tabindex="' + tabIndex + '"';
    return (
      "<li>" +
        '<a href="' + esc(item.href) + '" class="article-card"' + tab + ">" +
          '<div class="article-card-media">' +
            '<img src="' + esc(item.image) + '" alt="' + esc(item.title) + '">' +
          "</div>" +
          "<h3>" + esc(item.title) + "</h3>" +
          '<span class="post-date">' + esc(item.date) + "</span>" +
        "</a>" +
      "</li>"
    );
  }

  function fillSet(ul, list, clone) {
    if (!ul) return;
    var html = "";
    for (var i = 0; i < list.length; i++) {
      html += cardHtml(list[i], clone ? -1 : null);
    }
    while (list.length && html.split("</li>").length - 1 < 4) {
      for (var j = 0; j < list.length; j++) {
        html += cardHtml(list[j], -1);
        if (html.split("</li>").length - 1 >= 4) break;
      }
    }
    ul.innerHTML = html || '<li class="blog-empty-slot"></li>';
  }

  function renderRows() {
    var slice = items.slice(0, visible);
    var rowA = [];
    var rowB = [];
    for (var i = 0; i < slice.length; i++) {
      (i % 2 === 0 ? rowA : rowB).push(slice[i]);
    }
    if (!rowB.length && rowA.length > 1) {
      rowB = rowA.splice(Math.ceil(rowA.length / 2));
    }
    if (!rowB.length && rowA.length) {
      rowB = rowA.slice();
    }

    var tracks = rows.querySelectorAll(".article-track");
    var packs = [rowA, rowB];
    for (var r = 0; r < tracks.length; r++) {
      var live = tracks[r].querySelector('[data-set="live"]');
      var clone = tracks[r].querySelector('[data-set="clone"]');
      fillSet(live, packs[r] || [], false);
      fillSet(clone, packs[r] || [], true);
    }

    if (typeof window.olifeInitMarquees === "function") {
      window.olifeInitMarquees(rows);
    }
    syncControls();
  }

  function syncControls() {
    var allShown = visible >= items.length;
    if (moreBtn) {
      if (!allShown) {
        moreBtn.hidden = false;
        moreBtn.textContent = "See more";
      } else {
        moreBtn.hidden = true;
      }
    }
    if (olderBtn) {
      olderBtn.hidden = !(allShown && hasNext && nextUrl);
    }
    if (endNote) {
      endNote.hidden = !(allShown && !hasNext);
    }
  }

  if (moreBtn) {
    moreBtn.addEventListener("click", function () {
      visible = Math.min(items.length, visible + batch);
      renderRows();
    });
  }

  renderRows();
})();

(function () {
  var COOKIE_NAME = "olife_consent";
  var COOKIE_MAX_AGE = 60 * 60 * 24 * 180; // ~6 months
  var banner = document.getElementById("cookie-banner");

  function readConsent() {
    var parts = ("; " + document.cookie).split("; " + COOKIE_NAME + "=");
    if (parts.length < 2) return "";
    return decodeURIComponent(parts.pop().split(";").shift() || "");
  }

  function writeConsent(value) {
    var secure = location.protocol === "https:" ? "; Secure" : "";
    document.cookie =
      COOKIE_NAME +
      "=" +
      encodeURIComponent(value) +
      "; Path=/; Max-Age=" +
      COOKIE_MAX_AGE +
      "; SameSite=Lax" +
      secure;
  }

  function applyConsent(value) {
    if (value === "analytics" && typeof window.__olifeLoadGa4 === "function") {
      window.__olifeLoadGa4();
    }
  }

  var existing = readConsent();
  if (existing === "analytics" || existing === "essential") {
    applyConsent(existing);
    if (banner) banner.hidden = true;
    return;
  }

  if (banner) {
    banner.hidden = false;
    banner.querySelectorAll("[data-consent]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var choice = btn.getAttribute("data-consent") || "essential";
        writeConsent(choice);
        applyConsent(choice);
        banner.hidden = true;
      });
    });
  }
})();
