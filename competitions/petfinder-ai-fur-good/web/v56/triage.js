/* AI Fur Good v5.6 triage list (loaded on demand by core.js lazy()). Twelve synthetic listings SIM-0001 to
   SIM-0012 plus the user-typed TYPED-1; no real listing, no network, no storage, no timers. With the model
   wrapper loaded, each synthetic feature vector is scored by the frozen v5.1 listing-only student. */
"use strict";
(function () {
  var MODEL_KEY = "v51_student_listing_only";
  var LISTINGS = /*LISTINGS-BEGIN*/[
    {"age_months": 2, "is_dog": 1, "pet_name": "Mochi", "photo_count": 3, "sim_id": "SIM-0001"},
    {"age_months": 30, "is_dog": 1, "pet_name": "Bubu", "photo_count": 1, "sim_id": "SIM-0002"},
    {"age_months": 48, "is_dog": 0, "pet_name": "Oren", "photo_count": 0, "sim_id": "SIM-0003"},
    {"age_months": 5, "is_dog": 0, "pet_name": "Comot", "photo_count": 4, "sim_id": "SIM-0004"},
    {"age_months": 14, "is_dog": 1, "pet_name": "Lucky", "photo_count": 2, "sim_id": "SIM-0005"},
    {"age_months": 72, "is_dog": 1, "pet_name": "Hitam", "photo_count": 1, "sim_id": "SIM-0006"},
    {"age_months": 3, "is_dog": 0, "pet_name": "Tompok", "photo_count": 5, "sim_id": "SIM-0007"},
    {"age_months": 24, "is_dog": 0, "pet_name": "Kiki", "photo_count": 2, "sim_id": "SIM-0008"},
    {"age_months": 9, "is_dog": 1, "pet_name": "Snowy", "photo_count": 3, "sim_id": "SIM-0009"},
    {"age_months": 96, "is_dog": 0, "pet_name": "Belang", "photo_count": 1, "sim_id": "SIM-0010"},
    {"age_months": 1, "is_dog": 1, "pet_name": "Lada", "photo_count": 6, "sim_id": "SIM-0011"},
    {"age_months": 36, "is_dog": 1, "pet_name": "Coco", "photo_count": 0, "sim_id": "SIM-0012"}
  ]/*LISTINGS-END*/;
  var model = null;

  function own(obj, key) {
    return Object.prototype.hasOwnProperty.call(obj, key);
  }

  function useModel(bundle) {
    model = null;
    if (!bundle || typeof bundle !== "object" || !own(bundle, "models") || !own(bundle.models, MODEL_KEY)) {
      return false;
    }
    var m = bundle.models[MODEL_KEY];
    if (!m || !Array.isArray(m.features) || !Array.isArray(m.trees) || !Array.isArray(m.platt) ||
        m.platt.length !== 2 || typeof m.init !== "number") {
      return false;
    }
    model = m;
    return true;
  }

  function treeCount() {
    return model ? model.trees.length : 0;
  }

  function featureVector(x) {
    var named = {
      is_dog: x.is_dog,
      age_months_log: Math.log(1 + x.age_months),
      age_months_capped: Math.min(x.age_months, 120),
      is_puppy_kitten: x.age_months <= 6 ? 1 : 0,
      is_senior: x.age_months >= 84 ? 1 : 0,
      photo_count_log: Math.log(1 + x.photo_count),
      has_no_photo: x.photo_count === 0 ? 1 : 0,
      quantity_log: Math.log(2)
    };
    var v = [];
    for (var i = 0; i < model.features.length; i++) {
      var f = model.features[i];
      v.push(own(named, f) ? named[f] : 0);
    }
    return v;
  }

  function scoreTree(tree, v) {
    var i = 0;
    for (var guard = 0; guard < tree.length; guard++) {
      var n = tree[i];
      if (!n || n.length === 1) {
        return n ? n[0] : 0;
      }
      i = Math.fround(v[n[0]]) <= n[1] ? n[2] : n[3];
    }
    return 0;
  }

  function probability(x) {
    var v = featureVector(x);
    var raw = model.init;
    for (var i = 0; i < model.trees.length; i++) {
      raw += scoreTree(model.trees[i], v);
    }
    return 1 / (1 + Math.exp(-(model.platt[0] + model.platt[1] * raw)));
  }

  function band(x) {
    if (model) {
      var p = probability(x);
      return p >= 0.6 ? "high" : (p >= 0.4 ? "mid" : "low");
    }
    return x.age_months >= 24 ? "high" : (x.age_months >= 6 ? "mid" : "low");
  }

  function render(core) {
    var box = core.el("triage-list");
    while (box.firstChild) {
      box.removeChild(box.firstChild);
    }
    var listings = [];
    for (var i = 0; i < LISTINGS.length; i++) {
      var x = LISTINGS[i];
      var item = { sim_id: x.sim_id, pet_name: x.pet_name, age_months: x.age_months, risk_band: band(x),
        source: "sim" };
      listings.push(item);
      var li = document.createElement("li");
      var p = document.createElement("p");
      p.textContent = item.sim_id + ": " + core.fill(core.t("card_line"), { name: item.pet_name,
        months: item.age_months, band: item.risk_band });
      li.appendChild(p);
      var b = document.createElement("button");
      b.type = "button";
      b.className = "to-poster";
      b.setAttribute("data-sim-id", item.sim_id);
      b.textContent = core.t("to_poster");
      b.addEventListener("click", function (ev) {
        var id = ev.currentTarget.getAttribute("data-sim-id");
        for (var j = 0; j < core.state.listings.length; j++) {
          if (core.state.listings[j].sim_id === id) {
            core.prefill(core.state.listings[j]);
            return;
          }
        }
      });
      li.appendChild(b);
      box.appendChild(li);
    }
    core.state.listings = listings;
  }

  self.V56_TRIAGE = { render: render, useModel: useModel, treeCount: treeCount };
})();
