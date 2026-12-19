(function () {
  "use strict";

  var scenes = Array.prototype.slice.call(document.querySelectorAll(".scrub-scene"));

  scenes.forEach(function (scene) {
    var bar = scene.querySelector(".scrub-bar");
    var chips = Array.prototype.slice.call(scene.querySelectorAll(".round-chip"));
    var panels = Array.prototype.slice.call(scene.querySelectorAll(".round-panel"));
    if (!bar || !chips.length) {
      return;
    }

    function show(roundId) {
      chips.forEach(function (chip) {
        var on = chip.getAttribute("data-round") === roundId;
        chip.setAttribute("aria-selected", on ? "true" : "false");
        chip.classList.toggle("is-active", on);
      });
      panels.forEach(function (panel) {
        panel.hidden = panel.getAttribute("data-round") !== roundId;
      });
    }

    chips.forEach(function (chip) {
      chip.addEventListener("click", function () {
        show(chip.getAttribute("data-round"));
      });
    });

    bar.addEventListener("keydown", function (event) {
      if (event.key !== "ArrowRight" && event.key !== "ArrowLeft") {
        return;
      }
      var current = chips.indexOf(document.activeElement || document.activeElement);
      if (current < 0) {
        return;
      }
      var next = event.key === "ArrowRight" ? current + 1 : current - 1;
      if (next < 0) {
        next = chips.length - 1;
      }
      if (next >= chips.length) {
        next = 0;
      }
      event.preventDefault();
      chips[next].focus();
      show(chips[next].getAttribute("data-round"));
    });

    show(chips[0].getAttribute("data-round"));
  });
})();
