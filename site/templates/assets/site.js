(function () {
  "use strict";

  // Scene pickers filter the scene articles inside their section.
  var selects = Array.prototype.slice.call(document.querySelectorAll(".scene-select"));
  selects.forEach(function (select) {
    var section = document.getElementById(select.getAttribute("data-section"));
    if (!section) {
      return;
    }
    var scenes = Array.prototype.slice.call(section.querySelectorAll("article[data-scene]"));
    function filter() {
      var value = select.value;
      scenes.forEach(function (scene) {
        scene.hidden = scene.getAttribute("data-scene") !== value;
      });
    }
    select.addEventListener("change", filter);
    filter();
  });
})();
