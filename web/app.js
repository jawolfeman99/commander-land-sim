/* The page: reads the forms, runs the sim (in a Web Worker when it can),
   draws the tables and charts. No libraries, no network calls. */
(function () {
  "use strict";
  var Sim = window.CommanderSim;
  var $ = function (s, el) { return (el || document).querySelector(s); };
  var $$ = function (s, el) { return Array.prototype.slice.call((el || document).querySelectorAll(s)); };

  // Series: the two decks in deck mode, keep and mulligan in hand mode.
  var SERIES = {
    A: { name: "Your deck", short: "yours", color: "#338ced" },
    B: { name: "Second deck", short: "second", color: "#e76624" },
    K: { name: "Keep", short: "keep", color: "#338ced" },
    M: { name: "Mulligan", short: "mulligan", color: "#e76624" },
  };
  var deckEls = {
    A: $('fieldset[data-deck="A"]'), B: $('fieldset[data-deck="B"]'), H: $('fieldset[data-deck="H"]'),
  };
  var compare = $("#compare"), gamesSel = $("#games"), hgamesSel = $("#hgames"), mulled = $("#mulled");
  var last = { deck: null, hand: null };   // last results, for redraw on resize

  // ------------------------------------------------------------ tabs

  var mode = "deck";
  function setMode(m) {
    mode = m;
    ["deck", "hand"].forEach(function (x) {
      $("#tab-" + x).setAttribute("aria-selected", String(x === m));
      $("#mode-" + x).hidden = x !== m;
    });
    var r = last[m];
    if (r) render(r);   // charts drawn while hidden have no width
  }
  $("#tab-deck").addEventListener("click", function () { setMode("deck"); setHash(""); });
  $("#tab-hand").addEventListener("click", function () { setMode("hand"); setHash("hand"); });
  function setHash(h) {
    try { history.replaceState(null, "", location.pathname + location.search + (h ? "#" + h : "")); } catch (e) { /* ignore */ }
  }

  // ------------------------------------------------------------ deck inputs

  // Color order matters to the sim: other ramp is the first color and card
  // draw the last. This order puts green first and blue last when you have them.
  var COLOR_ORDER = "GWRBU";
  function orderColors(s) {
    s = String(s || "").toUpperCase();
    return COLOR_ORDER.split("").filter(function (c) { return s.indexOf(c) >= 0; }).join("");
  }
  function readDeck(id) {
    var el = deckEls[id], v = function (n) {
      var i = el.querySelector('[name="' + n + '"]');
      return i ? i.value.trim() : "0";   // the hand tab has no tapped or fetch boxes
    };
    var avg = v("avg");
    var colors = orderColors($$('[name="color"]', el).filter(function (c) { return c.checked; })
      .map(function (c) { return c.value; }).join(""));
    return {
      lands: parseInt(v("lands"), 10), ramp: parseInt(v("ramp"), 10), draw: parseInt(v("draw"), 10),
      commander: parseInt(v("commander"), 10), avg: avg === "" ? null : parseFloat(avg),
      tapped: parseInt(v("tapped"), 10), fetches: parseInt(v("fetches"), 10),
      colors: colors, duals: colors.length > 1 ? parseInt(v("duals"), 10) : 0,
    };
  }

  function writeDeck(id, d) {
    var el = deckEls[id];
    ["lands", "ramp", "draw", "commander", "avg", "tapped", "fetches", "duals"].forEach(function (k) {
      var i = el.querySelector('[name="' + k + '"]');
      if (i && d[k] != null && !isNaN(d[k])) i.value = d[k];
    });
    if (d.colors != null) {
      $$('[name="color"]', el).forEach(function (c) { c.checked = d.colors.indexOf(c.value) >= 0; });
      syncDuals(id);
    }
  }

  // "Lands that make all your colors" only means something with 2+ colors.
  function syncDuals(id) {
    var el = deckEls[id], n = $$('[name="color"]:checked', el).length;
    $('[name="duals"]', el).disabled = n < 2 || (id === "B" && !compare.checked);
  }

  // Lowest and highest average the curve builder can reach for this deck.
  function avgRange(d) {
    var ok = [];
    for (var i = 100; i <= 800; i += 5) {
      try { Sim.curveFor(i / 100, d.lands, Sim.rampMix(d.ramp), Sim.drawMix(d.draw)); ok.push(i / 100); }
      catch (e) { /* out of reach */ }
    }
    return ok.length ? [ok[0], ok[ok.length - 1]] : [0, 0];
  }

  function problem(d) {
    if ([d.lands, d.ramp, d.draw, d.commander].some(isNaN)) return "fill in every box";
    if (d.lands < 20 || d.lands > 50) return "lands should be between 20 and 50";
    if (d.ramp < 0 || d.ramp > Sim.MAX_RAMP) return "ramp goes from 0 to " + Sim.MAX_RAMP;
    if (d.draw < 0 || d.draw > Sim.MAX_DRAW) return "card draw goes from 0 to " + Sim.MAX_DRAW;
    if (d.commander < 1 || d.commander > 12) return "commander's mana value should be 1 to 12";
    if (d.lands + d.ramp + d.draw > 90) return "lands, ramp and draw add up to more than 90 of your 99";
    if ([d.tapped, d.fetches, d.duals].some(function (x) { return isNaN(x) || x < 0; }))
      return "tapped lands, fetchlands and lands that make all your colors can't be negative";
    if (d.duals + d.fetches > d.lands) return "you have more fetchlands and lands that make all your colors than lands";
    if (d.tapped + d.fetches > d.lands) return "you have more tapped lands and fetchlands than lands";
    if (d.colors.length > d.commander)
      return "a commander with " + d.colors.length + " colors costs at least " + d.colors.length + " mana";
    if (d.avg != null) {
      if (isNaN(d.avg)) return "average mana value should be a number like 3.2";
      try { Sim.curveFor(d.avg, d.lands, Sim.rampMix(d.ramp), Sim.drawMix(d.draw)); }
      catch (e) {
        var r = avgRange(d);
        return "an average mana value of " + d.avg + " can't be built with these cards. Try something from " +
          r[0].toFixed(2) + " to " + r[1].toFixed(2);
      }
    }
    return null;
  }

  function updateHints() {
    Object.keys(deckEls).forEach(function (id) {
      var d = readDeck(id), hint = deckEls[id].querySelector('[data-hint="avg"]');
      if ([d.lands, d.ramp, d.draw].some(isNaN) || d.lands + d.ramp + d.draw > 90 ||
          d.ramp > Sim.MAX_RAMP || d.draw > Sim.MAX_DRAW || d.ramp < 0 || d.draw < 0) {
        hint.textContent = ""; return;
      }
      var typ = Sim.typicalAvg(d.lands, d.ramp, d.draw);
      hint.textContent = d.avg == null ? "Blank uses a typical curve (" + typ.toFixed(2) + " for this deck)."
                                       : "A typical curve here would be " + typ.toFixed(2) + ".";
    });
  }

  compare.addEventListener("change", function () {
    deckEls.B.hidden = !compare.checked;
    $$("input", deckEls.B).forEach(function (i) { i.disabled = !compare.checked; });
    syncDuals("B");
  });
  $$("input", deckEls.B).forEach(function (i) { i.disabled = true; });
  ["A", "B"].forEach(function (id) {
    $$('[name="color"]', deckEls[id]).forEach(function (c) {
      c.addEventListener("change", function () { syncDuals(id); });
    });
  });
  document.addEventListener("input", updateHints);

  // ------------------------------------------------------------ the hand

  // Slot values: L land, R any nonland card, a mana value for a spell, or a
  // card name the Python code knows (sol, rock, draw2...).
  var CARD_OPTIONS = [
    ["", [["L", "Land"], ["R", "Any nonland card"]]],
    ["Ramp", [["sol", "Sol Ring (1)"], ["dork", "Mana dork (1)"], ["rock", "Mana rock (2)"],
              ["growth", "Rampant Growth (2)"], ["cultivate", "Cultivate (3)"]]],
    ["Card draw", [["cantrip", "Cantrip, draw 1 (1)"], ["draw2", "Draw two (2)"],
                   ["value", "Creature that draws (2)"], ["engine", "Draw engine (3)"],
                   ["draw3", "Draw three (4)"]]],
    ["Other spells", [1, 2, 3, 4, 5, 6, 7, 8, 9, 10].map(function (mv) { return [String(mv), mv + "-mana spell"]; })],
  ];
  // With colors on, lands are picked by color (LG is a Forest, LX makes
  // all your colors) and two more kinds of card: one your lands can cast,
  // one that needs a color they don't make (missing-color/missingcolor.py).
  var BASIC = { W: "Plains", U: "Island", B: "Swamp", R: "Mountain", G: "Forest" };
  var COLOR_EXTRA = [["LW", "Plains"], ["LU", "Island"], ["LB", "Swamp"], ["LR", "Mountain"], ["LG", "Forest"],
                     ["LX", "Land, all your colors"], ["on", "Card you can cast"], ["off", "Card you can't cast"]];
  var LABEL = {};
  CARD_OPTIONS.forEach(function (g) { g[1].forEach(function (o) { LABEL[o[0]] = o[1]; }); });
  COLOR_EXTRA.forEach(function (o) { LABEL[o[0]] = o[1]; });
  function isLandTok(v) { return v === "L" || /^L[WUBRGX]$/.test(v); }
  var RAMP_SET = ["sol", "dork", "rock", "growth", "cultivate"];
  var DRAW_SET = ["cantrip", "draw2", "value", "engine", "draw3"];
  function kindClass(v) {
    if (v === "L") return "k-land";
    if (isLandTok(v)) return "k-land c-" + v.charAt(1);
    if (v === "R" || v === "on") return "k-any";
    if (v === "off") return "k-any k-off";
    if (RAMP_SET.indexOf(v) >= 0) return "k-ramp";
    if (DRAW_SET.indexOf(v) >= 0) return "k-draw";
    return "k-spell";
  }
  function costOf(v) {
    if (isLandTok(v) || v === "R" || v === "on" || v === "off") return "";
    var m = /\((\d+)\)$/.exec(LABEL[v]);
    return m ? m[1] : v;
  }

  var hand = [];
  function handColors() { return readDeck("H").colors; }

  // The choices on each card, for a deck with these colors ("" = none).
  function optionsHtml(colors) {
    var groups = CARD_OPTIONS;
    if (colors) {
      var lands = colors.split("").map(function (c) { return ["L" + c, BASIC[c]]; });
      if (colors.length > 1) lands.push(["LX", LABEL.LX]);
      groups = [["Lands", lands], ["", [["R", LABEL.R], ["on", LABEL.on], ["off", LABEL.off]]]].concat(CARD_OPTIONS.slice(1));
    }
    return groups.map(function (g) {
      var opts = g[1].map(function (o) { return '<option value="' + o[0] + '">' + o[1] + "</option>"; }).join("");
      return g[0] ? '<optgroup label="' + g[0] + '">' + opts + "</optgroup>" : opts;
    }).join("");
  }

  // Make every card fit the deck's colors: a plain land becomes a basic of
  // your first color, and so on.
  function fitHand(colors) {
    hand = hand.map(function (v) {
      if (!colors) return isLandTok(v) ? "L" : v === "on" || v === "off" ? "R" : v;
      if (isLandTok(v)) {
        var c = v.charAt(1);
        if (c === "X") return colors.length > 1 ? v : "L" + colors[0];
        return c && colors.indexOf(c) >= 0 ? v : "L" + colors[0];
      }
      return v;
    });
  }

  // slots: up to seven card values. Missing ones are random nonland cards.
  function setHand(slots) {
    hand = [];
    // Only card values the page knows (they can come from a shared link).
    slots.forEach(function (c) { if (hand.length < 7 && LABEL.hasOwnProperty(c)) hand.push(c); });
    while (hand.length < 7) hand.push("R");
    fitHand(handColors());
    drawHand();
  }

  function drawHand() {
    var ol = $("#hand"), opts = optionsHtml(handColors());
    ol.textContent = "";
    hand.forEach(function (v, i) {
      var li = document.createElement("li");
      li.className = "cardtile " + kindClass(v);
      li.innerHTML = '<span class="cost" aria-hidden="true"></span><span class="cname" aria-hidden="true"></span>' +
        '<label><span class="sr"></span><select>' + opts + "</select></label>";
      $(".cost", li).textContent = costOf(v);
      $(".cname", li).textContent = LABEL[v].replace(/ \(\d+\)$/, "");
      $(".sr", li).textContent = "Card " + (i + 1);
      $("select", li).setAttribute("data-slot", String(i));
      ol.appendChild(li);
    });
    $$("select", ol).forEach(function (s, i) { s.value = hand[i]; });
    var lands = hand.filter(isLandTok).length;
    var any = hand.filter(function (v) { return v === "R"; }).length;
    $("#handsum").textContent = lands + (lands === 1 ? " land" : " lands") + ", " +
      plural(7 - lands - any, "card", "cards") + " you picked, " + any + " random nonland " + (any === 1 ? "card." : "cards.");
  }

  $("#hand").addEventListener("change", function (e) {
    var i = e.target.getAttribute("data-slot");
    if (i == null) return;
    hand[+i] = e.target.value;
    drawHand();
    var again = $('select[data-slot="' + i + '"]');
    if (again) again.focus();
  });

  $$('[name="color"]', deckEls.H).forEach(function (c) {
    c.addEventListener("change", function () { syncDuals("H"); fitHand(handColors()); drawHand(); });
  });

  // Presets: data-lands is a count, or colors like "G,G,G" for a deck with
  // data-colors. Presets without colors turn colors off, as in their videos.
  $$(".presets button").forEach(function (b) {
    b.addEventListener("click", function () {
      var cards = b.getAttribute("data-cards"), lands = b.getAttribute("data-lands");
      var colors = b.getAttribute("data-colors") || "";
      writeDeck("H", { colors: colors, duals: parseInt(b.getAttribute("data-duals") || "0", 10) });
      var slots = /^\d+$/.test(lands) ? new Array(parseInt(lands, 10)).fill("L")
                                       : lands.split(",").map(function (c) { return "L" + c; });
      setHand(slots.concat(cards ? cards.split(",") : []));
    });
  });

  function handOpts() {
    var colors = handColors();
    var lands = hand.filter(isLandTok);
    var cards = hand.filter(function (v) { return !isLandTok(v) && v !== "R"; });
    if (!colors) return { handLands: lands.length, cards: cards };
    return { handColors: lands.map(function (v) { return v === "LX" ? colors : v.charAt(1); }), cards: cards };
  }

  // ------------------------------------------------------------ running

  var worker = null;
  // Same ?v= as the script tags in index.html, so an update reaches the worker too.
  var tag = $('script[src^="app.js"]'), ver = tag && /[?&]v=([\w.]+)/.exec(tag.getAttribute("src"));
  try { worker = new Worker("worker.js" + (ver ? "?v=" + ver[1] : "")); } catch (e) { worker = null; }

  function run(jobs, done, progress, fail) {
    if (worker) {
      worker.onmessage = function (e) {
        if (e.data.progress != null) progress(e.data.progress);
        else if (e.data.error) fail(e.data.error);
        else done(e.data.results);
      };
      worker.onerror = function () {
        // Some browsers block workers on pages opened straight from disk.
        worker = null;
        run(jobs, done, progress, fail);
      };
      worker.postMessage({ jobs: jobs });
      return;
    }
    setTimeout(function () {
      try {
        done(jobs.map(function (j) { return Sim.run(j); }));
      } catch (err) { fail(String(err.message || err)); }
    }, 30);
  }

  function start(form, jobs, label, onDone) {
    var go = $(".go", form), bar = $(".progress", form), err = $(".error", form);
    err.hidden = true;
    go.disabled = true; go.textContent = "Simulating...";
    bar.hidden = false; bar.firstElementChild.style.width = "0%";
    run(jobs, function (results) {
      go.disabled = false; go.textContent = label;
      bar.hidden = true;
      onDone(results);
    }, function (p) {
      bar.firstElementChild.style.width = Math.round(p * 100) + "%";
    }, function (msg) {
      go.disabled = false; go.textContent = label; bar.hidden = true;
      err.textContent = "Something went wrong: " + msg; err.hidden = false;
    });
  }

  function showError(form, msg) {
    var err = $(".error", form);
    err.textContent = msg.charAt(0).toUpperCase() + msg.slice(1) + ".";
    err.hidden = false;
  }

  function reveal(id) {
    var sec = $(id);
    sec.hidden = false;
    sec.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  $("#form").addEventListener("submit", function (e) {
    e.preventDefault();
    simulateDeck();
  });

  function simulateDeck() {
    var form = $("#form"), ids = compare.checked ? ["A", "B"] : ["A"];
    var games = parseInt(gamesSel.value, 10), decks = [];
    for (var i = 0; i < ids.length; i++) {
      var d = readDeck(ids[i]), p = problem(d);
      if (p) return showError(form, (ids.length > 1 ? SERIES[ids[i]].name + ": " : "") + p);
      d.games = games; d.seed = 1;
      decks.push(d);
    }
    start(form, decks.map(function (d) { return { kind: "deck", opts: d }; }), "Simulate", function (results) {
      last.deck = { kind: "deck", ids: ids, decks: decks, results: results };
      $("#results").hidden = false;     // before drawing, so charts can measure their width
      render(last.deck);
      setQuery(deckQuery());
      reveal("#results");
    });
  }

  $("#hform").addEventListener("submit", function (e) {
    e.preventDefault();
    simulateHand();
  });

  function simulateHand() {
    var form = $("#hform"), d = readDeck("H"), p = problem(d);
    if (p) return showError(form, p);
    var h = handOpts(), handLands = h.handColors ? h.handColors.length : h.handLands;
    if (handLands > d.lands) return showError(form, "your hand has more lands than your deck");
    if (h.handColors) {
      var nx = h.handColors.filter(function (c) { return c.length > 1; }).length;
      if (nx > d.duals) return showError(form, "your hand has " + plural(nx, "land", "lands") +
        " that make all your colors, but the deck has " + d.duals);
    }
    var opts = Object.assign({}, d, h, { games: parseInt(hgamesSel.value, 10), seed: 1, alreadyMulled: mulled.checked });
    start(form, [{ kind: h.handColors ? "colorhand" : "hand", opts: opts }], "Keep or mulligan?", function (results) {
      var r = results[0];
      last.hand = { kind: "hand", ids: ["K", "M"], opts: opts, raw: r,
                    results: [Object.assign({}, r.keep, deckInfo(r)), Object.assign({}, r.mulligan, deckInfo(r))] };
      $("#hresults").hidden = false;
      render(last.hand);
      setQuery(handQuery());
      reveal("#hresults");
    });
  }

  function deckInfo(r) { return { turns: Sim.TURNS, commander: r.commander, colors: r.colors || "" }; }

  // ------------------------------------------------------------ results

  var DECK_ROWS = [
    { label: "Commander cast on turn (average)", key: "cmdr_turn", fmt: 2, better: -1,
      tip: "Games where it never comes down count as turn 13." },
    { label: "Commander out on curve", key: "cmdr_on_time", pct: true, better: 1, curve: true },
    { label: "Mana spent on real spells, turns 1-6", key: "spent_t1_t6", fmt: 1, better: 1 },
    { label: "Mana spent on real spells, turns 1-8", key: "spent_t1_t8", fmt: 1, better: 1 },
    { label: "Mana spent on real spells, turns 1-10", key: "spent_t1_t10", fmt: 1, better: 1 },
    { label: "Spells cast, turns 1-8", key: "cast_t1_t8", fmt: 1, better: 1,
      note: "not counting your commander, ramp and draw" },
    { label: "No spell cast in turns 1-4", key: "no_spell_t1_t4", pct: true, better: -1 },
    { label: "Missed land drops, turns 1-6", key: "missed_t1_t6", fmt: 2, better: -1 },
    { label: "Cards drawn, turns 1-12", key: "drawn_t1_t12", fmt: 1, better: 1 },
    { label: "Hand empty after turn 12", key: "empty_t12", pct: true, better: -1 },
    { label: "Mana left unused, turns 1-12", key: "wasted_t1_t12", fmt: 1, better: -1 },
    { label: "Mulligans per game", key: "mulls", fmt: 2, better: -1 },
    { label: "All your colors by turn 3", key: "colors_by_t3", pct: true, better: 1, colors: true },
    { label: "All your colors by turn 4", key: "colors_by_t4", pct: true, better: 1, colors: true },
    { label: "Cards you can't cast for lack of a color, turn 4", key: "color_stuck_t4", fmt: 2, better: -1, colors: true,
      note: "in hand, average" },
  ];
  // five-lands/fivelands.py's table
  var HAND_ROWS = [
    { label: "Commander cast on turn (average)", key: "cmdr_turn", fmt: 2, better: -1,
      tip: "Games where it never comes down count as turn 13." },
    { label: "Commander out on curve", key: "cmdr_on_time", pct: true, better: 1, curve: true },
    { label: "Mana spent on real spells, turns 1-4", key: "spent_t1_t4", fmt: 1, better: 1 },
    { label: "Mana spent on real spells, turns 1-6", key: "spent_t1_t6", fmt: 1, better: 1 },
    { label: "Mana spent on real spells, turns 1-8", key: "spent_t1_t8", fmt: 1, better: 1, key8: true },
    { label: "Mana spent on real spells, turns 1-10", key: "spent_t1_t10", fmt: 1, better: 1 },
    { label: "Mana spent on real spells, turns 1-12", key: "spent_t1_t12", fmt: 1, better: 1 },
    { label: "Spells cast, turns 1-8", key: "cast_t1_t8", fmt: 1, better: 1,
      note: "not counting your commander, ramp and draw" },
    { label: "Turns 2-8 with nothing cast", key: "idle_t2_t8", fmt: 2, better: -1 },
    { label: "Hand empty after turn 6", key: "empty_t6", pct: true, better: -1 },
    { label: "Hand empty after turn 8", key: "empty_t8", pct: true, better: -1 },
    { label: "Missed land drops, turns 1-6", key: "missed_t1_t6", fmt: 2, better: -1 },
    { label: "All your colors by turn 3", key: "colors_by_t3", pct: true, better: 1, colors: true },
    { label: "All your colors by turn 4", key: "colors_by_t4", pct: true, better: 1, colors: true },
    { label: "All your colors by turn 6", key: "colors_by_t6", pct: true, better: 1, colors: true },
    { label: "Cards you can't cast for lack of a color, turn 4", key: "color_stuck_t4", fmt: 2, better: -1, colors: true,
      note: "in hand, average" },
  ];

  function fmt(row, v) {
    if (v == null) return "n/a";
    return row.pct ? (v * 100).toFixed(1) + "%" : v.toFixed(row.fmt);
  }

  function render(state) {
    var root = state.kind === "hand" ? $("#hresults") : $("#results");
    var rs = state.results, two = rs.length > 1, ids = state.ids;
    var rows = state.kind === "hand" ? HAND_ROWS : DECK_ROWS;
    // Deck mode: second minus first. Hand mode: keep minus mulligan.
    var diffHead = state.kind === "hand" ? "Keeping" : "Difference";
    var html = "<thead><tr><th></th>" + ids.map(function (id) {
      return '<th scope="col"><span class="swatch" style="background:' + SERIES[id].color + '"></span> ' + SERIES[id].name + "</th>";
    }).join("") + (two ? '<th scope="col">' + diffHead + "</th>" : "") + "</tr></thead><tbody>";
    var anyColors = rs.some(function (r) { return r.colors; });
    rows.forEach(function (row) {
      if (row.colors && !anyColors) return;
      var sub = row.note ? row.note : "";
      if (row.curve) {
        var cmdrs = rs.map(function (r) { return r.commander; });
        sub = cmdrs[0] === cmdrs[cmdrs.length - 1] ? "by turn " + cmdrs[0] : "by the turn that matches its mana value";
      }
      html += '<tr' + (row.key8 && state.kind === "hand" ? ' class="key"' : "") + '><th scope="row"' +
        (row.tip ? ' title="' + row.tip + '"' : "") + ">" + row.label +
        (sub ? ' <span class="note">(' + sub + ")</span>" : "") + "</th>";
      rs.forEach(function (r) { html += "<td>" + fmt(row, r[row.key]) + "</td>"; });
      if (two && rs.some(function (r) { return r[row.key] == null; })) html += '<td class="same">n/a</td>';
      else if (two) {
        var d = state.kind === "hand" ? rs[0][row.key] - rs[1][row.key] : rs[1][row.key] - rs[0][row.key];
        var shown = row.pct ? (d * 100).toFixed(1) : d.toFixed(row.fmt);
        var zero = Number(shown) === 0;
        var good = d * row.better > 0;
        html += '<td class="' + (zero ? "same" : good ? "better" : "worse") + '">' +
          (zero ? "same" : (d > 0 ? "+" : "") + shown + (row.pct ? " pts" : "") + (good ? " better" : " worse")) + "</td>";
      }
      html += "</tr>";
    });
    $(".stats", root).innerHTML = html + "</tbody>";

    if (state.kind === "hand") {
      renderVerdict(state);
      $(".decknote", root).innerHTML = "Hand: " + describeHand(state.opts) + "<br>Deck: " + describeDeckShort(state.opts, state.raw) +
        "<br>" + state.raw.games.toLocaleString("en-US") + " games each way. \"Keeping\" is keep minus mulligan.";
      $(".cmdline", root).textContent = handCli(state.opts);
    } else {
      $(".decknote", root).innerHTML = rs.map(function (r, i) {
        return (two ? "<b>" + SERIES[ids[i]].name + ":</b> " : "") + describe(r);
      }).join("<br>") + "<br>" + rs[0].games.toLocaleString("en-US") + " games per deck.";
      $(".cmdline", root).textContent = state.decks.map(deckCli).join("\n");
    }

    var series = function (fn) {
      return rs.map(function (r, i) { return { id: ids[i], values: fn(r) }; });
    };
    lineChart($('[data-chart="mana"]', root), series(function (r) { return r.mana_by_turn; }),
      { fmt: function (v) { return v.toFixed(1); } });
    lineChart($('[data-chart="cmdr"]', root), series(function (r) { return r.cmdr_by_turn; }),
      { max: 1, pct: true, fmt: function (v) { return Math.round(v * 100) + "%"; } });
    lineChart($('[data-chart="spent"]', root), series(function (r) {
      var out = []; for (var t = 1; t <= r.turns; t++) out.push(r["spent_t" + t]); return out;
    }), { fmt: function (v) { return v.toFixed(1); } });
    var colorFig = $('[data-chart="colors"]', root), withColors = rs.map(function (r, i) { return [r, ids[i]]; })
      .filter(function (x) { return x[0].colors; });
    colorFig.hidden = !withColors.length;
    if (withColors.length) {
      lineChart(colorFig, withColors.map(function (x) { return { id: x[1], values: x[0].colors_by_turn }; }),
        { max: 1, pct: true, fmt: function (v) { return Math.round(v * 100) + "%"; } });
    }
    turnTable($(".turntable", root), state);
  }

  function renderVerdict(state) {
    var k = state.results[0].spent_t1_t8, m = state.results[1].spent_t1_t8, d = k - m;
    var call = d > 0.3 ? "Keep" : d < -0.3 ? "Mulligan" : "Coin flip";
    var why = d > 0.3 ? "Keeping gets you " + d.toFixed(1) + " more mana on real spells by turn 8"
            : d < -0.3 ? "A mulligan gets you " + (-d).toFixed(1) + " more mana on real spells by turn 8"
            : "Both come out within " + Math.max(0.1, Math.abs(d)).toFixed(1) + " mana on real spells by turn 8";
    var v = $("#verdict");
    v.className = "verdict v-" + call.toLowerCase().replace(" ", "");
    v.innerHTML = "<b>" + call + "</b><span>" + why + " (" + k.toFixed(1) + " if you keep, " + m.toFixed(1) +
      " if you mulligan" + (state.opts.alreadyMulled ? " to six" : "") + ").</span>";
  }

  function plural(n, one, many) { return n + " " + (n === 1 ? one : many); }

  function describeHand(o) {
    var names = o.cards.map(function (c) {
      return /^\d+$/.test(c) ? "a " + c + "-mana spell" : LABEL[c].replace(/ \(\d+\)$/, "");
    });
    var nLands = o.handColors ? o.handColors.length : o.handLands;
    var any = 7 - nLands - o.cards.length;
    var landPart = [plural(o.handLands, "land", "lands")];
    if (o.handColors) {
      var counts = {};
      o.handColors.forEach(function (c) { counts[c] = (counts[c] || 0) + 1; });
      landPart = Object.keys(counts).map(function (c) {
        var n = counts[c];
        if (c.length > 1) return plural(n, "land that makes all your colors", "lands that make all your colors");
        return n + " " + BASIC[c] + (n === 1 || c === "W" ? "" : "s");
      });
      if (!o.handColors.length) landPart = ["no lands"];
    }
    var parts = landPart.concat(names);
    if (any) parts.push(plural(any, "random nonland card", "random nonland cards"));
    return parts.join(", ") + "." + (o.alreadyMulled ? " Free mulligan already used." : "");
  }

  function colorText(colors, duals) {
    return colors ? "Colors " + colors + (colors.length > 1 ? ", " + plural(duals, "land makes", "lands make") + " all of them" : "") : "";
  }

  function describeDeckShort(o, r) {
    return o.lands + " lands, " + o.ramp + " ramp, " + o.draw + " draw, average mana value " +
      r.deck_avg.toFixed(2) + ", commander " + o.commander + "." + (o.colors ? " " + colorText(o.colors, o.duals) + "." : "");
  }

  function describe(r) {
    var rm = r.ramp_mix, parts = [];
    if (rm.sol) parts.push("Sol Ring");
    if (rm.rock) parts.push(plural(rm.rock, "2-mana rock", "2-mana rocks"));
    if (rm.dork) parts.push(plural(rm.dork, "mana dork", "mana dorks"));
    if (rm.growth) parts.push(plural(rm.growth, "Rampant Growth", "Rampant Growths"));
    if (rm.cultivate) parts.push(plural(rm.cultivate, "Cultivate", "Cultivates"));
    var dr = [];
    if (r.draw2) dr.push(plural(r.draw2, "draw-two spell", "draw-two spells"));
    if (r.engine) dr.push(plural(r.engine, "draw engine", "draw engines"));
    if (r.value) dr.push(plural(r.value, "creature that draws", "creatures that draw"));
    if (r.draw3) dr.push(plural(r.draw3, "draw-three spell", "draw-three spells"));
    if (r.cantrip) dr.push(plural(r.cantrip, "cantrip", "cantrips"));
    var curve = r.curve.split(" ").filter(function (p) { return !/:0$/.test(p); })
      .map(function (p) { var x = p.split(":"); return x[1] + "×" + (x[0] === "8" ? "8+" : x[0]); }).join(", ");
    var landBits = [];
    if (r.tapped) landBits.push(r.tapped + " enter tapped");
    if (r.fetches) landBits.push(plural(r.fetches, "fetchland", "fetchlands"));
    return r.lands + " lands" + (landBits.length ? " (" + landBits.join(", ") + ")" : "") +
      (r.colors ? ". " + colorText(r.colors, r.duals) : "") + ". Ramp: " + (parts.join(", ") || "none") + ". Draw: " + (dr.join(", ") || "none") +
      ". Other spells by mana value: " + curve + ". Average mana value " + r.avg.toFixed(2) +
      ", commander " + r.commander + ".";
  }

  function deckCli(d) {
    return "python3 web/websim.py deck --lands " + d.lands + " --ramp " + d.ramp + " --draw " + d.draw +
      " --commander " + d.commander + (d.avg != null ? " --avg " + d.avg : "") +
      (d.tapped ? " --tapped " + d.tapped : "") + (d.fetches ? " --fetches " + d.fetches : "") +
      (d.colors ? " --colors " + d.colors + (d.duals ? " --duals " + d.duals : "") : "") + " --games " + d.games;
  }

  function handCli(o) {
    if (o.handColors) {
      return "python3 missing-color/missingcolor.py hand --lands " + o.handColors.join(" ") +
        (o.cards.length ? " --cards " + o.cards.join(" ") : "") +
        (o.alreadyMulled ? " --already-mulled" : "") + " --colors " + o.colors + " --duals " + o.duals +
        " --deck-lands " + o.lands + " --ramp " + o.ramp + " --draw " + o.draw + " --commander " + o.commander +
        (o.avg != null ? " --avg " + o.avg : "") + " --games " + o.games;
    }
    return "python3 five-lands/fivelands.py hand --lands " + o.handLands +
      (o.cards.length ? " --cards " + o.cards.join(" ") : "") +
      (o.alreadyMulled ? " --already-mulled" : "") +
      " --deck-lands " + o.lands + " --ramp " + o.ramp + " --draw " + o.draw + " --commander " + o.commander +
      (o.avg != null ? " --avg " + o.avg : "") + " --games " + o.games;
  }

  function turnTable(table, state) {
    var rs = state.results, two = rs.length > 1;
    var cols = [["Mana", function (r, t) { return r.mana_by_turn[t].toFixed(2); }],
                ["Lands", function (r, t) { return r.lands_by_turn[t].toFixed(2); }],
                ["Commander out", function (r, t) { return (r.cmdr_by_turn[t] * 100).toFixed(1) + "%"; }],
                ["Spent so far", function (r, t) { return r["spent_t" + (t + 1)].toFixed(1); }],
                ["Cards in hand", function (r, t) { return r["gas_t" + (t + 1)].toFixed(2); }]];
    if (rs.some(function (r) { return r.colors; })) {
      cols.push(["All colors", function (r, t) { return r.colors ? (r.colors_by_turn[t] * 100).toFixed(1) + "%" : "n/a"; }]);
    }
    var h = "<thead><tr><th>Turn</th>";
    cols.forEach(function (c) {
      state.ids.forEach(function (id) { h += "<th>" + c[0] + (two ? " (" + SERIES[id].short + ")" : "") + "</th>"; });
    });
    h += "</tr></thead><tbody>";
    for (var t = 0; t < rs[0].turns; t++) {
      h += "<tr><td>" + (t + 1) + "</td>";
      cols.forEach(function (c) { rs.forEach(function (r) { h += "<td>" + c[1](r, t) + "</td>"; }); });
      h += "</tr>";
    }
    table.innerHTML = h + "</tbody>";
  }

  // ------------------------------------------------------------ charts

  var SVGNS = "http://www.w3.org/2000/svg";
  function el(name, attrs, parent) {
    var e = document.createElementNS(SVGNS, name);
    for (var k in attrs) e.setAttribute(k, attrs[k]);
    if (parent) parent.appendChild(e);
    return e;
  }

  // Top of the y axis: four gridline steps of a round size.
  function niceMax(v) {
    var raw = v / 4, steps = [1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10], p = Math.pow(10, Math.floor(Math.log10(raw)));
    for (var i = 0; i < steps.length; i++) if (steps[i] * p >= raw) return 4 * steps[i] * p;
    return 40 * p;
  }

  function lineChart(fig, series, opt) {
    var legend = $(".legend", fig), plot = $(".plot", fig);
    legend.innerHTML = series.length > 1 ? series.map(function (s) {
      return '<span><i style="background:' + SERIES[s.id].color + '"></i>' + SERIES[s.id].name + "</span>";
    }).join("") : "";
    plot.innerHTML = "";
    var W = Math.max(300, plot.clientWidth || 480), H = 240;
    var m = { l: 40, r: 12, t: 10, b: 30 }, iw = W - m.l - m.r, ih = H - m.t - m.b;
    var n = series[0].values.length;
    var top = opt.max || niceMax(Math.max.apply(null, series.map(function (s) { return Math.max.apply(null, s.values); })) * 1.05);
    var x = function (i) { return m.l + (n === 1 ? iw / 2 : i * iw / (n - 1)); };
    var y = function (v) { return m.t + ih - v / top * ih; };
    var svg = el("svg", { viewBox: "0 0 " + W + " " + H, role: "img",
      "aria-label": $("figcaption b", fig).textContent + ", turns 1 to " + n + ". Numbers are in the turn by turn table below." }, plot);
    var g = el("g", { "class": "grid" }, svg), ax = el("g", { "class": "axis" }, svg);
    for (var k = 0; k <= 4; k++) {
      var v = top * k / 4;
      el("line", { x1: m.l, x2: W - m.r, y1: y(v), y2: y(v) }, g);
      var tx = el("text", { x: m.l - 8, y: y(v) + 4, "text-anchor": "end" }, ax);
      tx.textContent = opt.pct ? Math.round(v * 100) + "%" : (Math.round(v * 10) / 10);
    }
    for (var i = 0; i < n; i++) {
      var lb = el("text", { x: x(i), y: H - 10, "text-anchor": "middle" }, ax);
      lb.textContent = i + 1;
    }
    var sg = el("g", { "class": "series" }, svg);
    series.forEach(function (s) {
      var d = s.values.map(function (v, i) { return (i ? "L" : "M") + x(i).toFixed(1) + " " + y(v).toFixed(1); }).join("");
      el("path", { d: d, stroke: SERIES[s.id].color }, sg);
    });
    // hover: crosshair + tooltip
    var cross = el("line", { "class": "cross", y1: m.t, y2: m.t + ih, visibility: "hidden" }, svg);
    var dots = series.map(function (s) { return el("circle", { r: 5, fill: SERIES[s.id].color, visibility: "hidden" }, sg); });
    var tip = document.createElement("div");
    tip.className = "tip"; tip.hidden = true; plot.appendChild(tip);
    var hit = el("rect", { x: m.l - 10, y: 0, width: iw + 20, height: H, fill: "transparent" }, svg);
    function show(evt) {
      var r = svg.getBoundingClientRect(), scale = W / r.width;
      var px = ((evt.touches ? evt.touches[0].clientX : evt.clientX) - r.left) * scale;
      var i = Math.max(0, Math.min(n - 1, Math.round((px - m.l) / iw * (n - 1))));
      cross.setAttribute("x1", x(i)); cross.setAttribute("x2", x(i)); cross.setAttribute("visibility", "visible");
      series.forEach(function (s, j) {
        dots[j].setAttribute("cx", x(i)); dots[j].setAttribute("cy", y(s.values[i]));
        dots[j].setAttribute("visibility", "visible");
      });
      tip.innerHTML = "<b>Turn " + (i + 1) + "</b>" + series.map(function (s) {
        return '<br><i style="background:' + SERIES[s.id].color + '"></i>' + (series.length > 1 ? SERIES[s.id].name + ": " : "") + opt.fmt(s.values[i]);
      }).join("");
      tip.hidden = false;
      var left = x(i) / scale + 12, tw = tip.offsetWidth;
      if (left + tw > r.width) left = x(i) / scale - tw - 12;
      tip.style.left = left + "px";
      tip.style.top = (y(Math.max.apply(null, series.map(function (s) { return s.values[i]; }))) / scale - 10) + "px";
    }
    function hide() {
      tip.hidden = true; cross.setAttribute("visibility", "hidden");
      dots.forEach(function (d) { d.setAttribute("visibility", "hidden"); });
    }
    hit.addEventListener("mousemove", show);
    hit.addEventListener("touchstart", show, { passive: true });
    hit.addEventListener("touchmove", show, { passive: true });
    hit.addEventListener("mouseleave", hide);
  }

  var resizeTimer;
  window.addEventListener("resize", function () {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(function () { if (last[mode]) render(last[mode]); }, 150);
  });

  // ------------------------------------------------------------ share links
  // Deck: ?a=lands,ramp,draw,commander,avg,tapped,fetches,colors,duals&b=...&g=games
  //       (the last four can be left off: older links have five)
  // Hand: ?h=L,L,L,sol,3,R,R&d=(as a deck)&m=1&g=games#hand
  //       with colors, lands are LG (Forest), LU (Island), LX (all colors)...

  function pack(d) {
    var p = [d.lands, d.ramp, d.draw, d.commander, d.avg == null ? "" : d.avg];
    if (d.tapped || d.fetches || d.colors) p.push(d.tapped || 0, d.fetches || 0, d.colors, d.duals || 0);
    return p.join(",");
  }
  function unpack(s) {
    var p = String(s).split(",");
    var colors = orderColors(p[7]);
    return { lands: parseInt(p[0], 10), ramp: parseInt(p[1], 10), draw: parseInt(p[2], 10),
             commander: parseInt(p[3], 10), avg: p[4] ? parseFloat(p[4]) : null,
             tapped: parseInt(p[5] || "0", 10), fetches: parseInt(p[6] || "0", 10),
             colors: colors, duals: parseInt(p[8] || "0", 10) };
  }
  function deckQuery() {
    return "?a=" + pack(readDeck("A")) + (compare.checked ? "&b=" + pack(readDeck("B")) : "") + "&g=" + gamesSel.value;
  }
  function handQuery() {
    return "?h=" + hand.join(",") + "&d=" + pack(readDeck("H")) + (mulled.checked ? "&m=1" : "") +
      "&g=" + hgamesSel.value + "#hand";
  }
  function setQuery(q) {
    try { history.replaceState(null, "", location.pathname + q); } catch (e) { /* some embeds block it */ }
  }

  $$(".copylink").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var url = location.origin + location.pathname + (mode === "hand" ? handQuery() : deckQuery());
      var note = $(".copied", btn.parentNode);
      var done = function () { note.textContent = "Link copied"; note.hidden = false; setTimeout(function () { note.hidden = true; }, 2000); };
      var fallback = function () { note.textContent = url; note.hidden = false; };
      if (navigator.clipboard) navigator.clipboard.writeText(url).then(done, fallback);
      else fallback();
    });
  });

  function selectGames(sel, g) {
    g = parseInt(g, 10);
    if ($('option[value="' + g + '"]', sel)) sel.value = String(g);
  }

  var q = new URLSearchParams(location.search);
  setHand(["L", "L", "L"]);
  if (q.get("h")) {
    if (q.get("d")) writeDeck("H", unpack(q.get("d")));
    var slots = q.get("h").split(",").filter(function (v) { return LABEL.hasOwnProperty(v); }).slice(0, 7);
    // lands first, as the Python deals them
    setHand(slots.filter(isLandTok).concat(slots.filter(function (v) { return !isLandTok(v) && v !== "R"; })));
    mulled.checked = q.get("m") === "1";
    if (q.get("g")) selectGames(hgamesSel, q.get("g"));
    updateHints();
    setMode("hand");
    simulateHand();
  } else if (q.get("a")) {
    writeDeck("A", unpack(q.get("a")));
    if (q.get("b")) {
      compare.checked = true;
      compare.dispatchEvent(new Event("change"));
      writeDeck("B", unpack(q.get("b")));
    }
    if (q.get("g")) selectGames(gamesSel, q.get("g"));
    updateHints();
    simulateDeck();
  } else {
    updateHints();
    if (location.hash === "#hand") setMode("hand");
  }
})();
