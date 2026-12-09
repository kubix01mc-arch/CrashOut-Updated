(() => {
  const proto = location.protocol === "https:" ? "wss" : "ws";
  const wsUrl = `${proto}://${location.host}/ws`;
  const RESUME_KEY = "crashout.resume";

  let ws = null;
  let reconnectTimer = null;
  let reconnectDelay = 1000;
  let token = null;
  let hostToken = null;
  let state = null;
  let uniquePick = null;
  let deckSize = 10;
  let theme = null;
  let roleRevealCode = null;
  let timerBaseSeconds = 0;
  let timerAnchor = Date.now();
  const query = new URLSearchParams(location.search);
  const queryJoinCode = query.get("join") || "";
  const requestedJoinCode = /^[0-9]{6}$/.test(queryJoinCode) ? queryJoinCode : "";
  const requestedPlayerName = query.get("name");

  function readResumeInfo() {
    try {
      const saved = JSON.parse(sessionStorage.getItem(RESUME_KEY) || "null");
      if (saved && /^[0-9]{6}$/.test(saved.code) && saved.token) return saved;
    } catch {
      // Discard malformed per-tab resume data.
    }
    sessionStorage.removeItem(RESUME_KEY);
    return null;
  }

  function saveResumeInfo(code, playerToken, savedHostToken) {
    if (!code || !playerToken) return;
    sessionStorage.setItem(
      RESUME_KEY,
      JSON.stringify({
        code,
        token: playerToken,
        hostToken: savedHostToken || "",
      })
    );
  }

  function clearResumeInfo() {
    sessionStorage.removeItem(RESUME_KEY);
  }

  const UNIQUE_META = {
    steal: { label: "Steal", palette: "steal", flag: "steals", can: "steal" },
    heavy: { label: "Heavy Hit", palette: "heavy_hit", flag: "heavy_hit", can: "heavy" },
    shield: { label: "Shield", palette: "selected", flag: "shields", can: "shield" },
    poison: { label: "Poison", palette: "poison", flag: "poisons", can: "poison" },
    exordia: { label: "Exodia", palette: "selected", flag: "exordia", can: "exordia", zeroBudget: true },
    lava: { label: "Floor is Lava", palette: "selected", flag: "lava", can: "lava", zeroBudget: true },
    reaper: { label: "Reaper", palette: "selected", flag: "reaper", can: "reaper", zeroBudget: true },
    vampire: { label: "Vampire", palette: "poison", flag: "vampire", can: "vampire" },
    cure: { label: "Cure", palette: "selected", flag: "cure", can: "cure", zeroBudget: true },
    gamble: { label: "Gamble", palette: "selected", flag: "gamble", can: "gamble", zeroBudget: true },
    lullaby: { label: "Lullaby", palette: "selected", flag: "lullaby", can: "lullaby", zeroBudget: true },
    smoke: { label: "Smoke", palette: "selected", flag: "smoke", can: "smoke", zeroBudget: true },
    freeze: { label: "Freeze", palette: "selected", flag: "freeze", can: "freeze", zeroBudget: true },
  };

  const $ = (id) => document.getElementById(id);
  const screens = [
    "home",
    "leaderboards",
    "lobby",
    "craft",
    "auction",
    "play",
    "over",
  ];

  const matchSize = $("match-size");
  const gameMode = $("game-mode");
  const standardMode = $("standard-mode");
  for (let count = 5; count <= 100; count += 1) {
    const option = document.createElement("option");
    option.value = String(count);
    option.textContent = `${count} players`;
    matchSize.appendChild(option);
  }

  function show(name) {
    screens.forEach((s) => {
      $(`screen-${s}`).classList.toggle("hidden", s !== name);
    });
  }

  function toast(msg) {
    const el = $("toast");
    el.textContent = msg;
    el.classList.remove("hidden");
    clearTimeout(toast._t);
    toast._t = setTimeout(() => el.classList.add("hidden"), 3500);
  }

  function send(payload) {
    if (!ws || ws.readyState !== WebSocket.OPEN) {
      toast("Not connected");
      return;
    }
    ws.send(JSON.stringify(payload));
  }

  function hudChipSize(player) {
    const ref = Math.max(Number(player.max_hp) || 1, 1);
    let factor = 0.78 + 0.2 * Math.log10(ref + 20);
    factor = Math.max(0.82, Math.min(1.7, factor));
    const hpText = player.alive ? `${player.hp}/${player.max_hp} HP` : "OUT";
    const charW = Math.max(8, Math.round(9.5 * factor));
    let width = Math.max(Math.round(152 * factor), hpText.length * charW + 28);
    let height = Math.max(Math.round(72 * factor), Math.round(64 * factor));
    if (
      player.alive &&
      (player.frozen_turns > 0 ||
        player.stunned_turns > 0 ||
      player.smoked_turns > 0 ||
        player.shield ||
        player.poisoned ||
        player.reaper_marked ||
        player.vampire_marked)
    ) {
      height = Math.max(height, Math.round(80 * factor));
    }
    return [width - (width % 2), height - (height % 2)];
  }

  function reloadGameFont(family) {
    const name = family || "CrashOutGame";
    let el = document.getElementById("crash-font");
    if (el) el.remove();
    el = document.createElement("style");
    el.id = "crash-font";
    el.textContent = `
      @font-face {
        font-family: "${name}";
        src: url("/api/font?t=${Date.now()}") format("truetype");
        font-display: swap;
      }
      @font-face {
        font-family: "CrashOutGame";
        src: url("/api/font?t=${Date.now()}") format("truetype");
        font-display: swap;
      }
    `;
    document.head.appendChild(el);
    return document.fonts.load(`16px "${name}"`).catch(() => {});
  }

  function applyWallpaper() {
    const w = Math.min(640, Math.max(320, Math.floor(window.innerWidth / 2)));
    const h = Math.min(360, Math.max(180, Math.floor(window.innerHeight / 2)));
    document.body.style.backgroundImage = `url("/api/wallpaper?w=${w}&h=${h}&t=${Date.now()}")`;
  }

  function ensureCanvas(host, w, h) {
    let c = host.tagName === "CANVAS" ? host : host.querySelector("canvas");
    if (!c) {
      c = document.createElement("canvas");
      host.appendChild(c);
    }
    if (c.width !== w) c.width = w;
    if (c.height !== h) c.height = h;
    return c;
  }

  function paintArtButton(btn) {
    if (!theme || !window.PixelArt) return;
    const rect = btn.getBoundingClientRect();
    const w = Math.max(120, Math.floor(rect.width) || 200);
    const h = Math.max(44, Math.floor(rect.height) || 52);
    const canvas = ensureCanvas(btn, w, h);
    PixelArt.drawArtButton(
      canvas,
      theme,
      btn.dataset.palette || "normal",
      btn.dataset.label || "",
      btn.matches(":hover")
    );
  }

  function paintChrome() {
    if (!theme || !window.PixelArt) return;
    document.querySelectorAll(".art-btn").forEach(paintArtButton);
    paintUniquePicks();
  }

  function paintUniquePicks() {
    if (!theme || !window.PixelArt) return;
    const craft = state?.craft;
    Object.keys(UNIQUE_META).forEach((key) => {
      const meta = UNIQUE_META[key];
      const canvas = $(`pick-${key}`);
      if (!canvas) return;
      const locked = craft ? !craft[`can_${meta.can}`] : false;
      canvas.classList.toggle("disabled", locked);
      canvas.classList.toggle("on", uniquePick === key);
      PixelArt.drawUniquePick(
        canvas,
        theme,
        meta.palette,
        meta.label,
        uniquePick === key,
        locked,
        canvas.matches(":hover")
      );
    });
  }

  function applyThemePayload(data) {
    theme = data.theme;
    if (window.PixelArt) PixelArt.applyThemeCss(theme);
    const sel = $("theme-pick");
    const names = data.names || [];
    const current = sel.value;
    if (sel.options.length !== names.length) {
      sel.innerHTML = names
        .map((n) => `<option value="${escapeHtml(n)}">${escapeHtml(n)}</option>`)
        .join("");
    }
    if (names.includes(theme.name)) sel.value = theme.name;
    else if (current) sel.value = current;
    $("theme-label").textContent = theme.name;
    applyWallpaper();
    reloadGameFont(theme.font_family).then(() => {
      paintChrome();
      if (state) render();
    });
    paintChrome();
  }

  async function loadTheme() {
    const res = await fetch("/api/theme");
    applyThemePayload(await res.json());
  }

  async function setTheme(action, name) {
    const res = await fetch("/api/theme", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action, name }),
    });
    applyThemePayload(await res.json());
  }

  function setupRulesText() {
    const n = deckSize;
    const mode = gameMode.value;
    if (mode === "Survival Draft") {
      $("setup-rules").textContent =
        "Auction for cards with Jelly Beans. Each player starts with 500 beans; " +
        "kills earn 50 and a match win earns 100.";
      return;
    }
    if (mode === "Zombie Tower") {
      $("setup-rules").textContent =
        "Co-op survival: defeat the Zombies on each floor. Floors grow by one " +
        "Zombie; survivors gain health between floors.";
      return;
    }
    const lines = [
      `Max HP = 2× starting. Last card (${n}) = Mercy (25 heal any target).`,
      `Deck size 3–20.`,
      "Special cards: Steal, Heavy Hit, Shield, Poison, Exodia, Floor is Lava, Reaper, Vampire, Cure, Gamble, Lullaby, Smoke, and Freeze.",
    ];
    if (n >= 12) {
      lines.push("12+ cards: duplicate types allowed (uniques still one each).");
    } else {
      lines.push("Under 12 cards: each type is unique (duplicates unlock at 12+).");
    }
    const match = Number($("match-size").value);
    if (match === 1) {
      lines.push("Vs bot: Steal is disabled.");
    }
    if (standardMode.value === "Teams") {
      lines.push("Enter a team name; at least two different teams are required.");
    }
    $("setup-rules").textContent = lines.join("\n");
  }

  function updateModeOptions() {
    const mode = gameMode.value;
    const standard = mode === "Standard";
    $("standard-mode-row").classList.toggle("hidden", !standard);
    if (mode === "Survival Draft") {
      matchSize.value = String(Math.max(2, Number(matchSize.value)));
      matchSize.querySelector('option[value="1"]').disabled = true;
    } else {
      matchSize.querySelector('option[value="1"]').disabled = false;
    }
    setupRulesText();
  }

  function syncDeckLabel() {
    $("setup-deck").value = String(deckSize);
    $("setup-deck-label").textContent = String(deckSize);
    setupRulesText();
  }

  function connect() {
    if (
      ws &&
      (ws.readyState === WebSocket.OPEN ||
        ws.readyState === WebSocket.CONNECTING)
    ) {
      return;
    }
    if (reconnectTimer !== null) {
      clearTimeout(reconnectTimer);
      reconnectTimer = null;
    }
    $("connection").textContent = "Connecting…";
    const socket = new WebSocket(wsUrl);
    ws = socket;
    socket.onopen = () => {
      reconnectDelay = 1000;
      $("connection").textContent = "Ready";
      const saved = readResumeInfo();
      if (saved && (!requestedJoinCode || saved.code === requestedJoinCode)) {
        token = saved.token;
        hostToken = saved.hostToken || null;
        socket.send(JSON.stringify({
          action: "resume",
          code: saved.code,
          token: saved.token,
        }));
      } else if (requestedJoinCode) {
        socket.send(JSON.stringify({
          action: "join",
          name: requestedPlayerName || "Player",
          code: requestedJoinCode,
        }));
      }
    };
    socket.onclose = () => {
      if (ws === socket) ws = null;
      $("connection").textContent = "Disconnected — reconnecting…";
      if (reconnectTimer === null) {
        const delay = reconnectDelay + Math.random() * 250;
        reconnectDelay = Math.min(reconnectDelay * 2, 30000);
        reconnectTimer = setTimeout(() => {
          reconnectTimer = null;
          connect();
        }, delay);
      }
    };
    socket.onerror = () => toast("WebSocket error");
    socket.onmessage = (ev) => {
      const msg = JSON.parse(ev.data);
      if (msg.type === "error") {
        if (msg.action === "resume_rejected") {
          clearResumeInfo();
          token = null;
          hostToken = null;
          state = null;
          show("home");
        }
        toast(msg.message || "Error");
        return;
      }
      if (msg.type === "joined") {
        token = msg.token;
        hostToken = msg.host_token || null;
        saveResumeInfo(msg.code, token, hostToken);
        state = msg.state;
        syncMatchTimer();
        if (state.phase === "game_over") clearResumeInfo();
        render();
        return;
      }
      if (msg.type === "state") {
        state = msg.state;
        syncMatchTimer();
        if (state.phase === "game_over") clearResumeInfo();
        render();
        return;
      }
      if (msg.type === "deck_export") {
        downloadDeck(msg.deck);
        return;
      }
      if (msg.type === "deck_imported") {
        toast(msg.message || "Deck imported");
      }
    };
  }

  function downloadDeck(deck) {
    if (!deck || typeof deck !== "object") {
      toast("The server returned an invalid deck export");
      return;
    }
    const blob = new Blob([JSON.stringify(deck, null, 2)], {
      type: "application/json",
    });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    const baseName = String(deck.name || "Crash Out Deck")
      .replace(/[<>:"/\\|?*]/g, "_")
      .trim();
    link.href = url;
    link.download = `${baseName || "Crash Out Deck"}.json`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
  }

  function formatElapsed(seconds) {
    const total = Math.max(0, Math.floor(seconds));
    const hours = Math.floor(total / 3600);
    const minutes = Math.floor((total % 3600) / 60);
    const remaining = total % 60;
    return hours
      ? `${hours}:${String(minutes).padStart(2, "0")}:${String(remaining).padStart(2, "0")}`
      : `${minutes}:${String(remaining).padStart(2, "0")}`;
  }

  function syncMatchTimer() {
    timerBaseSeconds = Math.max(
      0,
      Number(state?.match_elapsed_seconds) || 0
    );
    timerAnchor = Date.now();
  }

  function updateMatchTimer() {
    if (!state || !["play", "floor_clear", "trade_response", "game_over"].includes(state.phase)) {
      $("match-timer").textContent = "";
      return 0;
    }
    const elapsed =
      timerBaseSeconds +
      (state.phase === "game_over"
        ? 0
        : Math.floor((Date.now() - timerAnchor) / 1000));
    $("match-timer").textContent = `Match time: ${formatElapsed(elapsed)}`;
    return elapsed;
  }

  async function loadLeaderboards(metric = "wins") {
    show("leaderboards");
    $("leaderboard-status").textContent = "Loading…";
    $("leaderboard-list").innerHTML = "";
    try {
      const response = await fetch(
        `/api/leaderboards?metric=${encodeURIComponent(metric)}`
      );
      if (!response.ok) {
        throw new Error(`Leaderboard request failed (HTTP ${response.status}).`);
      }
      const data = await response.json();
      const fields = {
        wins: ["solo_wins", "team_wins"],
        kills: ["solo_kills", "team_kills"],
        damage: ["solo_damage", "team_damage"],
      }[metric];
      if (!fields || !Array.isArray(data.entries)) {
        throw new Error("The server returned invalid leaderboard data.");
      }
      const list = $("leaderboard-list");
      data.entries.forEach((entry) => {
        const solo = Number(entry[fields[0]]) || 0;
        const team = Number(entry[fields[1]]) || 0;
        const row = document.createElement("li");
        row.innerHTML =
          `<span>${escapeHtml(entry.name || "Player")}</span>` +
          `<span>${solo + team} (${solo} solo · ${team} team)</span>`;
        list.appendChild(row);
      });
      $("leaderboard-status").textContent = data.entries.length
        ? `Ranked by ${metric}.`
        : "No Standard match stats have been recorded yet.";
    } catch (error) {
      $("leaderboard-status").textContent =
        error.message || "Could not load leaderboards.";
    }
  }

  function renderCard(c, { playable } = {}) {
    const el = document.createElement("button");
    el.type = "button";
    el.className = "card-face";
    el.setAttribute("aria-label", `${c.name || "Card"}. ${c.effect || "No description available."}`);
    const canvas = document.createElement("canvas");
    canvas.width = 120;
    canvas.height = 168;
    el.appendChild(canvas);
    if (theme && window.PixelArt) PixelArt.drawCardFace(canvas, theme, c, {});
    el.onmouseenter = (event) => {
      if (theme && window.PixelArt) {
        PixelArt.drawCardFace(canvas, theme, c, { hover: true });
      }
      showCardTooltip(c, event.clientX, event.clientY);
    };
    el.onmousemove = (event) => positionCardTooltip(event.clientX, event.clientY);
    el.onmouseleave = () => {
      if (theme && window.PixelArt) PixelArt.drawCardFace(canvas, theme, c, {});
      hideCardTooltip();
    };
    el.onfocus = () => {
      const rect = el.getBoundingClientRect();
      showCardTooltip(c, rect.right, rect.top + rect.height / 2);
    };
    el.onblur = hideCardTooltip;
    if (playable && !c.cooling) {
      el.onclick = () => send({ action: "play_card", card_id: c.id });
    } else {
      el.disabled = true;
    }
    return el;
  }

  function showCardTooltip(card, x, y) {
    $("card-tooltip-title").textContent = card.name || "Card";
    $("card-tooltip-description").textContent =
      card.effect || "No description available.";
    $("card-tooltip").classList.remove("hidden");
    $("card-tooltip").setAttribute("aria-hidden", "false");
    positionCardTooltip(x, y);
  }

  function positionCardTooltip(x, y) {
    const tooltip = $("card-tooltip");
    if (tooltip.classList.contains("hidden")) return;
    const gap = 14;
    const rect = tooltip.getBoundingClientRect();
    const left =
      x + gap + rect.width <= window.innerWidth
        ? x + gap
        : Math.max(gap, x - rect.width - gap);
    const top =
      y + gap + rect.height <= window.innerHeight
        ? y + gap
        : Math.max(gap, y - rect.height - gap);
    tooltip.style.left = `${left}px`;
    tooltip.style.top = `${top}px`;
  }

  function hideCardTooltip() {
    $("card-tooltip").classList.add("hidden");
    $("card-tooltip").setAttribute("aria-hidden", "true");
  }

  function escapeHtml(s) {
    return String(s)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function craftBudget() {
    if (!state?.craft) return state?.settings?.power_points || 100;
    const pp = state.settings.power_points;
    if (UNIQUE_META[uniquePick]?.zeroBudget) return 0;
    if (uniquePick === "steal") return state.craft.budget_steal;
    if (uniquePick === "shield") return state.craft.budget_shield;
    return pp;
  }

  function updateSplitPreview() {
    const budget = craftBudget();
    const slider = $("dmg-slider");
    slider.max = String(budget);
    let dmg = Number(slider.value);
    if (dmg > budget) {
      dmg = budget;
      slider.value = String(budget);
    }
    if (uniquePick === "shield") {
      dmg = 0;
      slider.value = "0";
      slider.disabled = true;
    } else if (uniquePick === "poison") {
      dmg = budget;
      slider.value = String(budget);
      slider.disabled = true;
    } else if (budget === 0) {
      dmg = 0;
      slider.value = "0";
      slider.disabled = true;
    } else {
      slider.disabled = false;
    }
    const heal = budget - dmg;
    $("split-preview").textContent = `${dmg} damage / ${heal} heal (budget ${budget})`;
  }

  function syncUniquePicks(craft) {
    Object.keys(UNIQUE_META).forEach((key) => {
      if (!craft[`can_${UNIQUE_META[key].can}`] && uniquePick === key) {
        uniquePick = null;
      }
    });
    paintUniquePicks();
  }

  function hostPayload() {
    const count = Number($("match-size").value);
    const mode = gameMode.value;
    return {
      action: "create",
      name: $("name").value || "Player",
      game_mode: mode,
      team_mode: mode === "Standard" && standardMode.value === "Teams",
      team_name: $("team-name").value || "",
      vs_bot: mode === "Standard" && count === 1,
      player_count: count,
      starting_hp: Number($("setup-hp").value),
      power_points: Number($("setup-pp").value),
      deck_size: deckSize,
    };
  }

  function render() {
    if (!state) {
      show("home");
      paintChrome();
      return;
    }
    if (state.phase === "lobby") {
      show("lobby");
      $("lobby-code").textContent = state.code;
      const list = $("seat-list");
      list.innerHTML = "";
      state.seats.forEach((s) => {
        const li = document.createElement("li");
        const label = s.is_bot
          ? `${escapeHtml(s.name || "bot")} (AI)`
          : s.filled
            ? `${escapeHtml(s.name)}${s.team_name ? ` (${escapeHtml(s.team_name)})` : ""}`
            : "waiting…";
        li.innerHTML = `<span>Seat ${s.seat + 1}</span><span>${label}</span>`;
        list.appendChild(li);
      });
      const startBtn = $("btn-start-craft");
      startBtn.classList.toggle("hidden", !hostToken);
      startBtn.dataset.label =
        state.game_mode === "Survival Draft" ? "Start auction" : "Start Card Lab";
      $("lobby-mode").textContent = state.team_mode
        ? `${state.game_mode} · Teams`
        : state.game_mode;
      if (state.vs_bot) {
        $("lobby-hint").textContent = "Vs bot — press Start Card Lab when ready.";
      } else if (hostToken) {
        $("lobby-hint").textContent = state.game_mode === "Survival Draft"
          ? "Share the room code. Start the auction when everyone has joined."
          : "Share the room code. When everyone has joined, start the match.";
      } else {
        $("lobby-hint").textContent = "Waiting for host to start…";
      }
      $("lobby-code").dataset.mode = state.game_mode;
      paintChrome();
      return;
    }

    if (state.phase === "auction") {
      show("auction");
      const auction = state.auction || {};
      const card = $("auction-card");
      card.innerHTML = "";
      if (auction.card) card.appendChild(renderCard(auction.card));
      const bidder = state.players[auction.current_bidder];
      $("auction-status").textContent = auction.is_your_turn
        ? `Your bid — ${auction.minimum_bid} to ${auction.maximum_bid} Jelly Beans`
        : `Waiting for ${bidder?.name || "the next player"} to bid or pass`;
      $("auction-balance").textContent =
        `Your balance: ${state.players[state.your_seat]?.jelly_beans ?? 0} Jelly Beans` +
        (auction.high_bidder == null
          ? " · No bids yet."
          : ` · High bid: ${auction.high_bid} by ${state.players[auction.high_bidder]?.name || "player"}`);
      $("auction-controls").classList.toggle("hidden", !auction.is_your_turn);
      $("auction-bid").min = String(auction.minimum_bid || 1);
      $("auction-bid").max = String(auction.maximum_bid || 1);
      $("auction-bid").value = String(auction.minimum_bid || 1);
      $("auction-log").textContent = (state.log || []).join("\n");
      paintChrome();
      return;
    }

    if (state.phase === "craft") {
      show("craft");
      const c = state.craft;
      if (!c) return;
      $("craft-slot").textContent = c.ready
        ? "READY"
        : `Card ${c.slot} / ${state.settings.deck_size}`;
      $("craft-rules").textContent = [
        state.settings.allow_duplicates
          ? "12+ deck: duplicate types allowed. Uniques still one each."
          : "Under 12 cards: each type unique. Uniques one each.",
        state.vs_bot ? "Vs bot: Steal disabled." : "",
      ]
        .filter(Boolean)
        .join(" ");
      $("craft-form").classList.toggle("hidden", !!c.ready);
      $("btn-finish-craft").classList.toggle("hidden", c.ready || !c.done_craftable);
      $("btn-craft").classList.toggle("hidden", c.ready || c.done_craftable);
      $("unique-picks").classList.toggle("hidden", !!(c.ready || c.done_craftable));
      const sliderLabel = $("dmg-slider").closest("label");
      if (sliderLabel) {
        sliderLabel.classList.toggle("hidden", !!(c.ready || c.done_craftable));
      }
      $("split-preview").classList.toggle("hidden", !!(c.ready || c.done_craftable));
      $("craft-waiting").classList.toggle("hidden", !c.ready);
      $("craft-waiting").textContent = state.vs_bot
        ? "Starting match vs bot…"
        : "Waiting for other players…";
      $("btn-random-deck").classList.toggle("hidden", !c.can_randomize);
      $("btn-random-all").classList.toggle("hidden", !state.can_random_all);
      $("btn-import-deck").classList.toggle("hidden", !state.can_import_deck);
      $("btn-export-deck").classList.toggle("hidden", !state.can_export_deck);
      syncUniquePicks(c);
      updateSplitPreview();
      const deck = $("craft-deck");
      deck.innerHTML = "";
      (state.your_deck || []).forEach((card) => deck.appendChild(renderCard(card)));
      paintChrome();
      return;
    }

    if (
      state.phase === "play" ||
      state.phase === "floor_clear" ||
      state.phase === "trade_response"
    ) {
      show("play");
      updateMatchTimer();
      const rolePanel = $("role-reveal");
      const roleDescriptions = {
        Rogue: "Deals double damage.",
        Tank: "Takes half damage.",
        Assassin: "Starts with double current and max HP.",
        Mage: "Receives two extra unique-effect cards.",
      };
      if (
        state.game_mode === "Zombie Tower" &&
        state.players.some((player) => player.character)
      ) {
        if (roleRevealCode !== state.code) {
          roleRevealCode = state.code;
          $("role-list").innerHTML = state.players
            .filter((player) => player.character)
            .map(
              (player) =>
                `<li><span>${escapeHtml(player.name)}</span><span>${escapeHtml(player.character)} — ${escapeHtml(roleDescriptions[player.character] || "")}</span></li>`
            )
            .join("");
          rolePanel.classList.remove("hidden");
        }
      } else {
        rolePanel.classList.add("hidden");
      }
      const hud = $("hud");
      hud.innerHTML = "";
      state.players.forEach((p) => {
        const [w, h] = hudChipSize(p);
        const canvas = document.createElement("canvas");
        canvas.className = "hud-chip";
        canvas.width = w;
        canvas.height = h;
        canvas.title = [
          p.stunned_turns > 0 ? `Stunned (${p.stunned_turns} turns)` : "",
          p.smoked_turns > 0 ? `Smoked (${p.smoked_turns} turns)` : "",
          p.frozen_turns > 0 ? `Frozen (${p.frozen_turns} turns)` : "",
          p.shield ? "Shield" : "",
          p.poisoned ? "Poisoned" : "",
          p.reaper_marked ? "Reaper-marked" : "",
          p.vampire_marked ? "Vampire-marked" : "",
          p.is_zombie ? "Zombie" : "",
          p.character ? `Role: ${p.character}` : "",
          p.team_name ? `Team: ${p.team_name}` : "",
        ]
          .filter(Boolean)
          .join(" · ");
        if (theme && window.PixelArt) PixelArt.drawHudChip(canvas, theme, p);
        hud.appendChild(canvas);
      });
      const me = state.your_seat;
      const myTurn = me === state.active && state.phase === "play";
      $("turn-banner").textContent = state.phase === "floor_clear"
        ? `Floor ${state.zombie_floor} cleared!`
        : state.phase === "trade_response"
          ? state.is_trade_recipient
            ? "Trade offer — choose a card or reject"
            : `Waiting for ${state.trade_offer?.to_name || "the recipient"} to respond`
        : myTurn
        ? state.pending_card_id
          ? "Choose a target"
          : `Turn — ${state.players[me]?.name || "you"}`
        : `Turn — ${state.players[state.active]?.name || "…"}`;
      const hand = $("hand");
      hand.innerHTML = "";
      (state.your_hand || []).forEach((card) => {
        hand.appendChild(
          renderCard(card, { playable: myTurn && !state.pending_card_id })
        );
      });
      const targets = $("targets");
      const cancel = $("btn-cancel-target");
      if (myTurn && state.pending_card_id != null) {
        targets.classList.remove("hidden");
        cancel.classList.remove("hidden");
        targets.innerHTML = "";
        const allowedTargets = new Set(
          state.pending_targets || state.players.map((p) => p.seat)
        );
        state.players.forEach((p) => {
          if (!p.alive || !allowedTargets.has(p.seat)) return;
          const b = document.createElement("button");
          b.type = "button";
          b.className = "target art-btn";
          b.dataset.label = p.seat === me ? `${p.name} (you)` : p.name;
          b.dataset.palette = p.seat === me ? "heal" : "normal";
          b.onclick = () => send({ action: "choose_target", target: p.seat });
          targets.appendChild(b);
        });
      } else {
        targets.classList.add("hidden");
        cancel.classList.add("hidden");
        targets.innerHTML = "";
      }
      const nextFloor = $("btn-next-floor");
      nextFloor.classList.toggle(
        "hidden",
        state.phase !== "floor_clear" || !state.is_host
      );
      nextFloor.dataset.label = `Start floor ${state.zombie_floor + 1}`;
      const surrender = $("btn-surrender");
      const maySurrender =
        me === state.active &&
        (state.phase === "play" || state.phase === "floor_clear") &&
        !!state.players[me]?.alive;
      surrender.classList.toggle("hidden", !maySurrender);
      const tradeControls = $("survival-trade-controls");
      const tradeResponse = $("survival-trade-response");
      tradeControls.classList.toggle(
        "hidden",
        state.game_mode !== "Survival Draft" ||
          state.phase !== "play" ||
          !myTurn
      );
      tradeResponse.classList.toggle(
        "hidden",
        state.phase !== "trade_response" || !state.is_trade_recipient
      );
      if (state.game_mode === "Survival Draft" && myTurn) {
        $("trade-target").innerHTML = state.players
          .filter((player) => player.alive && player.seat !== me)
          .map(
            (player) =>
              `<option value="${player.seat}">${escapeHtml(player.name)}</option>`
          )
          .join("");
        $("trade-offered-card").innerHTML = (state.your_hand || [])
          .map(
            (card) =>
              `<option value="${card.id}">${escapeHtml(card.name || "Card")}</option>`
          )
          .join("");
      }
      if (state.phase === "trade_response" && state.is_trade_recipient) {
        const offer = state.trade_offer;
        $("trade-offer-description").textContent =
          `${offer?.from_name || "A player"} offers ${offer?.card?.name || "a card"}. ` +
          "Choose one of your cards to offer in exchange.";
        $("trade-requested-card").innerHTML = (state.your_hand || [])
          .map(
            (card) =>
              `<option value="${card.id}">${escapeHtml(card.name || "Card")}</option>`
          )
          .join("");
      }
      $("play-log").textContent = (state.log || []).join("\n");
      paintChrome();
      return;
    }

    if (state.phase === "game_over") {
      show("over");
      $("over-title").textContent =
        state.game_mode === "Zombie Tower" && state.winner === "Zombies"
          ? "Zombies win!"
          : state.winner
            ? `${state.winner} wins!`
            : "Game over";
      const elapsed = updateMatchTimer();
      const result =
        state.game_mode === "Zombie Tower" && state.winner === "Zombies"
          ? "The Zombies eliminated all players."
          : state.winner
            ? `${state.winner} won the match.`
            : "No one left standing.";
      $("over-summary").textContent =
        `${result} Match time: ${formatElapsed(elapsed)}`;
      $("over-players").innerHTML = (state.players || [])
        .map((player) => {
          const label = player.alive
            ? `${player.hp}/${player.max_hp} HP`
            : "OUT";
          const stats = (state.match_results || []).find(
            (result) => result.name === player.name
          );
          const details = [
            player.team_name ? `Team: ${player.team_name}` : "",
            player.character ? `Role: ${player.character}` : "",
            player.is_zombie ? "Zombie" : "",
            stats
              ? `Kills: ${stats.kills} · Damage: ${stats.damage}`
              : "",
          ]
            .filter(Boolean)
            .join(" · ");
          return `<li><span>${escapeHtml(player.name)}</span><span>${label}${details ? ` · ${escapeHtml(details)}` : ""}</span></li>`;
        })
        .join("");
      $("over-log").textContent = (state.log || []).join("\n");
      if (theme) {
        document.body.style.backgroundColor = state.winner
          ? theme.win_bg
          : theme.lose_bg;
      }
    }
  }

  $("deck-down").onclick = () => {
    deckSize = Math.max(3, deckSize - 1);
    syncDeckLabel();
  };
  $("deck-up").onclick = () => {
    deckSize = Math.min(20, deckSize + 1);
    syncDeckLabel();
  };
  $("match-size").onchange = setupRulesText;
  gameMode.onchange = updateModeOptions;
  standardMode.onchange = updateModeOptions;

  $("btn-host").onclick = () => send(hostPayload());
  $("btn-join").onclick = () => {
    const code = ($("room-code").value || "").trim();
    if (!/^[0-9]{6}$/.test(code)) {
      toast("Enter the six-digit room code");
      return;
    }
    send({
      action: "join",
      name: $("name").value || "Player",
      team_name: $("team-name").value || "",
      code,
    });
  };
  $("btn-start-craft").onclick = () => {
    send({ action: "start_craft", host_token: hostToken });
  };

  Object.keys(UNIQUE_META).forEach((key) => {
    const canvas = $(`pick-${key}`);
    const toggle = () => {
      if (canvas.classList.contains("disabled")) return;
      uniquePick = uniquePick === key ? null : key;
      if (uniquePick === "shield") $("dmg-slider").value = "0";
      if (uniquePick === "poison") $("dmg-slider").value = $("dmg-slider").max;
      if (UNIQUE_META[uniquePick]?.zeroBudget) $("dmg-slider").value = "0";
      if (state?.craft) syncUniquePicks(state.craft);
      else paintUniquePicks();
      updateSplitPreview();
    };
    canvas.onclick = toggle;
    canvas.onkeydown = (event) => {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        toggle();
      }
    };
    canvas.onmouseenter = () => paintUniquePicks();
    canvas.onmouseleave = () => paintUniquePicks();
  });

  $("dmg-slider").oninput = updateSplitPreview;
  $("btn-craft").onclick = () => {
    const flags = {};
    Object.entries(UNIQUE_META).forEach(([key, meta]) => {
      flags[meta.flag] = uniquePick === key;
    });
    send({
      action: "craft",
      damage: Number($("dmg-slider").value),
      ...flags,
    });
    uniquePick = null;
  };
  $("btn-finish-craft").onclick = () => send({ action: "finish_craft" });
  $("btn-role-continue").onclick = () =>
    $("role-reveal").classList.add("hidden");
  $("btn-random-deck").onclick = () => {
    if (
      state?.your_deck?.length &&
      !window.confirm("Replace your current unfinished cards with a random deck?")
    ) {
      return;
    }
    send({ action: "randomize_deck" });
  };
  $("btn-random-all").onclick = () => {
    if (window.confirm("Replace all decks with random decks and start the match?")) {
      send({ action: "randomize_all_decks" });
    }
  };
  $("btn-import-deck").onclick = () => $("deck-file").click();
  $("deck-file").onchange = async () => {
    const file = $("deck-file").files?.[0];
    if (!file) return;
    try {
      const deck = JSON.parse(await file.text());
      if (
        state?.your_deck?.length &&
        !window.confirm("Replace your current unfinished cards with this deck?")
      ) {
        return;
      }
      send({ action: "import_deck", deck });
    } catch (error) {
      toast(`Deck import failed: ${error.message || "Invalid JSON"}`);
    } finally {
      $("deck-file").value = "";
    }
  };
  $("btn-export-deck").onclick = () => send({ action: "export_deck" });
  $("btn-cancel-target").onclick = () => send({ action: "cancel_pending" });
  $("btn-auction-bid").onclick = () =>
    send({ action: "survival_bid", amount: Number($("auction-bid").value) });
  $("btn-auction-pass").onclick = () => send({ action: "survival_pass" });
  $("btn-next-floor").onclick = () => send({ action: "start_next_floor" });
  $("btn-surrender").onclick = () => {
    if (window.confirm("Surrender and leave this match?")) {
      send({ action: "surrender" });
    }
  };
  $("btn-trade-offer").onclick = () =>
    send({
      action: "survival_offer_trade",
      target: Number($("trade-target").value),
      card_id: Number($("trade-offered-card").value),
    });
  $("btn-trade-accept").onclick = () =>
    send({
      action: "survival_respond_trade",
      accept: true,
      card_id: Number($("trade-requested-card").value),
    });
  $("btn-trade-reject").onclick = () =>
    send({ action: "survival_respond_trade", accept: false });

  $("theme-pick").onchange = () => setTheme("pick", $("theme-pick").value);
  $("btn-theme-random").onclick = () => setTheme("random");
  $("btn-show-leaderboards").onclick = () => loadLeaderboards("wins");
  $("btn-leaderboard-back").onclick = () => show("home");
  document.querySelectorAll("[data-leaderboard-metric]").forEach((button) => {
    button.onclick = () => loadLeaderboards(button.dataset.leaderboardMetric);
  });
  $("btn-new-match").onclick = () => {
    clearResumeInfo();
    token = null;
    hostToken = null;
    state = null;
    syncMatchTimer();
    show("home");
    paintChrome();
  };

  setInterval(updateMatchTimer, 1000);

  document.querySelectorAll(".art-btn").forEach((btn) => {
    btn.addEventListener("mouseenter", () => paintArtButton(btn));
    btn.addEventListener("mouseleave", () => paintArtButton(btn));
  });

  window.addEventListener("resize", () => {
    applyWallpaper();
    paintChrome();
  });

  fetch("/api/host-info")
    .then((r) => r.json())
    .then((info) => {
      $("host-hint").textContent = info.hint;
    })
    .catch(() => {});

  syncDeckLabel();
  loadTheme().catch(() => toast("Could not load theme"));
  updateModeOptions();
  connect();
  show("home");
})();
