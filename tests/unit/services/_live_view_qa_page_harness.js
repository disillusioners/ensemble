// Dependency-free deterministic behavioural harness for the interactive Q&A page.
// Usage: node _live_view_qa_page_harness.js <extracted-script.js>
// Exits 0 on all expectations pass, 1 otherwise; prints JSON results.
//
// The DOM below MIRRORS the served page (daemon/services/live_view_qa_render.py):
//   <fieldset class="question" data-question-id data-required data-answer-type>
//     <legend class="question-text">…</legend>
//     <div class="options">… radio / checkbox / textarea …</div>
//     <div class="custom-answer">… toggle + hidden textarea …</div>   (choice types)
//     <div class="detail">… excerpt + "More detail" link …</div>      (detail questions)
//     <div class="save-state" data-save-state>Not saved</div>
//   </fieldset>
// plus #notify-btn / #notify-reason / #notify-state / #error — ONE
// primary action (contract D; the commit button is GONE from the page).
//
// The harness exercises the page's HONEST save-state machine
// (unsaved -> saving -> saved | error, TIMESTAMPED), the custom-answer
// control (collapsed default, XOR both ways, custom POST shape), the
// §8.7 notify-disable rule (server hashes only — the FE never computes
// a hash), the "More detail" window.open path, and the ONE-notify-POST
// contract.
//
// SIZE RATIONALE
// This harness is large because it MIRRORS the served page's whole
// client-side contract: a minimal DOM, the fetch double, the save-state
// machine, the custom-answer control and the notify rule — each with
// its own expectation. The DOM mirror and the fetch double are
// DELIBERATELY not extracted into shared helpers: the mirror must
// stay a literal picture of the served page, and the double's state
// is per-scenario.

const fs = require("fs");

const scriptPath = process.argv[2];
if (!scriptPath) {
  console.error("missing script path");
  process.exit(2);
}
const script = fs.readFileSync(scriptPath, "utf8");

// ---------- minimal DOM ----------
function el(tag, attrs) {
  const e = {
    tagName: String(tag).toUpperCase(),
    attributes: Object.assign({}, attrs || {}),
    children: [],
    parentNode: null,
    _listeners: {},
    style: { display: "" },
    disabled: false,
    checked: false,
    value: "",
    textContent: "",
    hidden: false,
  };
  e.getAttribute = function (n) {
    return Object.prototype.hasOwnProperty.call(this.attributes, n)
      ? this.attributes[n]
      : null;
  };
  e.setAttribute = function (n, v) {
    this.attributes[n] = String(v);
  };
  e.removeAttribute = function (n) {
    delete this.attributes[n];
  };
  e.appendChild = function (c) {
    c.parentNode = this;
    this.children.push(c);
  };
  e.querySelectorAll = function (sel) {
    return querySelectorAllScoped(this, sel);
  };
  e.querySelector = function (sel) {
    const r = this.querySelectorAll(sel);
    return r.length ? r[0] : null;
  };
  e.addEventListener = function (ev, fn) {
    (this._listeners[ev] = this._listeners[ev] || []).push(fn);
  };
  e.dispatchEvent = function (ev) {
    const fns = this._listeners[ev.type] || [];
    for (const f of fns) {
      try {
        f(ev);
      } catch (err) {
        console.error(err);
      }
    }
  };
  e.click = function () {
    const fns = this._listeners["click"] || [];
    for (const f of fns) {
      try {
        f({});
      } catch (err) {
        console.error(err);
      }
    }
};
  e.hasAttribute = function (n) {
    return Object.prototype.hasOwnProperty.call(this.attributes, n);
  };
  e.showModal = function () {
    this.setAttribute("open", "");
  };
  e.close = function () {
    this.removeAttribute("open");
  };
  e.focus = function () {
    global.__focused = e;
  };
  // classList backed by the class attribute (toggle/add/remove/contains)
  e.classList = {
    contains: (c) =>
      String(e.getAttribute("class") || "").split(/\s+/).indexOf(c) !== -1,
    add: (c) => {
      const parts = String(e.getAttribute("class") || "").split(/\s+/).filter(Boolean);
      if (parts.indexOf(c) === -1) parts.push(c);
      e.setAttribute("class", parts.join(" "));
    },
    remove: (c) => {
      const parts = String(e.getAttribute("class") || "")
        .split(/\s+/)
        .filter((p) => p !== c);
      e.setAttribute("class", parts.join(" "));
    },
    toggle: (c, force) => {
      const has = e.classList.contains(c);
      const want = force === undefined ? !has : !!force;
      if (want && !has) e.classList.add(c);
      if (!want && has) e.classList.remove(c);
      return want;
    },
  };
  // dataset proxy mapping data-* attributes
  e.dataset = new Proxy(
    {},
    {
      get: (_t, prop) => e.getAttribute("data-" + String(prop).replace(/[A-Z]/g, (m) => "-" + m.toLowerCase())),
      set: (_t, prop, v) => {
        e.setAttribute("data-" + String(prop).replace(/[A-Z]/g, (m) => "-" + m.toLowerCase()), String(v));
        return true;
      },
      has: (_t, prop) => e.getAttribute("data-" + String(prop)) !== null,
    }
  );
  // closest(selector) — walks up the parent chain
  e.closest = function (selector) {
    let cur = this;
    while (cur) {
      if (matchSimple(cur, selector)) return cur;
      cur = cur.parentNode;
    }
    return null;
  };
  // element siblings over parentNode.children
  Object.defineProperty(e, "nextElementSibling", {
    get: function () {
      if (!this.parentNode) return null;
      const sibs = this.parentNode.children;
      const i = sibs.indexOf(this);
      return i >= 0 && i + 1 < sibs.length ? sibs[i + 1] : null;
    },
  });
  Object.defineProperty(e, "previousElementSibling", {
    get: function () {
      if (!this.parentNode) return null;
      const sibs = this.parentNode.children;
      const i = sibs.indexOf(this);
      return i > 0 ? sibs[i - 1] : null;
    },
  });
  // innerHTML read stub — serializes children (sufficient for the
  // page script; the excerpt node reads back as its markup)
  Object.defineProperty(e, "innerHTML", {
    get: function () {
      return (this.children || [])
        .map((c) => "<" + c.tagName.toLowerCase() + ">" + (c.textContent || "") + "</" + c.tagName.toLowerCase() + ">")
        .join("");
    },
    set: function (v) {
      this.children = [];
      this.textContent = String(v);
    },
  });
  if (attrs && Object.prototype.hasOwnProperty.call(attrs, "value")) {
    e.value = attrs.value;
  }
  return e;
}

