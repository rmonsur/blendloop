(function () {
  "use strict";

  document.documentElement.classList.add("js");

  var tabs = Array.prototype.slice.call(document.querySelectorAll(".tab"));
  var panels = Array.prototype.slice.call(document.querySelectorAll(".panel"));

  function activate(targetId) {
    tabs.forEach(function (tab) {
      var on = tab.getAttribute("data-target") === targetId;
      tab.setAttribute("aria-selected", on ? "true" : "false");
      tab.classList.toggle("is-active", on);
    });
    panels.forEach(function (panel) {
      panel.classList.toggle("active", panel.id === targetId);
    });
  }

  tabs.forEach(function (tab) {
    tab.addEventListener("click", function () {
      activate(tab.getAttribute("data-target"));
    });
  });

  if (tabs.length) {
    activate(tabs[0].getAttribute("data-target"));
  }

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
