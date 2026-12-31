/*
 * Commander deck simulator, in the browser.
 *
 * A line-by-line JavaScript port of curve/curve.py (the mana curve episode's
 * sim, which builds on the land, ramp and card draw episodes). It even uses
 * the same random number generator as Python, so with the same deck, game
 * count and seed it plays the exact same games and gives the exact same
 * numbers as:
 *
 *     python3 curve.py deck --avg 3.4 --lands 37 --ramp 10 --draw 10 --commander 5
 *
 * web/check_against_python.js runs both and compares them.
 *
 * Works in a browser (window.CommanderSim / Web Worker) and in Node (require).
 */
(function (root) {
  "use strict";

  // ------------------------------------------------ Python's random module
  // MT19937, seeded the way random.Random(int) seeds it, with shuffle() and
  // randrange() done the way Python does them (_randbelow with getrandbits).

  function PyRandom(seed) {
    this.mt = new Uint32Array(624);
    this.mti = 625;
    var a = Math.abs(Math.floor(seed));
    var key = [];
    while (a > 0) {
      key.push(a % 4294967296);
      a = Math.floor(a / 4294967296);
    }
    if (!key.length) key.push(0);
    this.initByArray(key);
  }

  PyRandom.prototype.initGenrand = function (s) {
    var mt = this.mt;
    mt[0] = s >>> 0;
    for (var i = 1; i < 624; i++) {
      var prev = mt[i - 1] ^ (mt[i - 1] >>> 30);
      // 1812433253 * prev + i, mod 2^32, without losing precision
      mt[i] = ((((prev & 0xffff0000) >>> 16) * 1812433253) << 16) +
              (prev & 0x0000ffff) * 1812433253 + i;
    }
    this.mti = 624;
  };

  PyRandom.prototype.initByArray = function (key) {
    var mt = this.mt;
    this.initGenrand(19650218);
    var i = 1, j = 0, n = 624;
    var k = n > key.length ? n : key.length;
    for (; k; k--) {
      var s = mt[i - 1] ^ (mt[i - 1] >>> 30);
      mt[i] = (mt[i] ^ (((((s & 0xffff0000) >>> 16) * 1664525) << 16) +
              ((s & 0x0000ffff) * 1664525))) + key[j] + j;
      i++; j++;
      if (i >= n) { mt[0] = mt[n - 1]; i = 1; }
      if (j >= key.length) j = 0;
    }
    for (k = n - 1; k; k--) {
      var s2 = mt[i - 1] ^ (mt[i - 1] >>> 30);
      mt[i] = (mt[i] ^ (((((s2 & 0xffff0000) >>> 16) * 1566083941) << 16) +
              (s2 & 0x0000ffff) * 1566083941)) - i;
      i++;
      if (i >= n) { mt[0] = mt[n - 1]; i = 1; }
    }
    mt[0] = 0x80000000;
  };

  PyRandom.prototype.uint32 = function () {
    var mt = this.mt, y, kk;
    if (this.mti >= 624) {
      for (kk = 0; kk < 624 - 397; kk++) {
        y = (mt[kk] & 0x80000000) | (mt[kk + 1] & 0x7fffffff);
        mt[kk] = mt[kk + 397] ^ (y >>> 1) ^ (y & 1 ? 0x9908b0df : 0);
      }
      for (; kk < 623; kk++) {
        y = (mt[kk] & 0x80000000) | (mt[kk + 1] & 0x7fffffff);
        mt[kk] = mt[kk + (397 - 624)] ^ (y >>> 1) ^ (y & 1 ? 0x9908b0df : 0);
      }
      y = (mt[623] & 0x80000000) | (mt[0] & 0x7fffffff);
      mt[623] = mt[396] ^ (y >>> 1) ^ (y & 1 ? 0x9908b0df : 0);
      this.mti = 0;
    }
    y = mt[this.mti++];
    y ^= y >>> 11;
    y ^= (y << 7) & 0x9d2c5680;
    y ^= (y << 15) & 0xefc60000;
    y ^= y >>> 18;
    return y >>> 0;
  };

  PyRandom.prototype.randbelow = function (n) {
    var k = 32 - Math.clz32(n);         // n.bit_length()
    var r = this.uint32() >>> (32 - k);
    while (r >= n) r = this.uint32() >>> (32 - k);
    return r;
  };

  PyRandom.prototype.choice = function (seq) {
    return seq[this.randbelow(seq.length)];
  };

  // random.sample(population, k), same draws as Python's.
  PyRandom.prototype.sample = function (population, k) {
    var n = population.length, result = new Array(k), i, j;
    if (k < 0 || k > n) throw new Error("Sample larger than population or is negative");
    var setsize = 21;
    if (k > 5) setsize += Math.pow(4, Math.ceil(Math.log(k * 3) / Math.log(4)));
    if (n <= setsize) {
      var pool = population.slice();
      for (i = 0; i < k; i++) {
        j = this.randbelow(n - i);
        result[i] = pool[j];
        pool[j] = pool[n - i - 1];
      }
    } else {
      var selected = {};
      for (i = 0; i < k; i++) {
        j = this.randbelow(n);
        while (selected[j]) j = this.randbelow(n);
        selected[j] = true;
        result[i] = population[j];
      }
    }
    return result;
  };

  PyRandom.prototype.shuffle = function (x) {
    for (var i = x.length - 1; i > 0; i--) {
      var j = this.randbelow(i + 1);
      var t = x[i]; x[i] = x[j]; x[j] = t;
    }
  };

  // ------------------------------------------------------------- the cards
  // A card is a number: kind * 16 + mana value. Same cards, same order as
  // curve.py's (kind, cost) tuples.

  var LAND = 0, SPELL = 1, SOL = 2, ROCK = 3, DORK = 4, GROWTH = 5, CULT = 6,
      CANTRIP = 7, DRAW2 = 8, DRAW3 = 9, ENGINE = 10, VALUE = 11,
      TAPLAND_K = 12, FETCH_K = 13,   // tapped lands and fetchlands
      MDFC = 14, MDFC_T = 15,         // spell/land cards: the land side can enter untapped, or not
      MOX = 16, CHROME = 17, DIAMOND = 18, AMBER = 19, PETAL = 20, RITUAL = 21, SONG = 22;
  var NAMES = ["land", "spell", "sol", "rock", "dork", "growth", "cultivate",
               "cantrip", "draw2", "draw3", "engine", "value", "tapland", "fetch", "mdfc", "mdfc_t",
               "mox", "chrome", "diamond", "amber", "petal", "ritual", "song"];
  var RAMP = [SOL, DORK, ROCK, GROWTH, CULT];
  var DRAWS = [CANTRIP, DRAW2, DRAW3, ENGINE, VALUE];
  var DRAW_SPELLS = [CANTRIP, DRAW2, DRAW3];
  var COST = {}; COST[SOL] = 1; COST[DORK] = 1; COST[ROCK] = 2; COST[GROWTH] = 2;
  COST[CULT] = 3; COST[CANTRIP] = 1; COST[DRAW2] = 2; COST[DRAW3] = 4;
  COST[ENGINE] = 3; COST[VALUE] = 2;
  COST[MOX] = COST[CHROME] = COST[DIAMOND] = COST[AMBER] = COST[PETAL] = 0; COST[RITUAL] = 1; COST[SONG] = 3;
  var CARDS = {}; CARDS[CANTRIP] = 1; CARDS[DRAW2] = 2; CARDS[DRAW3] = 3; CARDS[VALUE] = 1;
  var TURNS = 12, RAMP_FIRST_UNTIL = 4, HAND_LIMIT = 7;

  var DEFAULT_CURVE = { 1: 5, 2: 11, 3: 12, 4: 10, 5: 7, 6: 5, 7: 4 };
  var SHAPE = { 1: 5, 2: 11, 3: 12, 4: 10, 5: 7, 6: 5, 7: 3, 8: 1 };
  var RAMP_ORDER = [SOL, ROCK, GROWTH, ROCK, CULT, ROCK, GROWTH, DORK, CULT, ROCK,
                    ROCK, GROWTH, CULT, ROCK, DORK, GROWTH, ROCK, CULT, ROCK, GROWTH,
                    DORK, ROCK, CULT, GROWTH];
  var DRAW_ORDER = [DRAW2, ENGINE, VALUE, DRAW2, DRAW3, VALUE, DRAW2, ENGINE, DRAW3,
                    CANTRIP, VALUE, DRAW2, CANTRIP, ENGINE, DRAW3, VALUE, DRAW2,
                    CANTRIP, VALUE, DRAW3, ENGINE, DRAW2, CANTRIP, VALUE];

  function card(kind, mv) { return kind * 16 + mv; }
  function kindOf(c) { return c >> 4; }
  function mvOf(c) { return c & 15; }
  var LAND_CARD = card(LAND, 0);

  function mix(order, kinds, n) {
    if (n > order.length) throw new Error("goes up to " + order.length);
    var m = [];
    kinds.forEach(function (k) { m.push([k, 0]); });
    for (var i = 0; i < n; i++) {
      for (var j = 0; j < m.length; j++) if (m[j][0] === order[i]) m[j][1]++;
    }
    return m;   // [kind, count] pairs, in Python's dict order
  }
  function rampMix(n) { return mix(RAMP_ORDER, RAMP, n); }
  function drawMix(n) { return mix(DRAW_ORDER, DRAWS, n); }

  function curveSpells(curve) {
    var spells = [];
    Object.keys(curve).map(Number).sort(function (a, b) { return a - b; })
      .forEach(function (mv) { for (var i = 0; i < curve[mv]; i++) spells.push(card(SPELL, mv)); });
    return spells;
  }

  // extras: MDFCs, Moxes and rituals (see deckParts()).
  function buildDeck(lands, ramp, draw, curve, tapped, fetches, extras) {
    var deck = [], i;
    tapped = tapped || 0; fetches = fetches || 0;
    if (tapped + fetches > lands) throw new Error("more tapped lands and fetchlands than lands");
    for (i = 0; i < lands - tapped - fetches; i++) deck.push(LAND_CARD);
    for (i = 0; i < tapped; i++) deck.push(card(TAPLAND_K, 0));
    for (i = 0; i < fetches; i++) deck.push(card(FETCH_K, 0));
    (extras ? extras.fast : []).concat(ramp, draw).forEach(function (p) {
      for (var i = 0; i < p[1]; i++) deck.push(card(p[0], COST[p[0]]));
    });
    if (extras) for (i = 0; i < extras.mdfcs; i++) deck.push(card(extras.mdfcKind, extras.mdfcMv));
    var spells = curveSpells(curve || DEFAULT_CURVE);
    var need = 99 - deck.length;
    if (need < 0) throw new Error("more than 99 lands, ramp and draw");
    if (need <= spells.length) {
      var step = need ? spells.length / need : 0, picked = [];
      for (i = 0; i < need; i++) picked.push(spells[Math.floor(i * step)]);
      spells = picked;
    } else {
      var rng = new PyRandom(0);
      while (spells.length < need) spells.push(spells[rng.randbelow(spells.length)]);
    }
    return deck.concat(spells);
  }

  function tilt(k, n) {
    var mvs = [1, 2, 3, 4, 5, 6, 7, 8], w = {}, tot = 0, raw = {}, out = {}, left = n;
    mvs.forEach(function (mv) { w[mv] = SHAPE[mv] * Math.exp(k * mv); tot += w[mv]; });
    mvs.forEach(function (mv) {
      raw[mv] = n * w[mv] / tot;
      out[mv] = Math.floor(raw[mv]);
      left -= out[mv];
    });
    // Python's sorted() is stable, so ties keep mana value order.
    var order = mvs.slice().sort(function (a, b) {
      var d = (raw[b] - out[b]) - (raw[a] - out[a]);
      return d !== 0 ? d : a - b;
    });
    for (var i = 0; i < left; i++) out[order[i]]++;
    return out;
  }

  function totalMv(c) {
    var s = 0;
    for (var mv in c) s += Number(mv) * c[mv];
    return s;
  }

  function curveFor(avg, lands, ramp, draw, mdfcs, mdfcMv) {
    var nfix = 0, mvfix = 0;
    ramp.concat(draw).forEach(function (p) { nfix += p[1]; mvfix += COST[p[0]] * p[1]; });
    if (mdfcs) { nfix += mdfcs; mvfix += mdfcs * mdfcMv; }
    var nspell = 99 - lands - nfix;
    var want = avg * (99 - lands) - mvfix;
    var lo = -4.0, hi = 4.0;
    for (var i = 0; i < 60; i++) {
      var mid = (lo + hi) / 2;
      if (totalMv(tilt(mid, nspell)) < want) lo = mid; else hi = mid;
    }
    var a = tilt(lo, nspell), b = tilt(hi, nspell);
    var best = Math.abs(totalMv(b) - want) < Math.abs(totalMv(a) - want) ? b : a;
    for (;;) {
      var gap = want - totalMv(best);
      if (Math.abs(gap) <= 0.5) break;   // curve.py: exactly 0.5 cannot get closer
      var step = gap > 0 ? 1 : -1, pick = null;
      for (var mv = 1; mv <= 8; mv++) {
        if (best[mv] && mv + step >= 1 && mv + step <= 8 &&
            (pick === null || best[mv] > best[pick])) pick = mv;
      }
      if (pick === null) throw new Error("that average can't be reached with these cards");
      best[pick]--;
      best[pick + step]++;
    }
    var out = {};
    for (var m = 1; m <= 8; m++) if (best[m]) out[m] = best[m];
    return out;
  }

  function avgMv(deck) {
    var s = 0, n = 0;
    deck.forEach(function (c) {
      var k = kindOf(c);
      if (k !== LAND && k !== TAPLAND_K && k !== FETCH_K) { s += mvOf(c); n++; }
    });
    return s / n;
  }

  // -------------------------------------------------------------- mulligans

  function count(hand, kinds) {
    var n = 0;
    for (var i = 0; i < hand.length; i++) if (kinds.indexOf(kindOf(hand[i])) >= 0) n++;
    return n;
  }
  var CHEAP_HELP = RAMP.concat([CANTRIP, DRAW2, VALUE]);
  var LANDS = [LAND];

  function keepRule(hand, mulls, toBottom) {
    var lands = count(hand, LANDS);
    if (mulls === 0) return (lands >= 3 && lands <= 5) || (lands === 2 && count(hand, CHEAP_HELP) > 0);
    if (toBottom === 0) return lands >= 2 && lands <= 5;
    if (toBottom === 1) return lands >= 2 && lands <= 6;
    return lands >= 1;
  }

  function remove(arr, c) { arr.splice(arr.indexOf(c), 1); }

  // First card with the highest mana value (Python's max() keeps the first).
  function firstMax(cards) {
    var best = cards[0];
    for (var i = 1; i < cards.length; i++) if (mvOf(cards[i]) > mvOf(best)) best = cards[i];
    return best;
  }

  function bottomCards(hand, k) {
    hand = hand.slice();
    for (var n = 0; n < k; n++) {
      var pick;
      if (count(hand, LANDS) > 4) {
        pick = LAND_CARD;
      } else {
        var spells = hand.filter(function (c) { return kindOf(c) === SPELL; });
        var others = hand.filter(function (c) { return kindOf(c) !== LAND; });
        if (spells.length) pick = firstMax(spells);
        else if (others.length) pick = firstMax(others);
        else pick = LAND_CARD;
      }
      remove(hand, pick);
    }
    return hand;
  }

  // mulls: mulligans already taken (the hand test starts at 1, the free one).
  function mulligan(deck, rng, mulls) {
    mulls = mulls || 0;
    for (;;) {
      var lib = deck.slice();
      rng.shuffle(lib);
      var hand = lib.slice(0, 7);
      lib = lib.slice(7);
      var toBottom = Math.max(0, mulls - 1);
      if (toBottom >= 4 || keepRule(hand, mulls, toBottom)) {
        var kept = bottomCards(hand, toBottom);
        var rest = hand.slice();
        kept.forEach(function (c) { remove(rest, c); });
        return { hand: kept, lib: lib.concat(rest), mulls: mulls };
      }
      mulls++;
    }
  }

  // --------------------------------------------------------------- one game
  // curve.py's play() with colors off, no tapped lands and no fetchlands
  // (the defaults the core videos used). searchRng: land search takes a
  // random basic (curve.py's search_rng, used by the hand videos).

  // curve.py's best_first and colorsim.py's: sums[i][n] is true if some of the
  // cards from i on cost exactly n together (n up to your mana).
  function sumsFrom(mvs, mana) {
    var sums = new Array(mvs.length + 1), i, n;
    sums[mvs.length] = new Uint8Array(mana + 1);
    sums[mvs.length][0] = 1;
    for (i = mvs.length - 1; i >= 0; i--) {
      sums[i] = sums[i + 1].slice();
      for (n = mvs[i]; n <= mana; n++) if (sums[i + 1][n - mvs[i]]) sums[i][n] = 1;
    }
    return sums;
  }
  // The most expensive card that is part of a combination using as much of
  // your mana as possible. fits: cards you can afford, most expensive first.
  function bestFirst(fits, mana) {
    var mvs = fits.map(mvOf), sums = sumsFrom(mvs, mana), top = mana;
    while (!sums[0][top]) top--;
    for (var i = 0; i < fits.length; i++) {
      if (top >= mvs[i] && sums[i + 1][top - mvs[i]]) return fits[i];
    }
    return fits[0];
  }

  // fit: "biggest" or "best", which spell to cast next (see curve.py's play).
  function play(hand, lib, commander, turns, searchRng, fit) {
    hand = hand.slice();
    lib = lib.slice();
    var st = { pos: 0, lands: 0, rocks: 0, dorksReady: 0, dorksNew: 0, engines: 0,
               enginesNew: 0, cmdr: null, spent: 0, other: 0, wasted: 0, drawn: 0,
               discards: 0, missed: 0, played: false, avail: 0, t: 0, cast: 0 };
    var out = { lands: [], mana: [], spent: [], wasted: [], drawn: [], gas: [],
                discards: [], missed: [], empty: [], cast: [], idle: [], dead: [] };

    function draw(n) {
      for (var i = 0; i < n; i++) {
        if (st.pos < lib.length) { hand.push(lib[st.pos]); st.pos++; st.drawn++; }
      }
    }
    function fetchLand() {
      if (searchRng) {
        var basics = [];
        for (var b = st.pos; b < lib.length; b++) if (lib[b] === LAND_CARD) basics.push(b);
        if (!basics.length) return false;
        lib.splice(searchRng.choice(basics), 1);
        return true;
      }
      for (var i = st.pos; i < lib.length; i++) {
        if (lib[i] === LAND_CARD) { lib.splice(i, 1); return true; }
      }
      return false;
    }
    function landDrop() {
      if (st.played) return;
      var i = hand.indexOf(LAND_CARD);
      if (i < 0) return;
      hand.splice(i, 1);
      st.played = true;
      st.lands++;
      st.avail++;
    }
    function canPay(cost) { return st.avail >= cost; }
    function pay(c) { remove(hand, c); st.avail -= mvOf(c); }

    function tryCommander() {
      if (st.cmdr === null && canPay(commander)) {
        st.avail -= commander;
        st.spent += commander;
        st.cmdr = st.t;
        return true;
      }
      return false;
    }
    function tryRamp() {
      for (var i = 0; i < RAMP.length; i++) {
        var k = RAMP[i], c = card(k, COST[k]);
        if (hand.indexOf(c) >= 0 && canPay(COST[k])) {
          pay(c);
          st.other += COST[k];
          if (k === SOL) { st.rocks += 2; st.avail += 2; }
          else if (k === ROCK) { st.rocks += 1; st.avail += 1; }
          else if (k === DORK) { st.dorksNew += 1; }
          else {
            if (fetchLand()) st.lands += 1;            // enters tapped
            if (k === CULT && fetchLand()) { hand.push(LAND_CARD); landDrop(); }
          }
          return true;
        }
      }
      return false;
    }
    function tryEngine() {
      var c = card(ENGINE, COST[ENGINE]);
      if (hand.indexOf(c) >= 0 && canPay(COST[ENGINE])) {
        pay(c); st.other += COST[ENGINE]; st.enginesNew++;
        return true;
      }
      return false;
    }
    function castableSpells() {
      return hand.filter(function (c) {
        var k = kindOf(c);
        return (k === SPELL || k === VALUE) && canPay(mvOf(c));
      });
    }
    function tryDrawSpell() {
      var best = null;
      for (var i = 0; i < hand.length; i++) {
        var c = hand[i], k = kindOf(c);
        if (DRAW_SPELLS.indexOf(k) < 0 || !canPay(mvOf(c))) continue;
        // max by (cards drawn, -cost), first one wins ties
        if (best === null || CARDS[k] > CARDS[kindOf(best)] ||
            (CARDS[k] === CARDS[kindOf(best)] && mvOf(c) < mvOf(best))) best = c;
      }
      if (best === null) return false;
      pay(best);
      st.other += mvOf(best);
      draw(CARDS[kindOf(best)]);
      landDrop();
      return true;
    }
    function trySpell() {
      var fits = castableSpells();
      if (!fits.length) return false;
      var best = fits[0];
      for (var i = 1; i < fits.length; i++) {
        var c = fits[i];
        // max by (cost, is value creature)
        if (mvOf(c) > mvOf(best) ||
            (mvOf(c) === mvOf(best) && kindOf(c) === VALUE && kindOf(best) !== VALUE)) best = c;
      }
      if (fit === "best" && fits.length > 1 && mvOf(best) < st.avail) {
        best = bestFirst(sortedBy(fits, function (c) { return [-mvOf(c), kindOf(c) !== VALUE]; }), st.avail);
      }
      pay(best);
      st.spent += mvOf(best);
      st.cast++;
      if (kindOf(best) === VALUE) { draw(1); landDrop(); }
      return true;
    }
    function needCards() { return !st.played || !castableSpells().length; }

    for (var t = 1; t <= turns; t++) {
      st.t = t;
      st.dorksReady += st.dorksNew;
      st.engines += st.enginesNew;
      st.dorksNew = st.enginesNew = 0;
      st.played = false;
      draw(1 + st.engines);
      st.avail = st.lands + st.rocks + st.dorksReady;
      var before = st.spent + st.other;
      var early = t <= RAMP_FIRST_UNTIL;

      landDrop();
      var manaNow = st.lands + st.rocks + st.dorksReady;
      for (;;) {
        if (tryCommander()) continue;
        if (early && (tryRamp() || tryEngine())) continue;
        if (needCards() && tryDrawSpell()) continue;
        if (trySpell()) continue;
        if (tryDrawSpell()) continue;
        if ((!early && tryRamp()) || tryEngine()) continue;
        break;
      }

      if (!st.played) st.missed++;
      out.idle.push(st.spent + st.other === before && t >= 2);
      var dead = 0, nonland = 0, i;
      for (i = 0; i < hand.length; i++) {
        var k = kindOf(hand[i]);
        if ((k === SPELL || k === VALUE) && mvOf(hand[i]) > manaNow + 1) dead++;
        if (k !== LAND) nonland++;
      }
      out.dead.push(dead);
      st.wasted += st.avail;
      out.empty.push(nonland === 0);
      while (hand.length > HAND_LIMIT) {
        if (count(hand, LANDS) > 2) {
          remove(hand, LAND_CARD);
        } else {
          var nl = hand.filter(function (c) { return kindOf(c) !== LAND; });
          remove(hand, nl.length ? firstMax(nl) : LAND_CARD);
        }
        st.discards++;
      }
      nonland = 0;
      for (i = 0; i < hand.length; i++) if (kindOf(hand[i]) !== LAND) nonland++;
      out.lands.push(st.lands);
      out.mana.push(manaNow);
      out.spent.push(st.spent);
      out.wasted.push(st.wasted);
      out.drawn.push(st.drawn);
      out.gas.push(nonland);
      out.discards.push(st.discards);
      out.missed.push(st.missed);
      out.cast.push(st.cast);
    }
    out.cmdrTurn = st.cmdr || turns + 1;
    return out;
  }

  // ------------------------------------- MDFCs, Moxes and rituals (no colors)
  // The rest of curve.py's play(): MDFCs (bonus video 3), Moxes and rituals
  // (bonus video 2), with tapped lands, fetchlands and both casting rules. The
  // shorter play() above is the same thing for decks without any of these.

  var ALL_LANDS = [LAND, TAPLAND_K, FETCH_K], MDFCS = [MDFC, MDFC_T];
  var MOXES = [MOX, CHROME, DIAMOND, AMBER], RITUALS = [PETAL, RITUAL, SONG];
  var FAST = MOXES.concat(RITUALS);      // also the order they sit in the deck
  var FAST_NAMES = FAST.map(function (k) { return NAMES[k]; });
  var RITUAL_MANA = {}; RITUAL_MANA[PETAL] = 1; RITUAL_MANA[RITUAL] = 3; RITUAL_MANA[SONG] = 5;
  var MDFC_LAND_UNTIL = 6, CHROME_UNTIL = 4, DIAMOND_SPARE = 1, EXTRAS_SEED = 1000003;
  var TAPLAND_CARD = card(TAPLAND_K, 0), FETCH_CARD = card(FETCH_K, 0);
  function among(c, kinds) { return kinds.indexOf(kindOf(c)) >= 0; }

  // The land you'd rather lose: tapped first, then a basic, then a fetch.
  function spareLand(hand) {
    var order = [TAPLAND_CARD, LAND_CARD, FETCH_CARD];
    for (var i = 0; i < order.length; i++) if (hand.indexOf(order[i]) >= 0) return order[i];
    return null;
  }

  function fullBottom(hand, k) {
    hand = hand.slice();
    for (var n = 0; n < k; n++) {
      var pick;
      if (count(hand, ALL_LANDS) > 4) pick = spareLand(hand);
      else {
        var spells = hand.filter(function (c) { return kindOf(c) === SPELL; });
        var others = hand.filter(function (c) { return !among(c, ALL_LANDS); });
        pick = spells.length ? firstMax(spells) : others.length ? firstMax(others) : spareLand(hand);
      }
      remove(hand, pick);
    }
    return hand;
  }

  // websim.py's mulligan: when you decide to keep, an MDFC is a land and a Mox
  // is a 2-mana rock.
  function fullMulligan(deck, rng, mulls) {
    for (;;) {
      var lib = deck.slice();
      rng.shuffle(lib);
      var hand = lib.slice(0, 7);
      lib = lib.slice(7);
      var toBottom = Math.max(0, mulls - 1);
      var seen = hand.map(function (c) {
        return among(c, ALL_LANDS) || among(c, MDFCS) ? LAND_CARD : among(c, MOXES) ? card(ROCK, COST[ROCK]) : c;
      });
      if (toBottom >= 4 || keepRule(seen, mulls, toBottom)) {
        var kept = fullBottom(hand, toBottom), rest = hand.slice();
        kept.forEach(function (c) { remove(rest, c); });
        return { hand: kept, lib: lib.concat(rest), mulls: mulls };
      }
      mulls++;
    }
  }

  function fullPlay(hand, lib, commander, turns, searchRng, fit) {
    hand = hand.slice();
    lib = lib.slice();
    var st = { pos: 0, lands: 0, rocks: 0, dorksReady: 0, dorksNew: 0, engines: 0, enginesNew: 0,
               cmdr: null, spent: 0, other: 0, wasted: 0, drawn: 0, discards: 0, missed: 0,
               played: false, avail: 0, t: 0, cast: 0, tapped: 0, amber: 0, manaNow: 0,
               mdfcLand: 0, mdfcSpell: 0, moxPlayed: 0, ritualsCast: 0 };
    var out = { lands: [], mana: [], spent: [], wasted: [], drawn: [], gas: [],
                discards: [], missed: [], empty: [], cast: [], idle: [], dead: [] };
    var fast = hand.concat(lib).some(function (c) { return among(c, FAST); });
    function holds(c) { return hand.indexOf(c) >= 0; }

    function draw(n) {
      for (var i = 0; i < n; i++) {
        if (st.pos < lib.length) { hand.push(lib[st.pos]); st.pos++; st.drawn++; }
      }
    }
    function fetchLand() {
      var basics = [];
      for (var i = st.pos; i < lib.length; i++) if (lib[i] === LAND_CARD) basics.push(i);
      if (!basics.length) return false;
      lib.splice(searchRng.choice(basics), 1);
      return true;
    }
    // asked: null (the untapped land if you have one), LAND or TAPLAND_K.
    function landDrop(asked) {
      if (st.played) return;
      var kind = asked == null ? (holds(LAND_CARD) || holds(FETCH_CARD) ? LAND : TAPLAND_K) : asked;
      if (kind === LAND && holds(FETCH_CARD)) kind = FETCH_K;     // untapped too, and thins
      if (!holds(card(kind, 0))) { mdfcDrop(asked === TAPLAND_K); return; }
      remove(hand, card(kind, 0));
      st.played = true;
      if (kind === FETCH_K && !fetchLand()) return;               // no basic left to find
      st.lands++;
      if (kind === TAPLAND_K) st.tapped++; else st.avail++;
    }
    // No other land to play: an MDFC, if you still want lands.
    function mdfcDrop(tappedOnly) {
      if (st.lands >= MDFC_LAND_UNTIL) return;
      var best = null;
      hand.forEach(function (c) {
        if (kindOf(c) !== MDFC_T && (tappedOnly || kindOf(c) !== MDFC)) return;
        if (best === null || mvOf(c) > mvOf(best) ||
            (mvOf(c) === mvOf(best) && kindOf(c) === MDFC && kindOf(best) !== MDFC)) best = c;
      });
      if (best === null) return;
      remove(hand, best);
      st.played = true;
      st.lands++;
      st.mdfcLand++;
      if (kindOf(best) === MDFC) st.avail++; else st.tapped++;
    }
    function pay(c) { remove(hand, c); st.avail -= mvOf(c); }

    function tryCommander() {
      if (st.cmdr !== null || st.avail < commander) return false;
      st.avail -= commander;
      st.spent += commander;
      st.cmdr = st.t;
      st.avail += st.amber;                                       // Mox Amber wakes up
      return true;
    }
    function tryMox() {
      var order = [MOX, AMBER, DIAMOND, CHROME];
      for (var i = 0; i < order.length; i++) {
        var k = order[i], c = card(k, 0);
        if (!holds(c)) continue;
        if (k === AMBER) {
          st.amber++;
          if (st.cmdr !== null) st.avail++;
        } else {
          if (k === DIAMOND) {
            if (count(hand, ALL_LANDS) < Math.max(1, DIAMOND_SPARE + (st.played ? 0 : 1))) continue;
            remove(hand, spareLand(hand));
          } else if (k === CHROME) {
            // Exile a spell if you have one, or else draw or green ramp.
            if (st.t > CHROME_UNTIL) continue;
            var pitch = hand.filter(function (x) { return kindOf(x) === SPELL; });
            if (!pitch.length) pitch = hand.filter(function (x) { return among(x, DRAWS.concat([DORK, GROWTH, CULT])); });
            if (!pitch.length) continue;
            remove(hand, firstMax(pitch));
          }
          st.rocks++;
          st.avail++;
        }
        remove(hand, c);
        st.moxPlayed++;
        return true;
      }
      return false;
    }
    // The fewest rituals from your hand, cheapest first, that get you to a
    // point where enough(mana, mana gained) is true.
    function ritualChain(enough) {
      var have = sortedBy(hand.filter(function (c) { return among(c, RITUALS); }), function (c) { return [mvOf(c)]; });
      for (var n = 1; n <= have.length; n++) {
        for (var start = 0; start + n <= have.length; start++) {
          var a = st.avail, chain = have.slice(start, start + n);
          var ok = chain.every(function (c) {
            if (a < mvOf(c)) return false;
            a += RITUAL_MANA[kindOf(c)] - mvOf(c);
            return true;
          });
          if (ok && enough(a, a - st.avail)) return chain;
        }
      }
      return [];
    }
    function castRituals(chain) {
      chain.forEach(function (c) {
        pay(c);
        st.avail += RITUAL_MANA[kindOf(c)];
        st.other += mvOf(c);
        st.ritualsCast++;
      });
    }
    function tryRitualCommander() {
      if (st.cmdr !== null) return false;
      var chain = ritualChain(function (a) { return a >= commander; });
      if (!chain.length) return false;
      if (holds(card(SOL, COST[SOL])) && st.avail >= 1) return false;   // Sol Ring first, it may be enough
      castRituals(chain);
      return tryCommander();
    }
    // Mana spent if you keep casting the biggest spell that fits.
    function spellsFor(mana) {
      var left = mana;
      hand.filter(function (c) { return kindOf(c) === SPELL || kindOf(c) === VALUE; }).map(mvOf)
        .sort(function (a, b) { return b - a; }).forEach(function (mv) { if (mv <= left) left -= mv; });
      return mana - left;
    }
    function tryRitualSpell() {
      if (st.cmdr === null) return false;
      var now = spellsFor(st.avail);
      var chain = ritualChain(function (a, gain) { return spellsFor(a) - now >= gain; });
      if (!chain.length) return false;
      castRituals(chain);
      while (trySpell()) { /* spend it */ }
      return true;
    }
    function tryRamp() {
      for (var i = 0; i < RAMP.length; i++) {
        var k = RAMP[i], c = card(k, COST[k]);
        if (!holds(c) || st.avail < COST[k]) continue;
        pay(c);
        st.other += COST[k];
        if (k === SOL) { st.rocks += 2; st.avail += 2; }
        else if (k === ROCK) { st.rocks++; st.avail++; }
        else if (k === DORK) st.dorksNew++;
        else {
          if (fetchLand()) st.lands++;                            // enters tapped
          if (k === CULT && fetchLand()) { hand.push(LAND_CARD); landDrop(); }
        }
        return true;
      }
      return false;
    }
    function tryEngine() {
      var c = card(ENGINE, COST[ENGINE]);
      if (!holds(c) || st.avail < COST[ENGINE]) return false;
      pay(c); st.other += COST[ENGINE]; st.enginesNew++;
      return true;
    }
    function castable() {
      var fits = hand.filter(function (c) { return (kindOf(c) === SPELL || kindOf(c) === VALUE) && mvOf(c) <= st.avail; });
      // An MDFC is a spell once your lands reach six without it.
      if (count(hand, MDFCS) && st.lands + count(hand, ALL_LANDS) >= MDFC_LAND_UNTIL) {
        fits = fits.concat(hand.filter(function (c) { return among(c, MDFCS) && mvOf(c) <= st.avail; }));
      }
      return fits;
    }
    function tryDrawSpell() {
      var fits = hand.filter(function (c) { return among(c, DRAW_SPELLS) && mvOf(c) <= st.avail; });
      if (!fits.length) return false;
      var c = maxBy(fits, function (c) { return [CARDS[kindOf(c)], -mvOf(c)]; });
      pay(c); st.other += mvOf(c); draw(CARDS[kindOf(c)]); landDrop();
      return true;
    }
    function trySpell() {
      var fits = castable();
      if (!fits.length) return false;
      fits = sortedBy(fits, function (c) { return [-mvOf(c), kindOf(c) !== VALUE]; });
      var c = fits[0];
      if (fit === "best" && fits.length > 1 && mvOf(c) < st.avail) c = bestFirst(fits, st.avail);
      pay(c); st.spent += mvOf(c); st.cast++;
      if (among(c, MDFCS)) st.mdfcSpell++;
      if (kindOf(c) === VALUE) { draw(1); landDrop(); }
      return true;
    }
    function needCards() { return !st.played || !castable().length; }

    var early;
    function runTurn(kind) {
      landDrop(kind);
      st.manaNow = st.lands - st.tapped + st.rocks + st.dorksReady + (st.cmdr !== null ? st.amber : 0);
      for (;;) {
        if (fast && tryMox()) continue;
        if (tryCommander()) continue;
        if (fast && tryRitualCommander()) continue;
        if (early && (tryRamp() || tryEngine())) continue;
        if (needCards() && tryDrawSpell()) continue;
        if (fast && tryRitualSpell()) continue;
        if (trySpell()) continue;
        if (tryDrawSpell()) continue;
        if ((!early && tryRamp()) || tryEngine()) continue;
        break;
      }
      return st.spent + st.other;
    }

    for (var t = 1; t <= turns; t++) {
      st.t = t;
      st.dorksReady += st.dorksNew;
      st.engines += st.enginesNew;
      st.dorksNew = st.enginesNew = 0;
      st.played = false;
      draw(1 + st.engines);
      st.avail = st.lands + st.rocks + st.dorksReady + (st.cmdr !== null ? st.amber : 0);
      var before = st.spent + st.other;
      early = t <= RAMP_FIRST_UNTIL;
      var tapOption = holds(TAPLAND_CARD) || (st.lands < MDFC_LAND_UNTIL && count(hand, [MDFC_T]) > 0);
      if (!(tapOption && (holds(LAND_CARD) || holds(FETCH_CARD)))) {
        runTurn(null);
      } else {
        // Smart: try the untapped land, then the tapped one, and keep the
        // tapped one unless it costs you mana this turn.
        var snap = [hand.slice(), lib.slice(), Object.assign({}, st)];
        var restore = function () { hand = snap[0].slice(); lib = snap[1].slice(); st = Object.assign({}, snap[2]); };
        var gotUntapped = runTurn(LAND);
        restore();
        if (runTurn(TAPLAND_K) < gotUntapped) { restore(); runTurn(LAND); }
      }
      if (!st.played) st.missed++;
      var manaNow = st.manaNow;
      st.tapped = 0;
      out.idle.push(st.spent + st.other === before && t >= 2);
      out.dead.push(hand.filter(function (c) {
        return (kindOf(c) === SPELL || kindOf(c) === VALUE) && mvOf(c) > manaNow + 1;
      }).length);
      st.wasted += st.avail;
      out.empty.push(hand.length === count(hand, ALL_LANDS));
      while (hand.length > HAND_LIMIT) {
        var nl = count(hand, ALL_LANDS) > 2 ? [] : hand.filter(function (c) { return !among(c, ALL_LANDS); });
        remove(hand, nl.length ? firstMax(nl) : spareLand(hand));
        st.discards++;
      }
      out.lands.push(st.lands);
      out.mana.push(manaNow);
      out.spent.push(st.spent);
      out.wasted.push(st.wasted);
      out.drawn.push(st.drawn);
      out.gas.push(hand.length - count(hand, ALL_LANDS));
      out.discards.push(st.discards);
      out.missed.push(st.missed);
      out.cast.push(st.cast);
    }
    out.cmdrTurn = st.cmdr || turns + 1;
    out.mdfcLand = st.mdfcLand; out.mdfcSpell = st.mdfcSpell;
    out.moxPlayed = st.moxPlayed; out.ritualsCast = st.ritualsCast;
    return out;
  }

  // websim.py's tally with add_extras.
  function fullGame(tally, r, mulls) {
    tally.game(r, mulls);
    tally.add("mdfc_land", r.mdfcLand);
    tally.add("mdfc_spell", r.mdfcSpell);
    tally.add("mox_played", r.moxPlayed);
    tally.add("rituals_cast", r.ritualsCast);
  }

  // What a deck is made of, from the page's or websim.py's options: ramp and
  // draw mixes, MDFCs, and Moxes and rituals ({chrome: 1, ritual: 2}).
  function deckParts(o) {
    var fast = [];
    FAST.forEach(function (k) { if (o.fast && o.fast[NAMES[k]]) fast.push([k, o.fast[NAMES[k]]]); });
    var n = fast.reduce(function (a, p) { return a + p[1]; }, 0);
    var mdfcs = o.mdfcs || 0;
    return { lands: o.lands, ramp: rampMix(o.ramp), draw: drawMix(o.draw), fast: fast, nFast: n, mdfcs: mdfcs,
             mdfcMv: o.mdfcMv || 3, mdfcKind: o.mdfcUntapped ? MDFC : MDFC_T, extras: mdfcs + n > 0,
             room: 99 - o.lands - o.ramp - o.draw - mdfcs - n };
  }
  function curveOf(o, p) {
    if (o.byCost) return byCostCurve(o.byCost, p.room);
    return o.avg == null ? null : curveFor(o.avg, p.lands, p.ramp.concat(p.fast), p.draw, p.mdfcs, p.mdfcMv);
  }
  // websim.py's plain_deck. The Moxes and rituals sit right behind the lands.
  function fullDeck(o, tapped, fetches) {
    var p = deckParts(o);
    return buildDeck(p.lands, p.ramp, p.draw, curveOf(o, p), tapped, fetches, p);
  }

  // ------------------------------------------------------------- the tally
  // Same keys as curve.py's Tally, plus a few extras for the web page
  // (per-turn mana and lands, commander turn spread).

  function Tally(turns, cmdrTurn) {
    this.turns = turns;
    this.cmdrTurn = cmdrTurn;
    this.n = 0;
    this.s = {};
    this.cmdrHist = new Array(turns + 2).fill(0);
    this.mana = new Array(turns).fill(0);
    this.lands = new Array(turns).fill(0);
    this.colorsHist = new Array(turns).fill(0);
  }
  Tally.prototype.add = function (k, v) { this.s[k] = (this.s[k] || 0) + Number(v); };
  Tally.prototype.game = function (r, mulls) {
    this.n++;
    var a = this.add.bind(this), T, t;
    a("cmdr_turn", r.cmdrTurn);
    a("cmdr_on_time", r.cmdrTurn <= this.cmdrTurn);
    a("mulls", mulls);
    a("stuck_t4", r.lands[3] <= 2);
    a("missed_t1_t6", r.missed[5]);
    a("no_spell_t1_t4", r.cast[3] === 0);
    a("cast_t1_t4", r.cast[3]);
    // five-lands/fivelands.py's extras (FloodTally)
    a("cmdr_by_t4", r.cmdrTurn <= 4);
    a("cmdr_by_t5", r.cmdrTurn <= 5);
    var idle = 0;
    for (t = 1; t < 8; t++) idle += r.idle[t] ? 1 : 0;
    a("idle_t2_t8", idle);
    [3, 4, 5].forEach(function (T) { a("spent_t1_t" + T, r.spent[T - 1]); });
    [6, 8, 10, 12].forEach(function (T) {
      if (T <= this.turns) {
        a("spent_t1_t" + T, r.spent[T - 1]);
        a("wasted_t1_t" + T, r.wasted[T - 1]);
        a("discards_t1_t" + T, r.discards[T - 1]);
        a("drawn_t1_t" + T, r.drawn[T - 1]);
        a("cast_t1_t" + T, r.cast[T - 1]);
      }
    }, this);
    for (t = 0; t < this.turns; t++) {
      a("spent_t" + (t + 1), r.spent[t]);
      a("gas_t" + (t + 1), r.gas[t]);
      a("empty_t" + (t + 1), r.empty[t]);
      a("idle_t" + (t + 1), r.idle[t]);
      a("dead_t" + (t + 1), r.dead[t]);
      a("wasted_t" + (t + 1), r.wasted[t] - (t ? r.wasted[t - 1] : 0));
      this.mana[t] += r.mana[t];
      this.lands[t] += r.lands[t];
    }
    this.cmdrHist[r.cmdrTurn]++;
  };
  Tally.prototype.result = function () {
    var n = this.n, out = { games: n };
    for (var k in this.s) out[k] = this.s[k] / n;
    out.mana_by_turn = this.mana.map(function (v) { return v / n; });
    out.lands_by_turn = this.lands.map(function (v) { return v / n; });
    // cmdr_by_turn[t-1]: share of games with the commander out by turn t
    var acc = 0;
    out.cmdr_by_turn = [];
    for (var t = 1; t <= this.turns; t++) { acc += this.cmdrHist[t]; out.cmdr_by_turn.push(acc / n); }
    out.cmdr_turn_share = this.cmdrHist.slice(1).map(function (v) { return v / n; });
    out.colors_by_turn = this.colorsHist.map(function (v) { return v / n; });
    return out;
  };

  // ------------------------------------------------------------- deck test
  // web/websim.py's deck_test. opts: lands, ramp, draw, commander, games,
  // seed, turns, avg (null = the typical curve), tapped, fetches, colors
  // ("" = no colors, or like "GU"), duals (lands that make every color),
  // twoColor (lands that make two), pips, byCost (eight numbers, spells that
  // cost 1 to 8+, instead of avg), fit ("biggest" or "best", default best with
  // byCost), colorless (lands), mdfcs, mdfcMv, mdfcUntapped, fast ({chrome: 1,
  // ritual: 2}). MDFCs, Moxes and rituals need colors off. onProgress(done, games) now and then.

  var SEARCH_SEED = { biggest: 7919, best: 1000 };

  function byCostCurve(byCost, slots) {
    var sum = 0, curve = {};
    byCost.forEach(function (n, i) { sum += n; if (n) curve[i + 1] = n; });
    if (byCost.length !== 8 || Math.min.apply(null, byCost) < 0 || sum !== slots) {
      throw new Error("the curve needs eight numbers that add up to " + slots);
    }
    return curve;
  }

  function deckTest(opts, onProgress) {
    var lands = opts.lands, commander = opts.commander;
    var games = opts.games || 20000, turns = opts.turns || TURNS;
    var tapped = opts.tapped || 0, fetches = opts.fetches || 0;
    var colors = opts.colors || "", duals = opts.duals || 0, twoColor = opts.twoColor || 0;
    var pips = opts.pips || "normal", byCost = opts.byCost || null;
    var fit = opts.fit || (byCost ? "best" : "biggest");
    var p = deckParts(opts), ramp = p.ramp, draw = p.draw, colorless = opts.colorless || 0;
    if (colors && p.extras) throw new Error("MDFCs, Moxes and rituals only work with colors off");
    var avg = opts.avg == null ? null : opts.avg;
    var seed = opts.seed == null ? 1 : opts.seed;
    var rng = new PyRandom(seed);
    var search = new PyRandom(seed + (p.extras && fit === "biggest" ? EXTRAS_SEED : SEARCH_SEED[fit]));
    var curve = curveOf(opts, p);
    var tally = new Tally(turns, commander), deck, m;
    if (colors) {
      deck = buildDeck(lands, ramp, draw, curve);
      var twoTapped = colors.length > 1 ? Math.min(tapped, twoColor) : 0;
      var cdeck = colorDeck(deck, colors, { tower: duals, duals: twoColor - twoTapped, tappedDuals: twoTapped,
                                            moreTapped: tapped - twoTapped, fetches: fetches, pips: pips, colorless: colorless });
      while (tally.n < games) {
        m = colorMulligan(cdeck, rng, 0);
        colorGame(tally, colorPlay(m.hand, m.lib, commander, colors, colors, turns, search, fit), m.mulls);
        if (onProgress && tally.n % 1000 === 0) onProgress(tally.n, games);
      }
    } else if (p.extras) {
      deck = fullDeck(opts, tapped, fetches);
      while (tally.n < games) {
        m = fullMulligan(deck, rng, 0);
        fullGame(tally, fullPlay(m.hand, m.lib, commander, turns, search, fit), m.mulls);
        if (onProgress && tally.n % 1000 === 0) onProgress(tally.n, games);
      }
    } else if (tapped || fetches) {
      // curve.py's tapped lands and fetchlands, played by the color engine
      // with no colors (the same games: missing-color/check_same.py).
      deck = buildDeck(lands, ramp, draw, curve, tapped, fetches);
      var pdeck = plainDeck(deck);
      while (tally.n < games) {
        m = colorMulligan(pdeck, rng, 0);
        tally.game(colorPlay(m.hand, m.lib, commander, "", "*", turns, search, fit), m.mulls);
        if (onProgress && tally.n % 1000 === 0) onProgress(tally.n, games);
      }
    } else {
      deck = buildDeck(lands, ramp, draw, curve);
      while (tally.n < games) {
        m = mulligan(deck, rng);
        tally.game(play(m.hand, m.lib, commander, turns, search, fit), m.mulls);
        if (onProgress && tally.n % 2000 === 0) onProgress(tally.n, games);
      }
    }
    var r = tally.result();
    r.lands = lands; r.commander = commander; r.turns = turns;
    r.tapped = tapped; r.fetches = fetches; r.colors = colors; r.duals = colors ? duals : 0;
    r.colorless = colors ? colorless : 0; r.mdfcs = p.mdfcs; r.mdfc_mv = p.mdfcMv;
    r.mdfc_untapped = p.mdfcKind === MDFC; r.fast = p.nFast ? opts.fast : null;
    r.two_color = colors ? twoColor : 0; r.pips = pips; r.fit = fit;
    r.avg = Math.round(avgMv(deck) * 1000) / 1000;
    r.target = avg;
    var parts = [];
    for (var mv = 1; mv <= 8; mv++) {
      parts.push(mv + ":" + deck.filter(function (c) { return c === card(SPELL, mv); }).length);
    }
    r.curve = parts.join(" ");
    r.ramp = opts.ramp;
    draw.forEach(function (p) { r[NAMES[p[0]]] = p[1]; });
    r.draw = opts.draw;
    r.ramp_mix = {};
    ramp.forEach(function (p) { r.ramp_mix[NAMES[p[0]]] = p[1]; });
    return r;
  }

  // ============================================================ colors
  // missing-color/colorsim.py: real colored mana, plus tapped lands and
  // fetchlands. Cards are interned objects {k: kind, mv, c: colors}, so the
  // same (kind, mana value, colors) is always the same object and === works
  // like Python's tuple equality.

  var C_LAND = "land", C_TAP = "tapland", C_FETCH = "fetch";
  var KIND_NAME = {};
  KIND_NAME[SPELL] = "spell"; KIND_NAME[SOL] = "sol"; KIND_NAME[ROCK] = "rock"; KIND_NAME[DORK] = "dork";
  KIND_NAME[GROWTH] = "growth"; KIND_NAME[CULT] = "cultivate"; KIND_NAME[CANTRIP] = "cantrip";
  KIND_NAME[DRAW2] = "draw2"; KIND_NAME[DRAW3] = "draw3"; KIND_NAME[ENGINE] = "engine"; KIND_NAME[VALUE] = "value";
  var C_COST = { sol: 1, dork: 1, rock: 2, growth: 2, cultivate: 3, cantrip: 1, draw2: 2, draw3: 4, engine: 3, value: 2 };
  var C_CARDS = { cantrip: 1, draw2: 2, draw3: 3, value: 1 };
  var C_RAMP = ["sol", "dork", "rock", "growth", "cultivate"];
  var C_DRAW_SPELLS = ["cantrip", "draw2", "draw3"];
  var FIX_RAMP = ["rock", "growth", "cultivate"];
  var C_CHEAP_HELP = C_RAMP.concat(["cantrip", "draw2", "value"]);

  var interned = {};
  function cc(k, mv, colors) {
    var key = k + "|" + mv + "|" + colors;
    return interned[key] || (interned[key] = { k: k, mv: mv, c: colors });
  }
  function isLand(c) { return c.k === C_LAND || c.k === C_TAP || c.k === C_FETCH; }

  // Python's round(): halves go to the even number.
  function pyRound(x) {
    var f = Math.floor(x), d = x - f;
    if (d > 0.5) return f + 1;
    if (d < 0.5) return f;
    return f % 2 === 0 ? f : f + 1;
  }

  // Compare score arrays the way Python compares tuples (booleans are 0/1).
  function cmp(a, b) {
    for (var i = 0; i < a.length; i++) {
      var x = +a[i], y = +b[i];
      if (x !== y) return x < y ? -1 : 1;
    }
    return 0;
  }
  // Python's max(seq, key=...) and min(): the first of the best.
  function maxBy(seq, key) {
    var best = seq[0], bk = key(best);
    for (var i = 1; i < seq.length; i++) {
      var k = key(seq[i]);
      if (cmp(k, bk) > 0) { best = seq[i]; bk = k; }
    }
    return best;
  }
  function minBy(seq, key) {
    var best = seq[0], bk = key(best);
    for (var i = 1; i < seq.length; i++) {
      var k = key(seq[i]);
      if (cmp(k, bk) < 0) { best = seq[i]; bk = k; }
    }
    return best;
  }
  // Python's sorted(seq, key=...): stable.
  function sortedBy(seq, key) {
    return seq.map(function (x, i) { return [key(x), i, x]; })
      .sort(function (a, b) { return cmp(a[0], b[0]) || a[1] - b[1]; })
      .map(function (t) { return t[2]; });
  }
  function has(s, ch) { return s.indexOf(ch) >= 0; }
  function allIn(pips, set) {
    for (var i = 0; i < pips.length; i++) if (!set[pips[i]]) return false;
    return true;
  }

  // colorsim.pair_order: every pair of your colors, ordered so that the first
  // k pairs give each color as even a share as they can.
  function pairOrder(colors) {
    var pairs = [], out = [], count = {}, i, j;
    for (i = 0; i < colors.length; i++) {
      count[colors[i]] = 0;
      for (j = i + 1; j < colors.length; j++) pairs.push(colors[i] + colors[j]);
    }
    while (pairs.length) {
      var best = minBy(pairs, function (p) {
        return [Math.max(count[p[0]], count[p[1]]) + 1, count[p[0]] + count[p[1]], pairs.indexOf(p)];
      });
      remove(pairs, best);
      out.push(best);
      count[best[0]]++; count[best[1]]++;
    }
    return out;
  }

  // colorsim.even_split: k basics, topping up the colors that have fewest.
  function evenSplit(k, colors, weight) {
    var have = Object.assign({}, weight), out = [], cols = colors.split("");
    for (var i = 0; i < k; i++) {
      var c = minBy(cols, function (c) { return [have[c], colors.indexOf(c)]; });
      have[c]++;
      out.push(c);
    }
    return out;
  }

  function zeroCount(colors) {
    var have = {};
    colors.split("").forEach(function (c) { have[c] = 0; });
    return have;
  }
  // The first k two-color duals (after skipping some), counted into have.
  function dealPairs(k, skip, colors, have) {
    var order = pairOrder(colors), out = [];
    for (var i = 0; i < k; i++) {
      var p = order[(skip + i) % order.length];
      out.push(p);
      if (p !== colors) { have[p[0]]++; have[p[1]]++; }
    }
    return out;
  }
  function countLands(deck) {
    return deck.filter(function (c) { return kindOf(c) === LAND; }).length;
  }
  // The deck's nonland cards with their colors (labels: one per spell).
  function addNonlands(out, deck, labels, rampColor, drawColor) {
    var j = 0;
    deck.forEach(function (c) { if (kindOf(c) === SPELL) out.push(cc("spell", mvOf(c), labels[j++])); });
    deck.forEach(function (c) {
      var k = kindOf(c), name = KIND_NAME[k];
      if (k === SOL || k === ROCK) out.push(cc(name, mvOf(c), ""));
      else if (k === DORK || k === GROWTH || k === CULT) out.push(cc(name, mvOf(c), rampColor));
      else if (DRAWS.indexOf(k) >= 0) out.push(cc(name, mvOf(c), drawColor));
    });
    if (out.length !== deck.length) throw new Error("lost a card");
    return out;
  }

  // missing-color/colorsim.py's color_deck, for the hand test. duals make
  // every color, pairs make two, colorless ones make none.
  function handColorDeck(deck, colors, duals, pairs, colorless) {
    var n = colors.length, gold = 0.1, dbl = 0.25, i;
    var rng = new PyRandom(0);
    function dealOut(k) {
      // split evenly, largest remainder first (all equal: in color order)
      var out = [], each = Math.floor(k / n), left = k - each * n;
      for (var c = 0; c < n; c++) for (var g = 0; g < each + (c < left ? 1 : 0); g++) out.push(colors[c]);
      return out;
    }
    var nLands = countLands(deck);
    if (duals + pairs + colorless > nLands) throw new Error("more duals and colorless lands than lands");
    var out = [], basics;
    for (i = 0; i < duals; i++) out.push(cc(C_LAND, 0, colors));
    if (pairs) {
      // Unlike colorDeck, a two-color deck's pairs count here too (it makes no difference).
      var have = zeroCount(colors);
      dealPairs(pairs, 0, colors, have).forEach(function (p) { out.push(cc(C_LAND, 0, p)); });
      basics = evenSplit(nLands - out.length - colorless, colors, have);
    } else basics = dealOut(nLands - duals - colorless);
    basics.forEach(function (col) { out.push(cc(C_LAND, 0, col)); });
    for (i = 0; i < colorless; i++) out.push(cc(C_LAND, 0, ""));
    var spells = deck.filter(function (c) { return kindOf(c) === SPELL; });
    var ngold = n > 1 ? pyRound(gold * spells.length) : 0;
    var labels = [];
    for (i = 0; i < ngold; i++) labels.push(colors);
    labels = labels.concat(dealOut(spells.length - ngold));
    rng.shuffle(labels);
    var singles = [];
    spells.forEach(function (c, j) { if (labels[j].length === 1 && mvOf(c) >= 3) singles.push(j); });
    rng.sample(singles, pyRound(dbl * singles.length)).forEach(function (j) { labels[j] = labels[j] + labels[j]; });
    return addNonlands(out, deck, labels, colors[0], colors[n - 1]);
  }

  // colors/fixing.py's color_deck, for the deck test. o: tower (lands that
  // make every color), duals and tappedDuals (two colors), pips, fetches,
  // moreTapped (tower lands first, then basics), colorless (lands that make
  // only colorless mana).
  var PIPS = ["single", "normal", "CC", "CCC"];
  function colorDeck(deck, colors, o) {
    var n = colors.length, rng = new PyRandom(0), i, out = [];
    if (PIPS.indexOf(o.pips) < 0) throw new Error("pips must be one of " + PIPS.join(", "));
    var tower = n > 1 ? o.tower : 0, duals = n > 1 ? o.duals : 0, tappedDuals = n > 1 ? o.tappedDuals : 0;
    var nLands = countLands(deck);
    if (tower + duals + tappedDuals + o.fetches + o.colorless > nLands) throw new Error("more fixing lands than lands");
    var have = zeroCount(colors);
    for (i = 0; i < tower; i++) out.push(cc(C_LAND, 0, colors));
    if (n > 1) {
      dealPairs(duals, 0, colors, have).forEach(function (p) { out.push(cc(C_LAND, 0, p)); });
      dealPairs(tappedDuals, duals, colors, have).forEach(function (p) { out.push(cc(C_TAP, 0, p)); });
    }
    var basics = evenSplit(nLands - out.length - o.fetches - o.colorless, colors, have);
    if (o.moreTapped > tower + basics.length) throw new Error("more tapped lands than lands that can be tapped");
    basics.forEach(function (col) { out.push(cc(C_LAND, 0, col)); });
    var spots = [];
    for (i = 0; i < tower; i++) spots.push(i);
    for (i = 0; i < basics.length; i++) spots.push(out.length - 1 - i);
    spots.slice(0, o.moreTapped).forEach(function (j) { out[j] = cc(C_TAP, 0, out[j].c); });
    for (i = 0; i < o.fetches; i++) out.push(cc(C_FETCH, 0, ""));
    for (i = 0; i < o.colorless; i++) out.push(cc(C_LAND, 0, ""));

    var spells = deck.filter(function (c) { return kindOf(c) === SPELL; });
    var ngold = n > 1 ? pyRound(0.1 * spells.length) : 0, labels = [];
    for (i = 0; i < ngold; i++) {
      labels.push(rng.sample(colors.split(""), 2)
        .sort(function (a, b) { return colors.indexOf(a) - colors.indexOf(b); }).join(""));
    }
    for (i = 0; i < spells.length - ngold; i++) labels.push(colors[i % n]);
    rng.shuffle(labels);
    function more(share, times, ok) {
      var idx = [];
      spells.forEach(function (c, j) { if (labels[j].length === 1 && ok(mvOf(c))) idx.push(j); });
      rng.sample(idx, pyRound(share * idx.length)).forEach(function (j) {
        labels[j] = new Array(times + 1).join(labels[j]);
      });
    }
    if (o.pips === "normal") more(0.25, 2, function (mv) { return mv >= 3; });
    else if (o.pips === "CC") more(0.5, 2, function (mv) { return mv >= 2; });
    else if (o.pips === "CCC") {
      more(0.5, 2, function (mv) { return mv === 2; });
      more(0.5, 3, function (mv) { return mv >= 3; });
    }
    // fixing.py's cap_pips: a two-color card that costs 1 needs one pip.
    spells.forEach(function (c, j) { labels[j] = labels[j].slice(0, mvOf(c)); });
    return addNonlands(out, deck, labels, has(colors, "G") ? "G" : colors[0],
                       has(colors, "U") ? "U" : colors[n - 1]);
  }

  // colorsim.plain_deck: no colors, the same games as curve.py.
  function plainDeck(deck) {
    return deck.map(function (c) {
      var k = kindOf(c);
      if (k === LAND) return cc(C_LAND, 0, "*");
      if (k === TAPLAND_K) return cc(C_TAP, 0, "*");
      if (k === FETCH_K) return cc(C_FETCH, 0, "");
      return cc(KIND_NAME[k], mvOf(c), "");
    });
  }

  // colorsim.pay_plan: which sources pay for the pips plus generic mana.
  // later: pips of spells you still want to cast this turn. Sources for those
  // stay untapped.
  function payPlan(pool, need, generic, later) {
    var ours = need.length;
    if (later) need += later;
    if (need.length + generic > pool.length) return null;
    var match = new Map(), i, j;            // pool index -> pip index
    if (need.length) {
      var have = {}, pips = need.split("");
      pips.forEach(function (col) {
        if (have[col] == null) have[col] = pool.filter(function (s) { return has(s, col); }).length;
      });
      var order = sortedBy(pips.map(function (_, i) { return i; }), function (i) { return [have[need[i]]]; });
      var cand = pips.map(function (p) {
        var js = [];
        for (var j = 0; j < pool.length; j++) if (has(pool[j], p)) js.push(j);
        return sortedBy(js, function (j) { return [pool[j].length]; });
      });
      var augment = function (i, seen) {
        var cs = cand[i];
        for (var x = 0; x < cs.length; x++) {
          var j = cs[x];
          if (seen.has(j)) continue;
          seen.add(j);
          if (!match.has(j) || augment(match.get(j), seen)) { match.set(j, i); return true; }
        }
        return false;
      };
      for (var o = 0; o < order.length; o++) if (!augment(order[o], new Set())) return null;
    }
    var rest = [];
    for (j = 0; j < pool.length; j++) if (!match.has(j)) rest.push(j);
    if (rest.length < generic) return null;
    if (generic) {
      var count = {};
      rest.forEach(function (j) {
        for (var x = 0; x < pool[j].length; x++) count[pool[j][x]] = (count[pool[j][x]] || 0) + 1;
      });
      rest = sortedBy(rest, function (j) {
        var sum = 0;
        for (var x = 0; x < pool[j].length; x++) sum += count[pool[j][x]];
        return [pool[j].length, -sum];
      });
    }
    return Array.from(match.keys()).filter(function (j) { return match.get(j) < ours; }).concat(rest.slice(0, generic));
  }

  // colorsim.best_first: bestFirst with colors. Only combinations your
  // sources can pay for, pips and all, count. Returns [card, pips of the rest
  // of the combination].
  function colorBestFirst(fits, pool) {
    var mvs = fits.map(function (c) { return c.mv; }), sums = sumsFrom(mvs, pool.length);
    function find(i, left, need, generic) {
      for (var j = i; j < fits.length; j++) {
        var c = fits[j];
        if (j > i && c === fits[j - 1]) continue;      // same card, same answer
        if (c.mv > left || !sums[j + 1][left - c.mv]) continue;
        var n = need + c.c, g = generic + c.mv - c.c.length;
        if (c.mv === left) {
          if (payPlan(pool, n, g) !== null) return [c];
        } else {
          var more = find(j + 1, left - c.mv, n, g);
          if (more !== null) return [c].concat(more);
        }
      }
      return null;
    }
    for (var total = pool.length; total > 0; total--) {
      if (!sums[0][total]) continue;
      var combo = find(0, total, "", 0);
      if (combo !== null) return [combo[0], combo.slice(1).map(function (c) { return c.c; }).join("")];
    }
    return [fits[0], ""];
  }

  // colorsim.play: one goldfish game with colors (and tapped lands, fetchlands).
  function colorPlay(hand, lib, commander, cmdrColors, deckColors, turns, searchRng, fit) {
    hand = hand.slice(); lib = lib.slice();
    var perm = [], pool = [], newDorks = [];
    var st = { pos: 0, cmdr: null, spent: 0, other: 0, wasted: 0, drawn: 0, discards: 0,
               missed: 0, played: false, t: 0, cast: 0, engines: 0, enginesNew: 0,
               thinned: 0, manaNow: 0, lands: 0, colorsTurn: null };
    var out = { lands: [], mana: [], spent: [], wasted: [], drawn: [], gas: [], discards: [],
                missed: [], empty: [], cast: [], idle: [], dead: [], allColors: [], stuck: [] };
    var cmdrNeed = cmdrColors;

    function draw(n) {
      for (var i = 0; i < n; i++) {
        if (st.pos < lib.length) { hand.push(lib[st.pos]); st.pos++; st.drawn++; }
      }
    }
    function colorCount(col, withHand) {
      var n = 0, i;
      for (i = 0; i < perm.length; i++) if (has(perm[i], col)) n++;
      if (withHand) for (i = 0; i < hand.length; i++) if (isLand(hand[i]) && has(hand[i].c, col)) n++;
      return n;
    }
    function fetchLand() {
      var basics = [], i;
      for (i = st.pos; i < lib.length; i++) if (lib[i].k === C_LAND && lib[i].c.length === 1) basics.push(i);
      if (!basics.length) return null;
      if (deckColors.length > 1) {
        var want = sortedBy(deckColors.split(""), function (col) { return [colorCount(col, true)]; });
        for (var w = 0; w < want.length; w++) {
          var pick = basics.filter(function (i) { return lib[i].c === want[w]; });
          if (pick.length) { basics = pick; break; }
        }
      }
      i = searchRng ? searchRng.choice(basics) : basics[0];
      st.thinned++;
      return lib.splice(i, 1)[0];
    }
    function colorsOut() {
      var set = {};
      perm.forEach(function (s) { for (var i = 0; i < s.length; i++) set[s[i]] = true; });
      return set;
    }
    // A fetchland can find any of your colors.
    function landColors(c) { return c.k === C_FETCH ? deckColors : c.c; }
    function landScore(c) {
      var cols = landColors(c), have = colorsOut(), i;
      for (i = 0; i < cols.length; i++) have[cols[i]] = true;
      var ok = 0;
      hand.forEach(function (x) { if (!isLand(x) && allIn(x.c, have)) ok++; });
      if (st.cmdr === null && allIn(cmdrNeed, have)) ok++;
      var least = 0;
      if (cols) {
        var m = Infinity;
        for (i = 0; i < cols.length; i++) m = Math.min(m, colorCount(cols[i]));
        least = -m;
      }
      return [ok, cols.length, least, c.k === C_FETCH];
    }
    // tapped: null = any land (untapped if you have one), true/false = only that kind.
    function landDrop(tapped) {
      if (st.played) return;
      var lands = hand.filter(isLand);
      if (tapped == null) {
        var untapped = lands.filter(function (c) { return c.k !== C_TAP; });
        if (untapped.length) lands = untapped;
      } else {
        lands = lands.filter(function (c) { return (c.k === C_TAP) === tapped; });
      }
      if (!lands.length) return;
      var c = lands.every(function (x) { return x === lands[0]; }) ? lands[0] : maxBy(lands, landScore);
      remove(hand, c);
      st.played = true;
      if (c.k === C_FETCH) {
        var got = fetchLand();
        if (got === null) return;              // no basic left to find
        c = got;
      }
      st.lands++;
      perm.push(c.c);
      if (c.k !== C_TAP) pool.push(c.c);
    }
    function canPay(card) { return payPlan(pool, card.c, card.mv - card.c.length) !== null; }
    function spend(cost, need, later) {
      payPlan(pool, need, cost - need.length, later).sort(function (a, b) { return b - a; })
        .forEach(function (j) { pool.splice(j, 1); });
    }
    function pay(card, later) { remove(hand, card); spend(card.mv, card.c, later); }
    function first(kind) {
      for (var i = 0; i < hand.length; i++) if (hand[i].k === kind && canPay(hand[i])) return hand[i];
      return null;
    }
    function tryCommander() {
      if (st.cmdr === null && payPlan(pool, cmdrNeed, commander - cmdrNeed.length) !== null) {
        spend(commander, cmdrNeed);
        st.spent += commander;
        st.cmdr = st.t;
        return true;
      }
      return false;
    }
    function tryRamp() {
      for (var r = 0; r < C_RAMP.length; r++) {
        var k = C_RAMP[r], c = first(k);
        if (c === null) continue;
        pay(c);
        st.other += c.mv;
        if (k === "sol") { perm.push("", ""); pool.push("", ""); }
        else if (k === "rock") { perm.push(deckColors); pool.push(deckColors); }
        else if (k === "dork") newDorks.push(c.c);
        else {
          var got = fetchLand();
          if (got !== null) { st.lands++; perm.push(got.c); }   // enters tapped
          if (k === "cultivate") {
            got = fetchLand();
            if (got !== null) { hand.push(got); landDrop(); }
          }
        }
        return true;
      }
      return false;
    }
    function tryEngine() {
      var c = first("engine");
      if (c === null) return false;
      pay(c); st.other += c.mv; st.enginesNew++;
      return true;
    }
    function castable() {
      return hand.filter(function (c) { return (c.k === "spell" || c.k === "value") && canPay(c); });
    }
    function tryDrawSpell() {
      var fits = hand.filter(function (c) { return C_DRAW_SPELLS.indexOf(c.k) >= 0 && canPay(c); });
      if (!fits.length) return false;
      var c = maxBy(fits, function (c) { return [C_CARDS[c.k], -c.mv]; });
      pay(c); st.other += c.mv; draw(C_CARDS[c.k]); landDrop();
      return true;
    }
    function trySpell() {
      var fits = castable();
      if (!fits.length) return false;
      var c = maxBy(fits, function (c) { return [c.mv, c.k === "value"]; }), later = "";
      if (fit === "best" && fits.length > 1 && c.mv < pool.length) {
        var plan = colorBestFirst(sortedBy(fits, function (c) { return [-c.mv, c.k !== "value"]; }), pool);
        c = plan[0]; later = plan[1];
      }
      pay(c, later); st.spent += c.mv; st.cast++;
      if (c.k === "value") { draw(1); landDrop(); }
      return true;
    }
    function needCards() { return !st.played || !castable().length; }

    var early;
    function runTurn(tapped) {
      landDrop(tapped);
      st.manaNow = pool.length;
      for (;;) {
        if (tryCommander()) continue;
        if (early && (tryRamp() || tryEngine())) continue;
        if (needCards() && tryDrawSpell()) continue;
        if (trySpell()) continue;
        if (tryDrawSpell()) continue;
        if ((!early && tryRamp()) || tryEngine()) continue;
        break;
      }
      return st.spent + st.other;
    }

    for (var t = 1; t <= turns; t++) {
      st.t = t;
      Array.prototype.push.apply(perm, newDorks);
      newDorks.length = 0;
      st.engines += st.enginesNew;
      st.enginesNew = 0;
      st.played = false;
      draw(1 + st.engines);
      pool = perm.slice();
      var before = st.spent + st.other;
      early = t <= RAMP_FIRST_UNTIL;
      var kinds = {};
      hand.forEach(function (c) { if (isLand(c)) kinds[c.k] = true; });
      if (!(kinds[C_TAP] && (kinds[C_LAND] || kinds[C_FETCH]))) {
        runTurn(null);
      } else {
        // Smart: try an untapped land, then a tapped one, and keep the
        // tapped one unless it costs you mana this turn.
        var snap = [hand.slice(), lib.slice(), perm.slice(), pool.slice(), newDorks.slice(), Object.assign({}, st)];
        var restore = function () {
          hand = snap[0].slice(); lib = snap[1].slice(); perm = snap[2].slice();
          pool = snap[3].slice(); newDorks = snap[4].slice(); st = Object.assign({}, snap[5]);
        };
        var gotUntapped = runTurn(false);
        restore();
        if (runTurn(true) < gotUntapped) { restore(); runTurn(false); }
      }
      if (!st.played) st.missed++;
      var manaNow = st.manaNow, haveSet = colorsOut();
      var full = deckColors.split("").every(function (col) { return haveSet[col]; });
      if (full && st.colorsTurn === null) st.colorsTurn = t;
      out.allColors.push(full);
      var stuck = 0, dead = 0, nonland = 0, i;
      for (i = 0; i < hand.length; i++) {
        var h = hand[i];
        if (!isLand(h)) {
          nonland++;
          if (!allIn(h.c, haveSet)) stuck++;
        }
        if ((h.k === "spell" || h.k === "value") && h.mv > manaNow + 1) dead++;
      }
      out.stuck.push(stuck);
      out.idle.push(st.spent + st.other === before && t >= 2);
      out.dead.push(dead);
      st.wasted += pool.length;
      out.empty.push(nonland === 0);
      while (hand.length > HAND_LIMIT) {
        var lands = hand.filter(isLand);
        if (lands.length > 2) {
          // A tapped land first, then the land whose colors you have the most of.
          remove(hand, maxBy(lands, function (c) {
            var cols = landColors(c), m = 99;
            if (cols) { m = Infinity; for (var x = 0; x < cols.length; x++) m = Math.min(m, colorCount(cols[x])); }
            return [c.k === C_TAP, m, -cols.length, c.k !== C_FETCH];
          }));
        } else {
          var nl = hand.filter(function (c) { return !isLand(c); });
          remove(hand, nl.length ? maxBy(nl, function (c) { return [c.mv]; }) : lands[0]);
        }
        st.discards++;
      }
      nonland = 0;
      for (i = 0; i < hand.length; i++) if (!isLand(hand[i])) nonland++;
      out.lands.push(st.lands); out.mana.push(manaNow); out.spent.push(st.spent);
      out.wasted.push(st.wasted); out.drawn.push(st.drawn); out.gas.push(nonland);
      out.discards.push(st.discards); out.missed.push(st.missed); out.cast.push(st.cast);
    }
    out.cmdrTurn = st.cmdr || turns + 1;
    out.colorsTurn = st.colorsTurn || turns + 1;
    return out;
  }

  // colorsim.keep_rule, bottom_cards and mulligan
  function colorKeep(hand, mulls, toBottom) {
    var lands = hand.filter(isLand).length;
    if (mulls === 0) return (lands >= 3 && lands <= 5) ||
      (lands === 2 && hand.some(function (c) { return C_CHEAP_HELP.indexOf(c.k) >= 0; }));
    if (toBottom === 0) return lands >= 2 && lands <= 5;
    if (toBottom === 1) return lands >= 2 && lands <= 6;
    return lands >= 1;
  }
  var RANK = {}; RANK[C_TAP] = 0; RANK[C_LAND] = 1; RANK[C_FETCH] = 2;
  function colorBottom(hand, k) {
    hand = hand.slice();
    for (var n = 0; n < k; n++) {
      var lands = hand.filter(isLand), pick;
      if (lands.length > 4) {
        pick = minBy(lands, function (c) {
          return [RANK[c.k], c.c.length, -lands.filter(function (x) { return x.c === c.c; }).length];
        });
      } else {
        var spells = hand.filter(function (c) { return c.k === "spell"; });
        var others = hand.filter(function (c) { return !isLand(c); });
        if (spells.length) pick = maxBy(spells, function (c) { return [c.mv]; });
        else if (others.length) pick = maxBy(others, function (c) { return [c.mv]; });
        else pick = lands[0];
      }
      remove(hand, pick);
    }
    return hand;
  }
  function colorMulligan(deck, rng, mulls) {
    for (;;) {
      var lib = deck.slice();
      rng.shuffle(lib);
      var hand = lib.slice(0, 7);
      lib = lib.slice(7);
      var toBottom = Math.max(0, mulls - 1);
      if (toBottom >= 4 || colorKeep(hand, mulls, toBottom)) {
        var kept = colorBottom(hand, toBottom), rest = hand.slice();
        kept.forEach(function (c) { remove(rest, c); });
        return { hand: kept, lib: lib.concat(rest), mulls: mulls };
      }
      mulls++;
    }
  }

  // missingcolor.py's ColorTally on top of the curve tally.
  function colorGame(tally, r, mulls) {
    tally.game(r, mulls);
    var a = tally.add.bind(tally);
    a("cmdr_by_t6", r.cmdrTurn <= 6);
    a("colors_turn", r.colorsTurn);
    [1, 2, 3, 4, 5, 6, 8].forEach(function (T) { a("colors_by_t" + T, r.colorsTurn <= T); });
    [2, 3, 4, 6].forEach(function (T) { a("color_stuck_t" + T, r.stuck[T - 1]); });
    for (var t = 0; t < tally.turns; t++) tally.colorsHist[t] += r.colorsTurn <= t + 1 ? 1 : 0;
  }

  // ------------------------------------------------------------- hand test
  // five-lands/fivelands.py's hand_test: deal a given opening seven many
  // times, play it kept, and play a mulligan from the same deck.

  var CARD_NAMES = {};
  NAMES.forEach(function (n, k) { CARD_NAMES[n] = k; });

  // "3" -> a 3-mana spell, "rock" -> a 2-mana rock, as in fivelands.py.
  function parseCard(tok) {
    if (/^[0-9]+$/.test(tok)) return card(SPELL, parseInt(tok, 10));
    var k = CARD_NAMES[tok];
    if (k == null || COST[k] == null) throw new Error("unknown card " + tok);
    return card(k, COST[k]);
  }

  function deal(deck, rng, lands, cards, size) {
    var pool = deck.slice(), hand = [];
    function take(pred, k) {
      var idx = [];
      for (var i = 0; i < pool.length; i++) if (pred(pool[i])) idx.push(i);
      if (idx.length < k) throw new Error("the deck doesn't have those cards");
      rng.sample(idx, k).sort(function (a, b) { return b - a; })
        .forEach(function (i) { hand.push(pool.splice(i, 1)[0]); });
    }
    take(function (c) { return kindOf(c) === LAND; }, lands);
    cards.forEach(function (c) {
      if (pool.indexOf(c) < 0) {
        // Not in this deck: it replaces a random spell, so the deck stays 99.
        var spells = [];
        for (var i = 0; i < pool.length; i++) if (kindOf(pool[i]) === SPELL) spells.push(i);
        pool[rng.choice(spells)] = c;
      }
      take(function (x) { return x === c; }, 1);
    });
    take(function (c) { return kindOf(c) !== LAND; }, size - hand.length);
    rng.shuffle(pool);
    return { hand: hand, lib: pool };
  }

  // opts: handLands, cards (["2", "rock", ...]), lands (deck), ramp, draw,
  // avg, commander, games, seed, alreadyMulled, turns.
  function handTest(opts, onProgress) {
    var games = opts.games || 20000, turns = opts.turns || TURNS, commander = opts.commander;
    var seed = opts.seed == null ? 1 : opts.seed;
    var rng = new PyRandom(seed), search = new PyRandom(seed + 7919);
    var ramp = rampMix(opts.ramp), draw = drawMix(opts.draw);
    var avg = opts.avg == null ? null : opts.avg;
    var deck = buildDeck(opts.lands, ramp, draw, avg == null ? null : curveFor(avg, opts.lands, ramp, draw));
    var cards = (opts.cards || []).map(parseCard);
    if (opts.handLands + cards.length > 7) throw new Error("more than seven cards");
    var keep = new Tally(turns, commander), mull = new Tally(turns, commander);
    var start = opts.alreadyMulled ? 2 : 1;
    for (var g = 0; g < games; g++) {
      var d = deal(deck, rng, opts.handLands, cards, 7);
      keep.game(play(d.hand, d.lib, commander, turns, search), 0);
      var m = mulligan(deck, rng, start);
      mull.game(play(m.hand, m.lib, commander, turns, search), m.mulls);
      if (onProgress && (g + 1) % 1000 === 0) onProgress(g + 1, games);
    }
    return { deck_avg: Math.round(avgMv(deck) * 1000) / 1000, deck_lands: opts.lands,
             ramp: opts.ramp, draw: opts.draw, commander: commander,
             already_mulled: !!opts.alreadyMulled, games: games,
             keep: keep.result(), mulligan: mull.result() };
  }

  // ---------------------------------- hands with MDFCs, Moxes and rituals
  // websim.py's deal and hand_test. opts as handTest, plus the deck's mdfcs,
  // mdfcMv, mdfcUntapped and fast. cards can also be "mdfc", "chrome"...

  function fullDeal(deck, rng, lands, cards) {
    var pool = deck.slice(), hand = [], i;
    rng.shuffle(pool);
    function firstOf(ok) {
      for (var i = 0; i < pool.length; i++) if (ok(pool[i])) return i;
      throw new Error("the deck doesn't have those cards");
    }
    var named = cards.slice();
    for (i = 0; i < lands; i++) named.unshift(LAND_CARD);
    named.forEach(function (c) {
      // Not in this deck: it replaces a random spell.
      if (pool.indexOf(c) < 0) pool[firstOf(function (x) { return kindOf(x) === SPELL; })] = c;
      remove(pool, c);
      hand.push(c);
    });
    while (hand.length < 7) {
      hand.push(pool.splice(firstOf(function (c) { return !among(c, ALL_LANDS) && !among(c, MDFCS); }), 1)[0]);
    }
    rng.shuffle(pool);
    return { hand: hand, lib: pool };
  }

  function fullHandTest(opts, onProgress) {
    var games = opts.games || 20000, turns = opts.turns || TURNS, commander = opts.commander;
    var seed = opts.seed == null ? 1 : opts.seed, names = opts.cards || [];
    function inHand(n) { return names.filter(function (c) { return c === n; }).length; }
    // The deck has at least what's in the hand.
    var o = Object.assign({}, opts, { fast: {}, mdfcs: Math.max(opts.mdfcs || 0, inHand("mdfc")) });
    FAST_NAMES.forEach(function (n) { o.fast[n] = Math.max((opts.fast || {})[n] || 0, inHand(n)); });
    var p = deckParts(o), deck = fullDeck(o, 0, 0);
    var cards = names.map(function (c) { return c === "mdfc" ? card(p.mdfcKind, p.mdfcMv) : parseCard(c); });
    if (opts.handLands + cards.length > 7) throw new Error("more than seven cards");
    var keep = new Tally(turns, commander), mull = new Tally(turns, commander);
    var rng = new PyRandom(seed), search = new PyRandom(seed + EXTRAS_SEED);
    for (var g = 0; g < games; g++) {
      var d = fullDeal(deck, rng, opts.handLands, cards);
      fullGame(keep, fullPlay(d.hand, d.lib, commander, turns, search, "biggest"), 0);
      var m = fullMulligan(deck, rng, opts.alreadyMulled ? 2 : 1);
      fullGame(mull, fullPlay(m.hand, m.lib, commander, turns, search, "biggest"), m.mulls);
      if (onProgress && (g + 1) % 1000 === 0) onProgress(g + 1, games);
    }
    return { deck_avg: Math.round(avgMv(deck) * 1000) / 1000, deck_lands: opts.lands,
             ramp: opts.ramp, draw: opts.draw, commander: commander, mdfcs: p.mdfcs, fast: p.nFast,
             fast_in_deck: o.fast, already_mulled: !!opts.alreadyMulled, games: games,
             keep: keep.result(), mulligan: mull.result() };
  }

  // ------------------------------------------------------- color hand test
  // missing-color/missingcolor.py's deal and hand_test: a hand with colored
  // lands, kept or mulliganed, in a deck with colors.

  // "on", "off", "rock", ... or a mana value with pips like "2G" or "4UU".
  function parseColorCard(tok) {
    if (tok === "on" || tok === "off") return tok;
    if (C_COST[tok] != null) return tok;
    var m = /^([0-9]+)([WUBRG]*)$/.exec(tok);
    if (m) return cc("spell", parseInt(m[1], 10), m[2]);
    throw new Error("unknown card " + tok);
  }

  function colorDeal(deck, rng, lands, cards, size) {
    var pool = deck.slice(), hand = [], have = {};
    lands.join("").split("").forEach(function (ch) { have[ch] = true; });
    function castable(c) { return allIn(c.c, have); }
    function take(pred, what) {
      var idx = [];
      for (var i = 0; i < pool.length; i++) if (pred(pool[i])) idx.push(i);
      if (!idx.length) throw new Error("the deck has no " + what + " left");
      hand.push(pool.splice(rng.choice(idx), 1)[0]);
    }
    function fill(c) { return !isLand(c) && FIX_RAMP.indexOf(c.k) < 0; }
    lands.forEach(function (col) {
      take(function (c) { return isLand(c) && c.c === col; }, col + " land");
    });
    cards.forEach(function (tok) {
      if (tok === "on") take(function (c) { return fill(c) && castable(c); }, "card you can cast");
      else if (tok === "off") take(function (c) { return fill(c) && !castable(c); }, "card you can't cast");
      else if (typeof tok === "string") take(function (c) { return c.k === tok; }, tok);
      else {
        if (pool.indexOf(tok) < 0) {
          // Not in this deck: it replaces a random spell, so the deck stays 99.
          var spells = [];
          for (var i = 0; i < pool.length; i++) if (pool[i].k === "spell") spells.push(i);
          pool[rng.choice(spells)] = tok;
        }
        take(function (c) { return c === tok; }, tok.mv + tok.c);
      }
    });
    while (hand.length < size) take(fill, "nonland card");
    rng.shuffle(pool);
    return { hand: hand, lib: pool };
  }

  // opts: handColors (["G", "G", "GU"]: the lands in hand by what they make),
  // cards (["on", "off", "rock", "2G", ...]), colors, duals, lands (deck),
  // ramp, draw, avg, commander, games, seed, alreadyMulled, turns.
  function colorHandTest(opts, onProgress) {
    var games = opts.games || 20000, turns = opts.turns || TURNS, commander = opts.commander;
    var seed = opts.seed == null ? 1 : opts.seed, colors = opts.colors;
    var rng = new PyRandom(seed), search = new PyRandom(seed + 7919);
    var ramp = rampMix(opts.ramp), draw = drawMix(opts.draw);
    var avg = opts.avg == null ? null : opts.avg;
    var deck = handColorDeck(buildDeck(opts.lands, ramp, draw,
      avg == null ? null : curveFor(avg, opts.lands, ramp, draw)), colors, opts.duals || 0, opts.twoColor || 0, opts.colorless || 0);
    var lands = (opts.handColors || []).map(function (c) { return c === "C" ? "" : c; });     // C: a colorless land
    var cards = (opts.cards || []).map(parseColorCard);
    if (lands.length + cards.length > 7) throw new Error("more than seven cards");
    var keep = new Tally(turns, commander), mull = new Tally(turns, commander);
    var start = opts.alreadyMulled ? 2 : 1;
    for (var g = 0; g < games; g++) {
      var d = colorDeal(deck, rng, lands, cards, 7);
      colorGame(keep, colorPlay(d.hand, d.lib, commander, colors, colors, turns, search), 0);
      var m = colorMulligan(deck, rng, start);
      colorGame(mull, colorPlay(m.hand, m.lib, commander, colors, colors, turns, search), m.mulls);
      if (onProgress && (g + 1) % 500 === 0) onProgress(g + 1, games);
    }
    var plain = deck.map(function (c) {
      return isLand(c) ? card(LAND, 0) : card(c.k === "spell" ? SPELL : CARD_NAMES[c.k], c.mv);
    });
    return { deck_avg: Math.round(avgMv(plain) * 1000) / 1000, deck_lands: opts.lands,
             ramp: opts.ramp, draw: opts.draw, commander: commander, colors: colors,
             duals: opts.duals || 0, pairs: opts.twoColor || 0, colorless: opts.colorless || 0, already_mulled: !!opts.alreadyMulled, games: games,
             keep: keep.result(), mulligan: mull.result() };
  }

  // One job from the page: {kind: "deck" | "hand" | "fasthand" | "colorhand", opts}.
  function run(job, onProgress) {
    var fn = job.kind === "hand" ? handTest : job.kind === "fasthand" ? fullHandTest : job.kind === "colorhand" ? colorHandTest : deckTest;
    return fn(job.opts, onProgress);
  }

  var api = { run: run, PyRandom: PyRandom, deckTest: deckTest, handTest: handTest, fullHandTest: fullHandTest, pairOrder: pairOrder, colorHandTest: colorHandTest, curveFor: curveFor,
              rampMix: rampMix, drawMix: drawMix, buildDeck: buildDeck, avgMv: avgMv,
              // These take a deck as the page reads it.
              // How many spells cost 1, 2, ... 8+ (your other spells only).
              spellCounts: function (d) {
                var deck = fullDeck(d);
                return [1, 2, 3, 4, 5, 6, 7, 8].map(function (mv) {
                  return deck.filter(function (c) { return c === card(SPELL, mv); }).length;
                });
              },
              // Its average mana value. Throws if the deck can't be built.
              deckAvg: function (d) { return avgMv(fullDeck(d)); },
              room: function (d) { return deckParts(d).room; },
              PIPS: PIPS, FAST: FAST_NAMES,
              MAX_RAMP: RAMP_ORDER.length, MAX_DRAW: DRAW_ORDER.length, TURNS: TURNS };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.CommanderSim = api;
})(typeof self !== "undefined" ? self : this);
