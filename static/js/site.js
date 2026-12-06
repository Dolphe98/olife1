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
  var RESUME_MS = 1800;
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
    if (el.scrollLeft >= half) {
      el.scrollLeft -= half;
    } else if (el.scrollLeft < 0) {
      el.scrollLeft += half;
    }
  }

  function initMarquee(el) {
    var paused = false;
    var resumeTimer = null;
    var dragging = false;
    var moved = false;
    var autoScrolling = false;
    var pointerId = null;
    var startX = 0;
    var startScroll = 0;
    var last = performance.now();

    function pause() {
      paused = true;
      if (resumeTimer) window.clearTimeout(resumeTimer);
      resumeTimer = window.setTimeout(function () {
        paused = false;
        last = performance.now();
      }, RESUME_MS);
    }

    function onWheel(event) {
      var delta = Math.abs(event.deltaX) > Math.abs(event.deltaY)
        ? event.deltaX
        : event.deltaY;
      if (!delta) return;
      event.preventDefault();
      el.scrollLeft += delta;
      wrapScroll(el);
      pause();
    }

    function onPointerDown(event) {
      // Touch/pen keep native horizontal scroll; only mouse gets drag-to-scroll.
      if (event.pointerType !== "mouse") {
        pause();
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
      pause();
    }

    function onPointerMove(event) {
      if (!dragging || event.pointerId !== pointerId) return;
      var dx = event.clientX - startX;
      if (Math.abs(dx) > DRAG_CLICK_PX) moved = true;
      el.scrollLeft = startScroll - dx;
      wrapScroll(el);
      pause();
    }

    function onPointerUp(event) {
      if (event.pointerId !== pointerId) return;
      dragging = false;
      pointerId = null;
      el.classList.remove("is-dragging");
      try {
        el.releasePointerCapture(event.pointerId);
      } catch (err) { /* ignore */ }
      pause();
    }

    function onClickCapture(event) {
      if (!moved) return;
      event.preventDefault();
      event.stopPropagation();
      moved = false;
    }

    function onScroll() {
      if (autoScrolling) return;
      wrapScroll(el);
      pause();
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
      if (half > 0 && !reduced.matches && !paused && !dragging) {
        var dt = Math.min(48, now - last);
        autoScrolling = true;
        el.scrollLeft += (half / LOOP_MS) * dt;
        wrapScroll(el);
        autoScrolling = false;
      }
      last = now;
      window.requestAnimationFrame(tick);
    }

    window.requestAnimationFrame(tick);
  }

  document.querySelectorAll("[data-marquee]").forEach(initMarquee);
})();
