/* AI Fur Good v5.6 optional tools (loaded on demand by core.js lazy()): a manual stopwatch read only on
   Start and Stop clicks (no timer), the [simulated] donor sensitivity table, the pinned reproducibility card,
   the M11 field status and a fixed [simulated] showcase. No network, no storage, no dynamic code. */
"use strict";
(function () {
  var COST = /*COST-BEGIN*/{"avg_donation_usd": 12.0, "donor_points": [0, 1, 5, 25], "hosting_usd": 1.5, "label": "[simulated]", "payment_fee_fixed_usd": 0.3, "payment_fee_rate": 0.029}/*COST-END*/;
  var REPRO = /*REPRO-BEGIN*/[{"key": "repro_bundle", "value": "bf84f90a4bc8 / 249087"}, {"key": "repro_teacher", "value": "0.7072"}, {"key": "repro_student_batch", "value": "0.7038"}, {"key": "repro_student_single", "value": "0.6954"}, {"key": "repro_head4", "value": "0.7748"}, {"key": "repro_groupcv", "value": "KEEP_BASELINE_V522"}]/*REPRO-END*/;
  var SHOWCASE = /*SHOWCASE-BEGIN*/[{"label": "[simulated]", "posters": 3, "sim_id": "SIM-0003", "week": 1}, {"label": "[simulated]", "posters": 5, "sim_id": "SIM-0006", "week": 2}, {"label": "[simulated]", "posters": 4, "sim_id": "SIM-0010", "week": 3}]/*SHOWCASE-END*/;
  var watch = { t0: null, lastMin: null };

  /*SENS-FN-BEGIN*/
  function sensRows(cost) {
    var gift = Math.round(cost.avg_donation_usd * 1000);
    var fee = Math.round(cost.avg_donation_usd * cost.payment_fee_rate * 1000 + cost.payment_fee_fixed_usd * 1000);
    var host = Math.round(cost.hosting_usd * 1000);
    var rows = [];
    for (var i = 0; i < cost.donor_points.length; i++) {
      var n = cost.donor_points[i];
      rows.push({ donors: n, gross: n * gift, fees: n * fee, hosting: host, shelter: n * (gift - fee) - host,
        label: cost.label });
    }
    return rows;
  }

  function money(mills) {
    var neg = mills < 0;
    var c = Math.floor((Math.abs(mills) + 5) / 10);
    var cents = c % 100;
    return (neg ? "-" : "") + Math.floor(c / 100) + "." + (cents < 10 ? "0" : "") + cents;
  }
  /*SENS-FN-END*/

  function cell(tag, text) {
    var el = document.createElement(tag);
    el.textContent = text;
    return el;
  }

  function section(core, box, headKey, noteKey) {
    var h = cell("h3", core.t(headKey));
    box.appendChild(h);
    if (noteKey) {
      var p = cell("p", core.t(noteKey));
      p.className = "note";
      box.appendChild(p);
    }
  }

  function kv(box, a, b) {
    var row = document.createElement("div");
    row.className = "kv";
    row.appendChild(cell("div", a));
    row.appendChild(cell("div", b));
    box.appendChild(row);
  }

  function watchText(core) {
    if (watch.t0 !== null) {
      return core.t("timer_running");
    }
    if (watch.lastMin !== null) {
      return core.fill(core.t("timer_result"), { minutes: watch.lastMin });
    }
    return core.t("timer_idle");
  }

  function button(core, key, onClick) {
    var b = cell("button", core.t(key));
    b.type = "button";
    b.addEventListener("click", onClick);
    return b;
  }

  function renderWatch(core, box) {
    section(core, box, "stopwatch_h", "timer_note");
    var status = cell("p", watchText(core));
    status.className = "note";
    status.setAttribute("aria-live", "polite");
    var refresh = function () {
      status.textContent = watchText(core);
    };
    box.appendChild(button(core, "timer_start", function () {
      watch.t0 = performance.now();
      watch.lastMin = null;
      refresh();
    }));
    box.appendChild(button(core, "timer_stop", function () {
      if (watch.t0 === null) {
        return;
      }
      var ms = Math.max(0, performance.now() - watch.t0);
      watch.t0 = null;
      watch.lastMin = (Math.round(ms / 6000) / 10).toFixed(1);
      refresh();
    }));
    box.appendChild(button(core, "timer_clear", function () {
      watch.t0 = null;
      watch.lastMin = null;
      refresh();
    }));
    box.appendChild(status);
  }

  function renderSens(core, box) {
    section(core, box, "sens_h", "sens_note");
    var wrap = document.createElement("div");
    wrap.className = "sens";
    var table = document.createElement("table");
    var head = document.createElement("tr");
    var cols = ["sens_col_donors", "sens_col_gross", "sens_col_fees", "sens_col_hosting", "sens_col_net",
      "sens_col_label"];
    for (var i = 0; i < cols.length; i++) {
      var th = cell("th", core.t(cols[i]));
      th.setAttribute("scope", "col");
      head.appendChild(th);
    }
    table.appendChild(head);
    var rows = sensRows(COST);
    for (var j = 0; j < rows.length; j++) {
      var r = rows[j];
      var tr = document.createElement("tr");
      tr.appendChild(cell("td", String(r.donors)));
      tr.appendChild(cell("td", money(r.gross)));
      tr.appendChild(cell("td", money(r.fees)));
      tr.appendChild(cell("td", money(r.hosting)));
      tr.appendChild(cell("td", money(r.shelter)));
      tr.appendChild(cell("td", r.label));
      table.appendChild(tr);
    }
    wrap.appendChild(table);
    box.appendChild(wrap);
  }

  function render(core) {
    var box = core.el("extras");
    while (box.firstChild) {
      box.removeChild(box.firstChild);
    }
    renderWatch(core, box);
    renderSens(core, box);
    section(core, box, "repro_h", "repro_note");
    for (var i = 0; i < REPRO.length; i++) {
      kv(box, core.t(REPRO[i].key), REPRO[i].value);
    }
    kv(box, core.t("m11"), core.t("status_unmeasured"));
    section(core, box, "showcase_h", "showcase_note");
    for (var k = 0; k < SHOWCASE.length; k++) {
      var s = SHOWCASE[k];
      kv(box, s.sim_id + " / " + s.week, s.posters + " " + s.label);
    }
  }

  self.V56_EXTRAS = { render: render };
})();
