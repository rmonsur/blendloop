(function () {
  "use strict";

  var MIDPOINT = 0.5;
  var RANGE_MAX = 1000;
  var scenes = Array.prototype.slice.call(document.querySelectorAll(".wipe-scene"));

  function labelFor(u) {
    if (u <= 0.001) {
      return "Start";
    }
    if (u < MIDPOINT - 0.001) {
      return "Start / BlendLoop Final";
    }
    if (u <= MIDPOINT + 0.001) {
      return "BlendLoop Final";
    }
    if (u < 0.999) {
      return "BlendLoop Final / Hidden Ground Truth";
    }
    return "Hidden Ground Truth";
  }

  scenes.forEach(function (scene) {
    var range = scene.querySelector(".wipe-range");
    var startLayer = scene.querySelector('[data-layer="start"]');
    var finalLayer = scene.querySelector('[data-layer="final"]');
    var goalLayer = scene.querySelector('[data-layer="goal"]');
    var divider = scene.querySelector(".wipe-divider");
    var stageName = scene.querySelector(".wipe-stage-name");
    if (!range || !startLayer || !finalLayer || !goalLayer || !divider) {
      return;
    }

    function apply() {
      var u = Number(range.value) / RANGE_MAX;
      var x;
      if (u <= MIDPOINT) {
        // Pass 1: BlendLoop Final wipes in from the left over Start.
        x = u * 200;
        startLayer.style.clipPath = "inset(0 0 0 " + x + "%)";
        finalLayer.style.clipPath = "inset(0 " + (100 - x) + "% 0 0)";
        goalLayer.style.clipPath = "inset(0 0 0 100%)";
      } else {
        // Pass 2: Hidden Ground Truth wipes in from the left over Final.
        x = (u - MIDPOINT) * 200;
        startLayer.style.clipPath = "inset(0 0 0 100%)";
        finalLayer.style.clipPath = "inset(0 0 0 " + x + "%)";
        goalLayer.style.clipPath = "inset(0 " + (100 - x) + "% 0 0)";
      }
      divider.style.left = x + "%";
      var label = labelFor(u);
      if (stageName) {
        stageName.textContent = label;
      }
      range.setAttribute("aria-valuetext", label);
    }

    range.addEventListener("input", apply);
    apply();
  });
})();
