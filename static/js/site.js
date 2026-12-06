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

    var track = trackOf(el);
    if (!track) return;

    var pointerId = null;
    var lastX = 0;
    var moved = false;
    var scrolling = false;
    var wheelTimer = null;

    function startScroll(event) {
      if (pointerId !== null) return;
      if (event.pointerType === "mouse" && event.button !== 0) return;
      pointerId = event.pointerId;
      lastX = event.clientX;
      moved = false;
      scrolling = false;
      try {
        el.setPointerCapture(pointerId);
      } catch (err) { /* ignore */ }
    }

    function moveScroll(event) {
      if (event.pointerId !== pointerId) return;
      var dx = event.clientX - lastX;
      lastX = event.clientX;
      if (!dx) return;
      if (Math.abs(dx) > DRAG_CLICK_PX || scrolling) {
        if (!scrolling) {
          scrolling = true;
          moved = true;
          pause(track);
          el.classList.add("is-dragging");
        }
        scrub(track, dx);
      }
    }

    function endScroll(event) {
      if (pointerId === null) return;
      if (event && event.pointerId != null && event.pointerId !== pointerId) return;
      pointerId = null;
      el.classList.remove("is-dragging");
      try {
        if (event && event.pointerId != null) el.releasePointerCapture(event.pointerId);
      } catch (err) { /* ignore */ }
      // User stopped scrolling → infinite motion continues from here.
      if (scrolling) play(track);
      scrolling = false;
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
      if (!moved) return;
      event.preventDefault();
      event.stopPropagation();
      moved = false;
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

  document.querySelectorAll("[data-marquee]").forEach(initMarquee);
})();
