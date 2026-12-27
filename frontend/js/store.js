/**
 * Tiny observable store holding real-time WIREDESK stream state and UI preferences.
 * Views subscribe to updates and render incrementally without touching the server state.
 */

const listeners = new Set();

const state = {
  connected: false,
  settings: {
    mode: "archive",
    running: true,
    scenario: "quiet",
    speed: 1,
    k: 3,
    edition: 1,
    errors: [],
    live: {
      phase: "uncalibrated",
      collected_flows: 0,
      min_flows: 300,
      target_seconds: 90,
      elapsed_seconds: 0,
      iface: "",
      capturing: false,
      thresholds: { local_if: 0, local_ae: 0 },
      baseline_models: [],
    },
  },
  models: [],
  baselineModels: [],
  interfaces: [],
  thresholds: {},
  modelScoreHistory: {},
  flashingModels: {},
  totals: { flows: 0, flagged: 0, incidents: 0 },
  perModelVotes: {},
  categoryCounts: {},
  topTalkers: [],
  conditions: "FAIR",
  flaggedPct60s: 0,
  meanLatencyMs: 0,
  headline: "Setting the type…",
  deck: "Connecting to the wire.",
  series: [],
  tickerFlows: [],
  incidents: [],
  selectedIncidentId: null,
  chartWindowSec: 300,
  results: null,
  dependencies: [],
};

function notify(reason = "update") {
  for (const fn of listeners) {
    fn(state, reason);
  }
}

export function getState() {
  return state;
}

