(function () {
  "use strict";

  var TICK_MS = 50;
  var SIM_SECONDS_PER_TICK = 0.5;
  var TENTHS_PER_SECOND = 10;
  var boards = Array.prototype.slice.call(document.querySelectorAll(".race-board"));

  function findState(series, t) {
    var current = series[0];
    for (var i = 0; i < series.length; i += 1) {
      if (series[i][0] <= t) {
        current = series[i];
      } else {
        break;
      }
    }
    return current;
  }

  boards.forEach(function (board) {
    var data = JSON.parse(board.getAttribute("data-series"));
    var range = board.querySelector(".race-range");
    var clock = board.querySelector(".race-clock");
    var play = board.querySelector(".race-play");
    if (!data || !range || !clock || !play) {
      return;
    }
    var markers = {};
    var lives = {};
    Array.prototype.slice.call(board.querySelectorAll(".race-marker")).forEach(function (marker) {
      markers[marker.getAttribute("data-system")] = marker;
    });
    Array.prototype.slice.call(board.querySelectorAll(".race-live")).forEach(function (el) {
      lives[el.getAttribute("data-live")] = el;
    });
    var timer = null;
    var idleLabel = "Play " + data.budget + " s race";

    function render() {
      var t = Number(range.value) / TENTHS_PER_SECOND;
      clock.textContent = t.toFixed(1) + " s";
      Object.keys(data.systems).forEach(function (sysId) {
        var point = findState(data.systems[sysId], t);
        var marker = markers[sysId];
        if (marker) {
          marker.setAttribute("cx", point[2]);
          marker.setAttribute("cy", point[3]);
        }
        var live = lives[sysId];
        if (live) {
          live.textContent =
            "time " + t.toFixed(1) + " s \u00b7 round " + point[4] + " \u00b7 error " + point[1].toFixed(3);
        }
      });
    }

    function stop() {
      if (timer) {
        window.clearInterval(timer);
        timer = null;
      }
      play.textContent = idleLabel;
    }

    play.addEventListener("click", function () {
      if (timer) {
        stop();
        return;
      }
      if (Number(range.value) >= Number(range.max)) {
        range.value = 0;
      }
      play.textContent = "Pause";
      timer = window.setInterval(function () {
        var next = Number(range.value) + SIM_SECONDS_PER_TICK * TENTHS_PER_SECOND;
        if (next >= Number(range.max)) {
          range.value = range.max;
          render();
          stop();
          return;
        }
        range.value = next;
        render();
      }, TICK_MS);
    });

    range.addEventListener("input", function () {
      stop();
      render();
    });

    render();
  });
})();
