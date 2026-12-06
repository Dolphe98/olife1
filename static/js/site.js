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
  // Same pace as the old CSS marquee (full loop ~32s). Cards drift right → left.
  var LOOP_MS = 32000;
  var DRAG_CLICK_PX = 6;
  var reduced = window.matchMedia("(prefers-reduced-motion: reduce)");

  function loopWidth(el) {
    var track = el.querySelector(".fragment-track, .article-track");
    if (!track) return 0;
    return track.scrollWidth / 2;
  }

  function wrapScroll(el) {
    var half = loopWidth(el);
    if (half <= 0) return;
    while (el.scrollLeft >= half) el.scrollLeft -= half;
    while (el.scrollLeft < 0) el.scrollLeft += half;
  }

  function initMarquee(el) {
    var holding = false;
    var dragging = false;
    var moved = false;
    var ignoreScroll = 0;
    var pointerId = null;
    var startX = 0;
    var startScroll = 0;
    var last = performance.now();

    function markProgrammatic() {
      // scroll events can fire after scrollLeft changes; ignore those so motion
      // is not treated as a user pause.
      ignoreScroll = performance.now() + 50;
    }

    function onWheel(event) {
      var delta = Math.abs(event.deltaX) > Math.abs(event.deltaY)
        ? event.deltaX
        : event.deltaY;
      if (!delta) return;
      event.preventDefault();
      markProgrammatic();
      el.scrollLeft += delta;
      wrapScroll(el);
      // Motion keeps going — wheel only nudges position.
    }

    function onPointerDown(event) {
      holding = true;
      last = performance.now();

      if (event.pointerType !== "mouse") {
        // Phone: native swipe scrolls; hold pauses auto only while finger is down.
        return;
      }
      if (event.button !== 0) return;

      dragging = true;
      moved = false;
      pointerId = event.pointerId;
      startX = event.clientX;
      startScroll = el.scrollLeft;
      el.classList.add("is-dragging");
      try {
        el.setPointerCapture(pointerId);
      } catch (err) { /* ignore */ }
    }

    function onPointerMove(event) {
      if (!dragging || event.pointerId !== pointerId) return;
      var dx = event.clientX - startX;
      if (Math.abs(dx) > DRAG_CLICK_PX) moved = true;
      markProgrammatic();
      el.scrollLeft = startScroll - dx;
      wrapScroll(el);
    }

    function onPointerUp(event) {
      if (event.pointerType === "mouse" && event.pointerId !== pointerId) return;
      holding = false;
      dragging = false;
      pointerId = null;
      el.classList.remove("is-dragging");
      try {
        if (event.pointerId != null) el.releasePointerCapture(event.pointerId);
      } catch (err) { /* ignore */ }
      last = performance.now();
      // Motion resumes immediately — scroll + motion both stay available.
    }

    function onClickCapture(event) {
      if (!moved) return;
      event.preventDefault();
      event.stopPropagation();
      moved = false;
    }

    function onScroll() {
      if (performance.now() < ignoreScroll) return;
      wrapScroll(el);
      // Do not pause here. Async scroll events from auto-motion used to kill motion.
    }

    el.addEventListener("wheel", onWheel, { passive: false });
    el.addEventListener("pointerdown", onPointerDown);
    el.addEventListener("pointermove", onPointerMove);
    el.addEventListener("pointerup", onPointerUp);
    el.addEventListener("pointercancel", onPointerUp);
    el.addEventListener("click", onClickCapture, true);
    el.addEventListener("scroll", onScroll, { passive: true });

    function tick(now) {
      var half = loopWidth(el);
      // Continuous right → left motion unless the user is actively holding/dragging.
      if (half > 0 && !reduced.matches && !holding && !dragging) {
        var dt = Math.min(48, now - last);
        markProgrammatic();
        el.scrollLeft += (half / LOOP_MS) * dt;
        wrapScroll(el);
      }
      last = now;
      window.requestAnimationFrame(tick);
    }

    window.requestAnimationFrame(tick);
  }

  document.querySelectorAll("[data-marquee]").forEach(initMarquee);
})();