export function subscribe(fn) {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

export function setConnection(connected) {
  if (state.connected === connected) return;
  state.connected = connected;
  notify("connection");
}

export function setChartWindow(seconds) {
  state.chartWindowSec = Number(seconds);
  notify("window");
}

export function selectIncident(id) {
  state.selectedIncidentId = id == null ? null : Number(id);
  notify("drawer");
}

export function setResults(results) {
  state.results = results;
  notify("results");
}

export function setInterfaces(interfaces) {
  state.interfaces = Array.isArray(interfaces) ? interfaces : [];
  notify("interfaces");
}

export function applyHello(msg) {
  if (msg.settings) {
    state.settings = {
      ...state.settings,
      ...msg.settings,
      live: { ...state.settings.live, ...(msg.settings.live || {}) },
    };
  }
  if (msg.live) {
    state.settings.live = { ...state.settings.live, ...msg.live };
  }
  if (Array.isArray(msg.models)) state.models = msg.models;
  if (Array.isArray(msg.baseline_models)) {
    state.baselineModels = msg.baseline_models;
  } else if (msg.live && Array.isArray(msg.live.baseline_models)) {
    state.baselineModels = msg.live.baseline_models;
  }
  if (msg.thresholds) state.thresholds = msg.thresholds;
  if (msg.totals) state.totals = { ...msg.totals };
  if (msg.per_model_votes) state.perModelVotes = { ...msg.per_model_votes };
  if (msg.category_counts) state.categoryCounts = { ...msg.category_counts };
  if (Array.isArray(msg.top_talkers)) state.topTalkers = msg.top_talkers;
  if (msg.conditions) state.conditions = msg.conditions;
  if (typeof msg.flagged_pct_60s === "number") state.flaggedPct60s = msg.flagged_pct_60s;
  if (typeof msg.mean_latency_ms === "number") state.meanLatencyMs = msg.mean_latency_ms;
  if (msg.headline) state.headline = msg.headline;
  if (msg.deck) state.deck = msg.deck;
  if (Array.isArray(msg.dependencies)) state.dependencies = msg.dependencies;

  if (Array.isArray(msg.series_15m)) {
    state.series = msg.series_15m.slice(-900);
  } else if (Array.isArray(msg.series_60s)) {
    state.series = msg.series_60s;
  }

  state.modelScoreHistory = {};
  for (const m of [...state.models, ...state.baselineModels]) {
    state.modelScoreHistory[m.id] = [];
  }

  if (Array.isArray(msg.recent_flows)) {
    state.tickerFlows = msg.recent_flows.slice(-40);
    for (const f of msg.recent_flows.slice(-40)) {
      if (f.scores) {
        for (const [mid, val] of Object.entries(f.scores)) {
          if (!state.modelScoreHistory[mid]) state.modelScoreHistory[mid] = [];
          state.modelScoreHistory[mid].push(Number(val));
        }
      }
    }
  } else {
    state.tickerFlows = [];
  }

  if (Array.isArray(msg.incidents)) {
    state.incidents = msg.incidents.slice(0, 60);
  }
  notify("hello");
}

export function applyStatus(msg) {
  const prevMode = state.settings.mode;
  const nextMode = msg.mode ?? state.settings.mode;
  const nextLive = msg.live
    ? { ...state.settings.live, ...msg.live }
    : state.settings.live;

  if (msg.live && Array.isArray(msg.live.baseline_models)) {
    state.baselineModels = msg.live.baseline_models;
  }

  state.settings = {
    mode: nextMode,
    running: typeof msg.running === "boolean" ? msg.running : state.settings.running,
    scenario: msg.scenario ?? state.settings.scenario,
    speed: msg.speed ?? state.settings.speed,
    k: msg.k ?? state.settings.k,
    edition: msg.edition ?? state.settings.edition,
    errors: Array.isArray(msg.errors) ? msg.errors : [],
    live: nextLive,
  };

  if (nextMode !== prevMode) {
    state.tickerFlows = [];
    state.incidents = [];
    state.series = [];
    state.modelScoreHistory = {};
    state.flashingModels = {};
    state.selectedIncidentId = null;
  }
  notify("status");
}

export function applyFlows(msg) {
  const flows = Array.isArray(msg.flows) ? msg.flows : [];
  if (flows.length === 0) return;

  state.tickerFlows = state.tickerFlows.concat(flows).slice(-40);

  const nowMs = Date.now();
  const flashed = {};
  for (const flow of flows) {
    if (flow.scores) {
      for (const [mid, val] of Object.entries(flow.scores)) {
        if (!state.modelScoreHistory[mid]) state.modelScoreHistory[mid] = [];
        state.modelScoreHistory[mid].push(Number(val));
        if (state.modelScoreHistory[mid].length > 40) {
          state.modelScoreHistory[mid].shift();
        }
      }
    }
    if (flow.votes) {
      for (const [mid, voted] of Object.entries(flow.votes)) {
        if (voted) flashed[mid] = nowMs + 600;
      }
    }
  }
  state.flashingModels = { ...state.flashingModels, ...flashed };
  notify("flows");
}

export function applyTick(msg) {
  const sec = Math.floor(Number(msg.t || Date.now() / 1000));
  const flowsPerS = Number(msg.flows_per_s || 0);
  const flaggedPerS = Number(msg.flagged_per_s || 0);

  if (msg.totals && Number(msg.totals.flows || 0) === 0 && Number(state.totals.flows || 0) > 0) {
    state.series = [];
    state.tickerFlows = [];
    state.modelScoreHistory = {};
    state.flashingModels = {};
  }
  if (msg.totals && Number(msg.totals.incidents || 0) === 0 && state.incidents.length > 0) {
    state.incidents = [];
    state.selectedIncidentId = null;
  }

  if (state.series.length > 0) {
    const last = state.series[state.series.length - 1];
    if (last.t === sec) {
      last.flows = flowsPerS;
      last.flagged = flaggedPerS;
    } else if (sec > last.t) {
      // Fill any quiet gap seconds up to 15 minutes max.
      const gap = Math.min(sec - last.t - 1, 60);
      for (let g = 1; g <= gap; g += 1) {
        state.series.push({ t: last.t + g, flows: 0, flagged: 0 });
      }
      state.series.push({ t: sec, flows: flowsPerS, flagged: flaggedPerS });
      if (state.series.length > 900) {
        state.series = state.series.slice(-900);
      }
    }
  } else {
    state.series.push({ t: sec, flows: flowsPerS, flagged: flaggedPerS });
  }

  if (msg.totals) state.totals = { ...msg.totals };
  if (msg.per_model_votes) state.perModelVotes = { ...msg.per_model_votes };
  if (msg.category_counts) state.categoryCounts = { ...msg.category_counts };
  if (Array.isArray(msg.top_talkers)) state.topTalkers = msg.top_talkers;
  if (msg.conditions) state.conditions = msg.conditions;
  if (typeof msg.flagged_pct_60s === "number") state.flaggedPct60s = msg.flagged_pct_60s;
  if (typeof msg.mean_latency_ms === "number") state.meanLatencyMs = msg.mean_latency_ms;
  if (typeof msg.edition === "number") state.settings.edition = msg.edition;
  if (msg.live) {
    state.settings.live = { ...state.settings.live, ...msg.live };
    if (Array.isArray(msg.live.baseline_models)) {
      state.baselineModels = msg.live.baseline_models;
    }
  }
  if (msg.headline) state.headline = msg.headline;
  if (msg.deck) state.deck = msg.deck;

  notify("tick");
}

export function applyIncident(msg) {
  const inc = msg.incident;
  if (!inc) return;
  const idx = state.incidents.findIndex((item) => item.id === inc.id);
  if (idx >= 0) {
    state.incidents[idx] = inc;
  } else {
    state.incidents.unshift(inc);
    if (state.incidents.length > 60) {
      state.incidents.length = 60;
    }
  }
  notify("incident");
}
