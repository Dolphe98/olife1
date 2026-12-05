(function () {
  var toggle = document.getElementById("s1-menu");
  var sheet = document.getElementById("s1-sheet");
  if (!toggle || !sheet) return;

  var wide = window.matchMedia("(min-width: 740px)");

  function setOpen(open) {
    sheet.hidden = !open;
    toggle.setAttribute("aria-expanded", open ? "true" : "false");
    toggle.setAttribute("aria-label", open ? "Close menu" : "Open menu");
  }

  toggle.addEventListener("click", function () {
    setOpen(sheet.hidden);
  });

  sheet.querySelectorAll("a").forEach(function (link) {
    link.addEventListener("click", function () {
      setOpen(false);
    });
  });

  document.addEventListener("keydown", function (event) {
    if (event.key === "Escape") setOpen(false);
  });

  document.addEventListener("click", function (event) {
    if (sheet.hidden) return;
    if (toggle.contains(event.target) || sheet.contains(event.target)) return;
    setOpen(false);
  });

  function closeIfWide(event) {
    if (event.matches) setOpen(false);
  }

  if (wide.addEventListener) {
    wide.addEventListener("change", closeIfWide);
  }
})();