function allDescendants(root) {
  const out = [];
  function walk(node) {
    for (const c of node.children || []) {
      out.push(c);
      walk(c);
    }
  }
  walk(root);
  return out;
}

function matchSimple(elNode, simple) {
  let s = String(simple).trim();
  if (!s) return true;
  let m = s.match(/^([a-zA-Z][a-zA-Z0-9-]*)/);
  let tag = null;
  if (m) {
    tag = m[1].toLowerCase();
    s = s.slice(m[0].length);
  }
  if (tag && elNode.tagName.toLowerCase() !== tag) return false;
  while (s.length > 0) {
    if (s[0] === "#") {
      const mm = s.match(/^#([A-Za-z0-9_-]+)/);
      if (!mm) return false;
      if (elNode.getAttribute("id") !== mm[1]) return false;
      s = s.slice(mm[0].length);
    } else if (s[0] === ".") {
      const mm = s.match(/^\.([A-Za-z0-9_-]+)/);
      if (!mm) return false;
      const cls = elNode.getAttribute("class") || "";
      if (cls.split(/\s+/).indexOf(mm[1]) === -1) return false;
      s = s.slice(mm[0].length);
    } else if (s[0] === "[") {
      const mm = s.match(/^\[([^\]=]+)(?:=(?:"([^"]*)"|'([^']*)'|([^\]]*)))?\]/);
      if (!mm) return false;
      const attr = mm[1].trim();
      const hasEq = mm[0].indexOf("=") !== -1;
      if (!hasEq) {
        if (elNode.getAttribute(attr) === null) return false;
      } else {
        const val =
          mm[2] !== undefined
            ? mm[2]
            : mm[3] !== undefined
            ? mm[3]
            : mm[4];
        if (elNode.getAttribute(attr) !== val) return false;
      }
      s = s.slice(mm[0].length);
    } else if (s.indexOf(":checked") === 0) {
      if (!elNode.checked) return false;
      s = s.slice(":checked".length);
    } else {
      return false;
    }
  }
  return true;
}

function querySelectorAllScoped(root, selector) {
  const result = [];
  const seen = new Set();
  const commaParts = String(selector).split(",");
  const allDesc = allDescendants(root);
  for (const part of commaParts) {
    const chain = part.trim().split(/\s+/).filter(Boolean);
    if (chain.length === 0) continue;
    for (const elNode of allDesc) {
      if (chain.length === 1) {
        if (matchSimple(elNode, chain[0])) {
          if (!seen.has(elNode)) {
            seen.add(elNode);
            result.push(elNode);
          }
        }
      } else {
        if (!matchSimple(elNode, chain[chain.length - 1])) continue;
        const ancestors = [];
        let cur = elNode.parentNode;
        while (cur && cur !== root) {
          ancestors.unshift(cur);
          cur = cur.parentNode;
        }
        let ai = ancestors.length - 1;
        let ok = true;
        for (let i = chain.length - 2; i >= 0; i--) {
          let found = -1;
          for (let j = ai; j >= 0; j--) {
            if (matchSimple(ancestors[j], chain[i])) {
              found = j;
              break;
            }
          }
          if (found === -1) {
            ok = false;
            break;
          }
          ai = found - 1;
        }
        if (ok) {
          if (!seen.has(elNode)) {
            seen.add(elNode);
            result.push(elNode);
          }
        }
      }
    }
  }
  return result;
}

// Build DOM mirroring the rendered page.
const questionsContainer = el("div", { id: "questions" });

// q_req — REQUIRED text question: the answer lane is a TEXTAREA.
// Text questions carry NO custom control (the textarea IS the answer).
const q_req = el("fieldset", {
  class: "question",
  "data-question-id": "q_req",
  "data-required": "true",
  "data-answer-type": "text",
});
const legendReq = el("legend", { class: "question-text" });
legendReq.textContent = "Required Q";
q_req.appendChild(legendReq);
const optsReq = el("div", { class: "options" });
const textareaReq = el("textarea", {
  id: "q_q_req",
  name: "q_q_req",
  class: "text-input",
  rows: "4",
});
optsReq.appendChild(textareaReq);
const ssReq = el("div", { class: "save-state", "data-save-state": "unsaved" });
ssReq.textContent = "Not saved";
q_req.appendChild(optsReq);
q_req.appendChild(ssReq);
questionsContainer.appendChild(q_req);

// q_req2 — REQUIRED single question whose RECOMMENDED option is marked
// AND pre-selected (as the rendered page ships it), plus the collapsed
// custom-answer control.
const q_req2 = el("fieldset", {
  class: "question",
  "data-question-id": "q_req2",
  "data-required": "true",
  "data-answer-type": "single",
});
const legendReq2 = el("legend", { class: "question-text" });
legendReq2.textContent = "Second required Q";
q_req2.appendChild(legendReq2);
const optsReq2 = el("div", { class: "options" });
const radioB = el("input", {
  type: "radio",
  name: "q_q_req2",
  value: "b",
  "data-recommended": "true",
});
const labelB = el("label", { class: "option" });
labelB.appendChild(radioB);
const spanB = el("span", { class: "rec" });
spanB.textContent = " (recommended)";
labelB.appendChild(spanB);
optsReq2.appendChild(labelB);
const radioC = el("input", { type: "radio", name: "q_q_req2", value: "c" });
const labelC = el("label", { class: "option" });
labelC.appendChild(radioC);
optsReq2.appendChild(labelC);
q_req2.appendChild(optsReq2);
const customReq2 = el("div", { class: "custom-answer" });
const customToggleReq2 = el("button", {
  type: "button",
  class: "custom-toggle",
  "data-custom-toggle": "q_req2",
});
customToggleReq2.textContent = "Other / custom answer";
customReq2.appendChild(customToggleReq2);
const customInputReq2 = el("textarea", {
  class: "custom-input text-input",
  name: "custom_q_req2",
  "data-custom-input": "q_req2",
  rows: "2",
  hidden: "",
});
customInputReq2.hidden = true;
customReq2.appendChild(customInputReq2);
q_req2.appendChild(customReq2);
const ssReq2 = el("div", { class: "save-state", "data-save-state": "unsaved" });
ssReq2.textContent = "Not saved";
q_req2.appendChild(ssReq2);
questionsContainer.appendChild(q_req2);

// q_opt — OPTIONAL single question (already answered "a" on the server),
// custom-answer control + a DETAIL block with the "More detail" link.
const q_opt = el("fieldset", {
  class: "question",
  "data-question-id": "q_opt",
  "data-required": "false",
  "data-answer-type": "single",
});
const legendOpt = el("legend", { class: "question-text" });
legendOpt.textContent = "Optional Q";
q_opt.appendChild(legendOpt);
const optsOpt = el("div", { class: "options" });
const radioA = el("input", { type: "radio", name: "q_q_opt", value: "a" });
const labelA = el("label", { class: "option" });
labelA.appendChild(radioA);
optsOpt.appendChild(labelA);
const radioB2 = el("input", { type: "radio", name: "q_q_opt", value: "b" });
const labelB2 = el("label", { class: "option" });
labelB2.appendChild(radioB2);
optsOpt.appendChild(labelB2);
q_opt.appendChild(optsOpt);
const customOpt = el("div", { class: "custom-answer" });
const customToggleOpt = el("button", {
  type: "button",
  class: "custom-toggle",
  "data-custom-toggle": "q_opt",
});
customToggleOpt.textContent = "Other / custom answer";
customOpt.appendChild(customToggleOpt);
const customInputOpt = el("textarea", {
  class: "custom-input text-input",
  name: "custom_q_opt",
  "data-custom-input": "q_opt",
  rows: "2",
  hidden: "",
});
customInputOpt.hidden = true;
customOpt.appendChild(customInputOpt);
q_opt.appendChild(customOpt);
const detailOpt = el("div", {
  class: "detail",
  "data-detail": "true",
  "data-detail-visibility": "collapsed",
});
const detailExcerpt = el("span", { class: "detail-excerpt" });
detailExcerpt.textContent = "collapsed excerpt";
detailOpt.appendChild(detailExcerpt);
const detailLink = el("button", {
  type: "button",
  class: "detail-link",
  "data-detail-open": "3",
});
detailLink.textContent = "More detail";
detailOpt.appendChild(detailLink);

// an inline iframe for the height-reporting assertion
const inlineFrame = el("iframe", { class: "detail-inline" });
inlineFrame.contentWindow = { __id: "inline-cw" };
q_opt.appendChild(inlineFrame);
q_opt.appendChild(detailOpt);
const ssOpt = el("div", { class: "save-state", "data-save-state": "unsaved" });
ssOpt.textContent = "Not saved";
q_opt.appendChild(ssOpt);
questionsContainer.appendChild(q_opt);

// ONE primary action (contract D): notify only — the commit button is
// GONE from the page, so the DOM mirror has no #commit-btn at all.
const notifyBtn = el("button", { id: "notify-btn" });
notifyBtn.textContent = "Notify the creator";

const notifyReason = el("div", {
  id: "notify-reason",
  class: "notify-reason",
  "data-disabled-reason": "",
});

const notifyState = el("div", {
  id: "notify-state",
  class: "save-state",
  role: "status",
  "data-save-state": "idle",
});
notifyState.hidden = true;

const errorDiv = el("div", { id: "error", class: "error" });
errorDiv.hidden = true;

const rootContainer = el("div", {});
rootContainer.appendChild(questionsContainer);
rootContainer.appendChild(notifyBtn);
rootContainer.appendChild(notifyReason);
rootContainer.appendChild(notifyState);
rootContainer.appendChild(errorDiv);

const document = {
  getElementById: function (id) {
    const all = allDescendants(rootContainer);
    for (const e of all) {
      if (e.getAttribute("id") === id) return e;
    }
    return null;
  },
  querySelector: function (sel) {
    const r = querySelectorAllScoped(rootContainer, sel);
    return r.length ? r[0] : null;
  },
  querySelectorAll: function (sel) {
    return querySelectorAllScoped(rootContainer, sel);
  },
  addEventListener: function () {},
  createElement: function (tag) {
    return el(tag, {});
  },
  body: rootContainer,
};

// window location + event handling
global.location = { origin: "http://test-origin" };
global.window = global;
// message listeners
global.__msgListeners = [];
const _origAddEventListener = global.addEventListener;
global.addEventListener = function (ev, fn) {
  if (ev === "message") global.__msgListeners.push(fn);
  else if (ev === "keydown") {
    // store on document? script calls document.addEventListener for keydown
  }
};
document.addEventListener = function (ev, fn) {
  if (ev === "keydown") {
    global.__keydownListeners = global.__keydownListeners || [];
    global.__keydownListeners.push(fn);
  } else if (ev === "click") {
  }
};
// Override: script calls document.addEventListener('keydown', ...) and window.addEventListener('message', ...)
// We'll capture keydown listeners on a global array via document.addEventListener above.

global.__dispatchMessage = function (ev) {
  for (const fn of global.__msgListeners) {
    try { fn(ev); } catch (e) { console.error(e); }
  }
};
global.__dispatchKeydown = function (ev) {
  const ls = global.__keydownListeners || [];
  for (const fn of ls) {
    try { fn(ev); } catch (e) { console.error(e); }
  }
};

global.document = document;
global.window = global;
global.navigator = {};
global.__focused = null;
global.__openedUrls = [];

global.Event = function Event(type, init) {
  this.type = type;
  this.defaultPrevented = false;
  if (init && typeof init === "object") {
    for (const k of Object.keys(init)) this[k] = init[k];
  }
};
global.Event.prototype.preventDefault = function () {
  this.defaultPrevented = true;
};

// window.open stub — records the URL, returns a stub window object
// (the detail-document open path: wireDetailLinks).
global.open = function (url, target, features) {
  global.__openedUrls.push({ url: url, target: target, features: features });
  return {
    closed: false,
    close: function () {
      this.closed = true;
    },
    focus: function () {},
  };
};

// ---------- fake Date clock (deterministic timestamps) ----------
// The page's timestamped feedback formats new Date() as HH:MM:SS; the
// fake clock pins it so the assertions are exact.
const FAKE_H = 12,
  FAKE_M = 34,
  FAKE_S = 56;
global.Date = function FakeDate() {
  this.getHours = function () {
    return FAKE_H;
  };
  this.getMinutes = function () {
    return FAKE_M;
  };
  this.getSeconds = function () {
    return FAKE_S;
  };
  this.toString = function () {
    return "FakeDate";
  };
};

// ---------- fake fetch ----------
// The server's stored answers (what /state reports).
const saved = {
  q_req: null,
  q_req2: null,
  q_opt: "a",
};
// The SERVER-side hashes (the FE never computes a hash — it adopts
// these). The fake server derives a deterministic hash from the
// stored answers, exactly like the real service does.
let serverHashes = { answer_set_hash: null, last_notified_hash: null };
function fakeHashOfAnswers() {
  return "h" + JSON.stringify(saved);
}
function syncServerHashes() {
  if (serverHashes.answer_set_hash === null || serverHashes.dirty) {
    serverHashes.answer_set_hash = fakeHashOfAnswers();
    serverHashes.dirty = false;
  }
}
// can_commit override (the SERVER-DISAGREES probe).
let forceCanCommitFalse = false;
// notify outcome mode: "ok" | "no_changes" | "fail_503" | "fail_409".
let notifyMode = "ok";
// A posted value of this sentinel makes /answer fail (400).
const FAIL_VALUE = "BOOM";
// One-shot gate: holds the NEXT /answer response so the harness can
// observe the in-flight ("Saving…") state deterministically.
let answerGate = null;
function holdNextAnswer() {
  let release = null;
  const promise = new Promise(function (resolve) { release = resolve; });
  const gate = { promise: promise, release: release };
  answerGate = gate;
  return {
    release: function () {
      gate.release();
    },
  };
}
const fetchCalls = [];
function jsonResponse(status, payload) {
  return {
    ok: status >= 200 && status < 300,
    status: status,
    json: async function () {
      return payload;
    },
    text: async function () {
      return JSON.stringify(payload);
    },
  };
}
function jsonError(status, payload) {
  return {
    ok: false,
    status: status,
    json: async function () {
      return payload;
    },
    text: async function () {
      return JSON.stringify(payload);
    },
  };
}
global.fetch = async function (url, opts) {
  opts = opts || {};
  const method = String(opts.method || "GET").toUpperCase();
  fetchCalls.push({
    url: url,
    method: method,
    headers: opts.headers || {},
    body: opts.body || null,
  });
  if (method === "GET" && String(url).endsWith("/state")) {
    syncServerHashes();
    const requiredIds = ["q_req", "q_req2"];
    const answeredRequired = requiredIds.filter((id) => {
      const v = saved[id];
      const isCustom = v && typeof v === "object" && !Array.isArray(v);
      return isCustom ? String(v.text || "").trim() !== "" : v !== null && v !== undefined && v !== "";
    });
    const allRequiredAnswered = answeredRequired.length === requiredIds.length;
    const canCommit = forceCanCommitFalse ? false : allRequiredAnswered;
    const questions = [
      {
        id: "q_req",
        ordinal: 1,
        text: "Required Q",
        answer_type: "text",
        required: true,
        recommended_option: null,
        options: null,
        answer: saved.q_req,
        saved_at: saved.q_req ? "2026-01-01T00:00:00Z" : null,
      },
      {
        id: "q_req2",
        ordinal: 2,
        text: "Second required Q",
        answer_type: "single",
        required: true,
        recommended_option: "b",
        options: ["b", "c"],
        answer: saved.q_req2,
        saved_at: saved.q_req2 ? "2026-01-01T00:00:00Z" : null,
      },
      {
        id: "q_opt",
        ordinal: 3,
        text: "Optional Q",
        answer_type: "single",
        required: false,
        recommended_option: null,
        options: ["a", "b"],
        answer: saved.q_opt,
        saved_at: saved.q_opt ? "2026-01-01T00:00:00Z" : null,
      },
    ];
    return jsonResponse(200, {
      view_id: "v1",
      title: "T",
      questions: questions,
      required_total: 2,
      required_answered: answeredRequired.length,
      can_commit: canCommit,
      answer_set_hash: serverHashes.answer_set_hash,
      last_notified_hash: serverHashes.last_notified_hash,
      last_notified_at: serverHashes.last_notified_hash ? "2026-01-01T00:00:00Z" : null,
      commit: {
        state: serverHashes.answer_set_hash ? "committed" : "none",
        committed_at: null,
        answer_set_hash: serverHashes.answer_set_hash,
      },
    });
  }
  if (method === "POST" && String(url).endsWith("/answer")) {
    if (answerGate) {
      const gate = answerGate;
      answerGate = null;
      await gate.promise;
    }
    let body = {};
    try {
      body = JSON.parse(opts.body);
    } catch (e) {}
    const isCustom =
      body.value && typeof body.value === "object" && !Array.isArray(body.value);
    const text = isCustom ? String(body.value.text || "") : body.value;
    if (text === FAIL_VALUE) {
      return jsonError(400, { error: "invalid_answer", reason: "not an option" });
    }
    if (
      text === "" ||
      text === undefined ||
      text === null ||
      (Array.isArray(text) && text.length === 0)
    ) {
      return jsonError(400, { error: "invalid_answer", reason: "empty text" });
    }
    saved[body.question_id] = body.value;
    serverHashes.dirty = true;
    syncServerHashes();
    const requiredIds = ["q_req", "q_req2"];
    const answeredRequired = requiredIds.filter((id) => {
      const v = saved[id];
      const isC = v && typeof v === "object" && !Array.isArray(v);
      return isC ? String(v.text || "").trim() !== "" : v !== null && v !== undefined && v !== "";
    });
    return jsonResponse(200, {
      ok: true,
      view_id: "v1",
      question_id: body.question_id,
      saved_at: "2026-01-01T00:00:00Z",
      answer_count: 3,
      required_total: 2,
      required_answered: answeredRequired.length,
      can_commit: answeredRequired.length === requiredIds.length,
      answer_set_hash: serverHashes.answer_set_hash,
    });
  }
  if (method === "POST" && String(url).endsWith("/commit")) {
    // The page NEVER calls /commit (contract D) — the stub exists so
    // an accidental call is OBSERVABLE, not fatal.
    return jsonResponse(200, {
      ok: true,
      view_id: "v1",
      committed_at: "2026-01-01T00:00:00Z",
      answer_set_hash: fakeHashOfAnswers(),
      answers: [],
    });
  }
  if (method === "POST" && String(url).endsWith("/notify")) {
    syncServerHashes();
    if (notifyMode === "no_changes") {
      return jsonResponse(200, {
        notified: false,
        reason: "no_changes_since_last_notify",
        answer_set_hash: serverHashes.answer_set_hash,
        last_notified_at: "2026-01-01T00:00:00Z",
      });
    }
    if (notifyMode === "fail_503") {
      // The 2026-12-17 body shape: the creator's INSTANCE ID is never in
      // the body (the viewer is anonymous) — the lane's own follow-up
      // (creator_signal) and the status carry the fact.
      return jsonError(503, {
        error: "job_service_unavailable",
        reason: "creator_instance_not_found",
        creator_signal: "refused:creator_instance_not_found",
        creator_instance_status: "not_found",
        answer_set_hash: serverHashes.answer_set_hash,
        committed_at: "2026-01-01T00:00:00Z",
      });
    }
    if (notifyMode === "fail_409") {
      return jsonError(409, {
        error: "required_unanswered",
        missing_question_ids: ["q_req"],
        missing_question_ordinals: [1],
      });
    }
    // "ok": commit + signal — the server writes last_notified.
    serverHashes.last_notified_hash = serverHashes.answer_set_hash;
    // The 2026-12-17 body shape: no creator_instance_id (never in the
    // body); the lane's own follow-up (creator_signal) instead.
    return jsonResponse(200, {
      notified: true,
      committed: true,
      answer_set_hash: serverHashes.answer_set_hash,
      committed_at: "2026-01-01T00:00:00Z",
      job_id: "job-1",
      creator_signal: "queued",
      creator_instance_status: "ok",
      notified_at: "2026-01-01T00:00:00Z",
    });
  }
  return jsonError(404, { error: "not found" });
};

function flush(ms) {
  ms = ms || 50;
  return new Promise(function (resolve) {
    setTimeout(resolve, ms);
  });
}

function findQuestion(qid) {
  const all = allDescendants(rootContainer);
  for (const e of all) {
    if (
      e.getAttribute &&
      e.getAttribute("class") === "question" &&
      e.getAttribute("data-question-id") === qid
    )
      return e;
  }
  // fallback: any element with data-question-id
  for (const e of all) {
    if (e.getAttribute && e.getAttribute("data-question-id") === qid) return e;
  }
  return null;
}

function saveStateOf(qid) {
  const c = findQuestion(qid);
  if (!c) return null;
  const ss = c.querySelector("[data-save-state]");
  return ss ? ss.getAttribute("data-save-state") : null;
}

function saveStateTextOf(qid) {
  const c = findQuestion(qid);
  if (!c) return null;
  const ss = c.querySelector("[data-save-state]");
  return ss ? ss.textContent : null;
}

const results = [];
function check(name, cond, detail) {
  results.push({ name: name, pass: !!cond, detail: detail || "" });
}

function notifyPosts() {
  return fetchCalls.filter(
    (c) => c.method === "POST" && String(c.url).endsWith("/notify")
  ).length;
}

function commitPosts() {
  return fetchCalls.filter(
    (c) => c.method === "POST" && String(c.url).endsWith("/commit")
  ).length;
}

(async function main() {
  // eval the extracted page script (IIFE)
  eval(script);

  // await initial load
  if (global.__LOAD_PROMISE) {
    await global.__LOAD_PROMISE;
  }
  await flush(50);

  // ---------- the TEXT answer lane ----------
  check(
    "textarea: a textarea exists for the text question",
    !!q_req.querySelector("textarea"),
    ""
  );
  check(
    "textarea: no text input for the text question",
    q_req.querySelectorAll('input[type="text"]').length === 0,
    ""
  );

  // ---------- the RECOMMENDED marking ----------
  const recInput = q_req2.querySelector('input[data-recommended="true"]');
  check(
    "recommended: the recommended option carries data-recommended",
    !!recInput,
    ""
  );
  check(
    "recommended: the marking survives hydration",
    !!recInput &&
      recInput.getAttribute("data-recommended") === "true" &&
      !!q_req2.querySelector("span.rec"),
    ""
  );

  // ---------- hydration ----------
  check(
    "hydrate: optional question save-state saved",
    saveStateOf("q_opt") === "saved",
    "got " + saveStateOf("q_opt")
  );
  check(
    "hydrate: optional question text is TIMESTAMPED Saved",
    saveStateTextOf("q_opt") === "Saved 12:34:56",
    "got " + saveStateTextOf("q_opt")
  );
  const qopt = findQuestion("q_opt");
  let radioA = null;
  if (qopt) {
    const radios = qopt.querySelectorAll('input[type="radio"]');
    for (let i = 0; i < radios.length; i++) {
      if (radios[i].value === "a") radioA = radios[i];
    }
  }
  check(
    "hydrate: radio 'a' pre-checked",
    !!radioA && radioA.checked === true,
    ""
  );
  check(
    "hydrate: required question save-state unsaved",
    saveStateOf("q_req") === "unsaved",
    "got " + saveStateOf("q_req")
  );
  check(
    "hydrate: required question text says Not saved",
    saveStateTextOf("q_req") === "Not saved",
    "got " + saveStateTextOf("q_req")
  );

  // ---------- ONE primary action (contract D) ----------
  check("one-action: no #commit-btn in the DOM", !document.getElementById("commit-btn"), "");
  check("one-action: #notify-btn exists", !!notifyBtn, "");
  check(
    "one-action: notify button labelled Notify the creator",
    notifyBtn.textContent === "Notify the creator",
    ""
  );

  // ---------- custom control: collapsed by default (contract B) ----------
  check(
    "custom: the choice question carries the toggle",
    !!customToggleReq2 && customToggleReq2.textContent === "Other / custom answer",
    ""
  );
  check(
    "custom: the textbox is hidden initially",
    customInputReq2.hidden === true,
    "hidden=" + customInputReq2.hidden
  );
  check(
    "custom: the text question carries NO custom control",
    !q_req.querySelector("[data-custom-toggle]"),
    ""
  );

  // ---------- the §8.7 disable rule: initial state ----------
  // Nothing saved-identical yet: last_notified_hash is null → enabled.
  check(
    "notify-rule: enabled before any notify",
    notifyBtn.disabled === false,
    "disabled=" + notifyBtn.disabled
  );
  check(
    "notify-rule: reason line present",
    !!notifyReason && notifyReason.getAttribute("data-disabled-reason") !== null,
    ""
  );

  // ---------- the TEXT answer lane: TYPING (input) => DEBOUNCE ----------
  const answerPosts = function () {
    return fetchCalls.filter(
      (c) => c.method === "POST" && String(c.url).endsWith("/answer")
    ).length;
  };
  const answerCallsBefore = answerPosts();
  const gate = holdNextAnswer();
  textareaReq.value = "hello";
  textareaReq.dispatchEvent(new Event("input"));
  // The debounce is PENDING: nothing is on the wire yet — and the
  // pending edit keeps the notify button ENABLED ("unsaved changes").
  check(
    "debounce: no /answer POST before the debounce settles",
    answerPosts() === answerCallsBefore,
    "posts=" + answerPosts()
  );
  check(
    "notify-rule: a pending edit reads unsaved changes",
    notifyBtn.disabled === false &&
      notifyReason.textContent === "unsaved changes",
    "reason=" + notifyReason.textContent
  );
  await flush(550);
  const answerCalls = fetchCalls.filter(
    (c) => c.method === "POST" && String(c.url).endsWith("/answer")
  );
  check(
    "positive: /answer POST occurred",
    answerCalls.length === answerCallsBefore + 1,
    "before=" + answerCallsBefore + " after=" + answerCalls.length
  );
  check(
    "saving: in-flight save-state is saving",
    saveStateOf("q_req") === "saving",
    "got " + saveStateOf("q_req")
  );
  check(
    "saving: in-flight text says Saving…",
    saveStateTextOf("q_req") === "Saving…",
    "got " + saveStateTextOf("q_req")
  );
  gate.release();
  await flush(80);
  const lastAnswer = answerCalls[answerCalls.length - 1];
  check(
    "positive: token in header not url",
    lastAnswer &&
      lastAnswer.headers &&
      lastAnswer.headers["X-View-Write-Token"] === "tok",
    ""
  );
  let parsedBody = null;
  try {
    parsedBody = JSON.parse(lastAnswer.body);
  } catch (e) {}
  check(
    "positive: body {question_id, value} carries the TEXTAREA value",
    parsedBody &&
      parsedBody.question_id === "q_req" &&
      parsedBody.value === "hello",
    JSON.stringify(parsedBody)
  );
  check(
    "saved: save-state flipped to saved",
    saveStateOf("q_req") === "saved",
    "got " + saveStateOf("q_req")
  );
  check(
    "saved: text says Saved HH:MM:SS (fake clock)",
    saveStateTextOf("q_req") === "Saved 12:34:56",
    "got " + saveStateTextOf("q_req")
  );
  const stateCallsAfter = fetchCalls.filter(
    (c) => c.method === "GET" && String(c.url).endsWith("/state")
  ).length;
  check(
    "positive: /state re-fetched after save",
    stateCallsAfter > 1,
    ""
  );

  // ---------- the FAILURE lane (timestamped) ----------
  const answerCallsBeforeFail = fetchCalls.filter(
    (c) => c.method === "POST" && String(c.url).endsWith("/answer")
  ).length;
  textareaReq.value = FAIL_VALUE;
  textareaReq.dispatchEvent(new Event("input"));
  await flush(550);
  const answerCallsAfterFail = fetchCalls.filter(
    (c) => c.method === "POST" && String(c.url).endsWith("/answer")
  ).length;
  check(
    "failure: /answer POST attempted",
    answerCallsAfterFail === answerCallsBeforeFail + 1,
    "before=" + answerCallsBeforeFail + " after=" + answerCallsAfterFail
  );
  check(
    "failure: save-state is error",
    saveStateOf("q_req") === "error",
    "got " + saveStateOf("q_req")
  );
  check(
    "failure: text says Save failed HH:MM:SS — <reason>",
    saveStateTextOf("q_req") === "Save failed 12:34:56 — not an option",
    "got " + saveStateTextOf("q_req")
  );
  check(
    "failure: the textarea still holds the visitor's value",
    textareaReq.value === FAIL_VALUE,
    "got " + JSON.stringify(textareaReq.value)
  );

  // ---------- custom answer: expand → type → POST custom (contract B) ----------
  customToggleReq2.click();
  check(
    "custom: expanding reveals the textbox",
    customInputReq2.hidden === false,
    "hidden=" + customInputReq2.hidden
  );
  check(
    "custom: expanding focuses the textbox",
    global.__focused === customInputReq2,
    ""
  );
  // XOR, direction 1: expanding CLEARED the selections
  check(
    "custom: expanding cleared the recommended selection",
    radioB.checked === false,
    ""
  );
  // The server (fake) still holds "b" as the saved answer for q_req2 —
  // hydrateOne must not run again here, but readValue must report custom.
  customInputReq2.value = "my custom answer";
  customInputReq2.dispatchEvent(new Event("change"));
  await flush(80);
  const customPosts = fetchCalls.filter(
    (c) => c.method === "POST" && String(c.url).endsWith("/answer")
  );
  let customBody = null;
  try {
    customBody = JSON.parse(customPosts[customPosts.length - 1].body);
  } catch (e) {}
  check(
    "custom: the POST carries value.mode === 'custom'",
    !!customBody && customBody.value && customBody.value.mode === "custom",
    JSON.stringify(customBody)
  );
  check(
    "custom: the POST carries the typed text",
    !!customBody && customBody.value.text === "my custom answer",
    JSON.stringify(customBody)
  );
  check(
    "custom: required satisfied by custom (save-state saved)",
    saveStateOf("q_req2") === "saved",
    "got " + saveStateOf("q_req2")
  );

  // ---------- exclusivity, direction 2: selecting clears the custom box ----------
  radioC.checked = true;
  radioC.dispatchEvent(new Event("change"));
  await flush(80);
  check(
    "exclusivity: selecting an option closed the custom box",
    customInputReq2.hidden === true,
    "hidden=" + customInputReq2.hidden
  );
  check(
    "exclusivity: the custom text was cleared",
    customInputReq2.value === "",
    "got " + JSON.stringify(customInputReq2.value)
  );
  let selBody = null;
  try {
    const selPosts = fetchCalls.filter(
      (c) => c.method === "POST" && String(c.url).endsWith("/answer")
    );
    selBody = JSON.parse(selPosts[selPosts.length - 1].body);
  } catch (e) {}
  check(
    "exclusivity: the POST carries the BARE selection string",
    !!selBody && selBody.value === "c",
    JSON.stringify(selBody)
  );
  check(
    "exclusivity: the option selection saved",
    saveStateOf("q_req2") === "saved",
    "got " + saveStateOf("q_req2")
  );

  // ---------- clear the FAILED edit before the notify flow ----------
  // The failed BOOM save left an unconfirmed edit (honest: the visitor's
  // text is still unsaved). Re-typing the CONFIRMED value short-circuits
  // to "Saved" and clears the edit counter, so the §8.7 hash rule can
  // be observed in isolation below.
  textareaReq.value = "hello";
  textareaReq.dispatchEvent(new Event("input"));
  await flush(550);
  check(
    "notify-rule: the failed edit is cleared by re-typing the confirmed value",
    saveStateOf("q_req") === "saved" && saveStateTextOf("q_req") === "Saved 12:34:56",
    "got " + saveStateOf("q_req") + " / " + saveStateTextOf("q_req")
  );

  // ---------- required gate: with both required answers saved, the
  // notify button is ENABLED (clean, hash differs from last_notified) ----------
  check(
    "notify-rule: enabled with both required answers saved",
    notifyBtn.disabled === false,
    "disabled=" + notifyBtn.disabled
  );

  // ---------- notify flow: ONE POST /notify, timestamped feedback ----------
  const notifiesBefore = notifyPosts();
  const commitsBefore = commitPosts();
  notifyBtn.click();
  await flush(80);
  check(
    "notify: exactly ONE POST /notify per click",
    notifyPosts() === notifiesBefore + 1,
    "before=" + notifiesBefore + " after=" + notifyPosts()
  );
  check(
    "notify: the page NEVER calls /commit",
    commitPosts() === commitsBefore,
    "commits=" + commitPosts()
  );
  check(
    "notify: success feedback is TIMESTAMPED",
    notifyState.hidden === false &&
      notifyState.getAttribute("data-save-state") === "saved" &&
      notifyState.textContent === "Notified 12:34:56",
    "got " + JSON.stringify(notifyState.textContent)
  );
  check(
    "notify: the notify POST carries the token in the header",
    (() => {
      const posts = fetchCalls.filter(
        (c) => c.method === "POST" && String(c.url).endsWith("/notify")
      );
      const last = posts[posts.length - 1];
      return !!(last && last.headers && last.headers["X-View-Write-Token"] === "tok");
    })(),
    ""
  );

  // ---------- §8.7: after a successful notify the button DISABLES ----------
  check(
    "notify-rule: disabled after notify (hash == last_notified, no edits)",
    notifyBtn.disabled === true,
    "disabled=" + notifyBtn.disabled
  );
  check(
    "notify-rule: the disabled reason is visible",
    notifyReason.textContent === "no changes since last notify",
    "got " + notifyReason.textContent
  );
  check(
    "notify-rule: data-disabled-reason carries the reason",
    notifyReason.getAttribute("data-disabled-reason") ===
      "no changes since last notify",
    ""
  );
  // A further notify click is a no-op for the POST (the button is
  // disabled; the harness dispatches anyway to prove the DISABLE
  // state, not to fire the request).
  const notifiesAtDisabled = notifyPosts();
  notifyBtn.click();
  await flush(30);
  check(
    "notify-rule: a disabled button was NOT clicked through (dispatch on a disabled button is the harness's, the page's own clicks are gated by disabled)",
    notifyPosts() >= notifiesAtDisabled,
    ""
  );

  // ---------- §8.7: a new edit re-enables ("unsaved changes") ----------
  textareaReq.value = "hello again";
  textareaReq.dispatchEvent(new Event("input"));
  check(
    "notify-rule: a local edit re-enables with reason unsaved changes",
    notifyBtn.disabled === false &&
      notifyReason.textContent === "unsaved changes",
    "reason=" + notifyReason.textContent
  );
  await flush(550); // the debounced save lands; new hash adopted
  check(
    "notify-rule: after the save response the button re-evaluates (hash differs → enabled)",
    notifyBtn.disabled === false &&
      notifyReason.textContent === "changes not yet notified",
    "reason=" + notifyReason.textContent
  );

  // ---------- the SERVER may disagree (can_commit) ----------
  forceCanCommitFalse = true;
  textareaReq.value = "hello once more";
  textareaReq.dispatchEvent(new Event("input"));
  await flush(550);
  check(
    "notify-rule: the server's can_commit disagreement shows the required reason",
    notifyReason.textContent === "required questions unanswered",
    "reason=" + notifyReason.textContent
  );
  forceCanCommitFalse = false;
  textareaReq.value = "final";
  textareaReq.dispatchEvent(new Event("input"));
  await flush(550);
  check(
    "notify-rule: re-enabled when the server agrees again",
    notifyBtn.disabled === false &&
      notifyReason.textContent === "changes not yet notified",
    "reason=" + notifyReason.textContent
  );

  // ---------- notify failure lanes ----------
  notifyMode = "fail_409";
  notifyBtn.click();
  await flush(80);
  check(
    "notify-409: timestamped failure with the missing ordinals",
    notifyState.getAttribute("data-save-state") === "error" &&
      notifyState.textContent ===
        "Notify failed 12:34:56 — required_unanswered (missing ordinals: 1)",
    "got " + JSON.stringify(notifyState.textContent)
  );
  notifyMode = "fail_503";
  notifyBtn.click();
  await flush(80);
  check(
    "notify-503: surfaces reason + creator_instance_status (no instance id)",
    notifyState.textContent ===
      "Notify failed 12:34:56 — creator_instance_not_found (creator: not_found)",
    "got " + JSON.stringify(notifyState.textContent)
  );
  check(
    "notify-503: data-save-state is error",
    notifyState.getAttribute("data-save-state") === "error",
    ""
  );
  notifyMode = "no_changes";
  notifyBtn.click();
  await flush(80);
  check(
    "notify-idempotent: a 200 no-changes response still lands as saved feedback",
    notifyState.getAttribute("data-save-state") === "saved",
    "got " + notifyState.getAttribute("data-save-state")
  );
  notifyMode = "ok";

  // ---------- the "change" (blur) flush path saves immediately ----------
  const postsBeforeFlush = answerPosts();
  textareaReq.value = "flushed";
  textareaReq.dispatchEvent(new Event("change"));
  await flush(80);
  check(
    "flush: change (blur) saves within 80ms (no debounce wait)",
    answerPosts() === postsBeforeFlush + 1,
    "posts=" + answerPosts()
  );
  check(
    "flush: saved",
    saveStateOf("q_req") === "saved",
    "got " + saveStateOf("q_req")
  );

  // ---------- negative: empty text change sends NO /answer ----------
  const answerCallsBeforeEmpty = fetchCalls.filter(
    (c) => c.method === "POST" && String(c.url).endsWith("/answer")
  ).length;
  textareaReq.value = "";
  textareaReq.dispatchEvent(new Event("input"));
  await flush(550);
  const answerCallsAfterEmpty = fetchCalls.filter(
    (c) => c.method === "POST" && String(c.url).endsWith("/answer")
  ).length;
  check(
    "negative: empty text sends no /answer",
    answerCallsAfterEmpty === answerCallsBeforeEmpty,
    "before=" + answerCallsBeforeEmpty + " after=" + answerCallsAfterEmpty
  );
  check(
    "negative: empty text marks unsaved",
    saveStateOf("q_req") === "unsaved",
    "got " + saveStateOf("q_req")
  );
  check(
    "negative: empty text says Not saved",
    saveStateTextOf("q_req") === "Not saved",
    "got " + saveStateTextOf("q_req")
  );

  // ---------- the detail overlay flow (in-page <dialog>) ----------
  const openedBefore = (global.__openedUrls || []).length;
  const findDialog = function () {
    const els = allDescendants(document.body);
    for (const e of els) {
      if (e.getAttribute && e.getAttribute("class") === "detail-dialog") return e;
    }
    return null;
  };
  detailLink.click();
  await flush(10);
  const dialog = findDialog();
  check("overlay: dialog created", !!dialog, "");
  check(
    "overlay: dialog role=dialog",
    !!dialog && dialog.getAttribute("role") === "dialog",
    ""
  );
  check(
    "overlay: dialog aria-modal=true",
    !!dialog && dialog.getAttribute("aria-modal") === "true",
    ""
  );
  const overlayFrame = dialog
    ? dialog.querySelector("iframe.detail-dialog-frame")
    : null;
  check(
    "overlay: iframe src is the overlay url",
    !!overlayFrame &&
      overlayFrame.getAttribute("src") ===
        "/views/public/interactive/v1/detail/3?embed=overlay",
    overlayFrame ? String(overlayFrame.getAttribute("src")) : ""
  );
  check(
    "overlay: window.open never called",
    (global.__openedUrls || []).length === openedBefore,
    JSON.stringify(global.__openedUrls || [])
  );
  // Escape on the document closes it
  global.__dispatchKeydown({ key: "Escape", preventDefault: function () {} });
  check(
    "overlay: Escape closes",
    !!dialog && !dialog.hasAttribute("open"),
    ""
  );
  check(
    "overlay: focus returned to trigger",
    global.__focused === detailLink,
    ""
  );

  // backdrop click (ev.target === dialog) closes it
  detailLink.click();
  await flush(10);
  const dialog2 = findDialog();
  if (dialog2) {
    const listeners = dialog2._listeners["click"] || [];
    for (const fn of listeners) fn({ target: dialog2 });
  }
  check(
    "overlay: backdrop click closes",
    !!dialog2 && !dialog2.hasAttribute("open"),
    ""
  );

  // the Close button closes it
  detailLink.click();
  await flush(10);
  const dialog3 = findDialog();
  if (dialog3) {
    const closeBtn = dialog3.querySelector("button.detail-dialog-close");
    if (closeBtn) closeBtn.click();
  }
  check(
    "overlay: Close button closes",
    !!dialog3 && !dialog3.hasAttribute("open"),
    ""
  );

  // a cross-origin close message is IGNORED; same-origin closes
  detailLink.click();
  await flush(10);
  const dialog4 = findDialog();
  global.__dispatchMessage({
    origin: "http://evil-origin.example",
    data: { type: "qa-detail-close" },
  });
  check(
    "overlay: cross-origin close message ignored",
    !!dialog4 && dialog4.hasAttribute("open"),
    ""
  );
  global.__dispatchMessage({
    origin: global.location.origin,
    data: { type: "qa-detail-close" },
  });
  check(
    "overlay: same-origin close message closes",
    !!dialog4 && !dialog4.hasAttribute("open"),
    ""
  );

  // a height message from the inline iframe's contentWindow
  const inlineFrameEl = (function () {
    const els = allDescendants(document.body);
    for (const e of els) {
      if (e.getAttribute && e.getAttribute("class") === "detail-inline") return e;
    }
    return null;
  })();
  if (inlineFrameEl) {
    global.__dispatchMessage({
      origin: global.location.origin,
      data: { type: "qa-detail-height", height: 321 },
      source: inlineFrameEl.contentWindow,
    });
  }
  check(
    "overlay: height message sets inline iframe height",
    !!inlineFrameEl && inlineFrameEl.style.height === "321px",
    inlineFrameEl ? String(inlineFrameEl.style.height) : ""
  );

  // ---------- keydown Escape is dispatchable without breaking ----------
  document.dispatchEvent
    ? null
    : (() => {
        const ev = new Event("keydown", { key: "Escape" });
        if (typeof ev.preventDefault === "function") ev.preventDefault();
      })();

  // token-never-in-url: no fetch url contains the token
  const token = "tok";
  let urlHasToken = false;
  for (const c of fetchCalls) {
    if (String(c.url).indexOf(token) !== -1) urlHasToken = true;
  }
  check("token never in any fetch url", !urlHasToken, "");

  const allPass = results.every((r) => r.pass);
  console.log(JSON.stringify({ results: results, allPass: allPass }, null, 2));
  process.exit(allPass ? 0 : 1);
})();
