// Dependency-free deterministic behavioural harness for the interactive Q&A page.
// Usage: node _live_view_qa_page_harness.js <extracted-script.js>
// Exits 0 on all expectations pass, 1 otherwise; prints JSON results.
//
// The DOM below MIRRORS the served page (daemon/services/live_view_qa_render.py):
//   <fieldset class="question" data-question-id data-required data-answer-type>
//     <legend class="q-text">…</legend>
//     <div class="opts">… radio / checkbox / textarea …</div>
//     <div class="save-state" data-save-state>Not saved</div>
//   </fieldset>
// plus #commit-btn / #notify-btn / #committed-state / #error.
//
// The harness exercises the page's HONEST save-state machine
// (unsaved -> saving -> saved | error), the RECOMMENDED marking, the
// textarea answer lane, and the commit gate (enabled only when EVERY
// required question is answered AND saved in the client state AND the
// server's can_commit agrees).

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
// AND pre-selected (as the rendered page ships it).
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
const ssReq2 = el("div", { class: "save-state", "data-save-state": "unsaved" });
ssReq2.textContent = "Not saved";
q_req2.appendChild(optsReq2);
q_req2.appendChild(ssReq2);
questionsContainer.appendChild(q_req2);

// q_opt — OPTIONAL single question (already answered "a" on the server).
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
const ssOpt = el("div", { class: "save-state", "data-save-state": "unsaved" });
ssOpt.textContent = "Not saved";
q_opt.appendChild(optsOpt);
q_opt.appendChild(ssOpt);
questionsContainer.appendChild(q_opt);

const commitBtn = el("button", { id: "commit-btn" });
commitBtn.disabled = true;
commitBtn.textContent = "Commit answers";

const notifyBtn = el("button", { id: "notify-btn" });
notifyBtn.textContent = "Notify the creator";

const committedState = el("div", { id: "committed-state" });
committedState.hidden = true;

const errorDiv = el("div", { id: "error", class: "error" });
errorDiv.hidden = true;

const rootContainer = el("div", {});
rootContainer.appendChild(questionsContainer);
rootContainer.appendChild(commitBtn);
rootContainer.appendChild(notifyBtn);
rootContainer.appendChild(committedState);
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
};

global.document = document;
global.window = global;
global.navigator = {};
global.Event = function Event(type) {
  this.type = type;
};

// ---------- fake fetch ----------
// The server's stored answers (what /state reports).
const saved = {
  q_req: null,
  q_req2: null,
  q_opt: "a",
};
// When true, /state reports can_commit=false even though every
// required question is answered — the SERVER-DISAGREES probe.
let forceCanCommitFalse = false;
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
      // Resolve the gate captured at arm time (NOT the live answerGate,
      // which global.fetch has already nulled by the time we release).
      gate.release();
    },
  };
}
const fetchCalls = [];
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
    const requiredIds = ["q_req", "q_req2"];
    const allRequiredAnswered = requiredIds.every((id) => {
      const v = saved[id];
      return v !== null && v !== undefined && v !== "";
    });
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
    return {
      ok: true,
      status: 200,
      json: async function () {
        return {
          view_id: "v1",
          title: "T",
          questions: questions,
          required_total: 2,
          required_answered: requiredIds.filter(
            (id) =>
              saved[id] !== null && saved[id] !== undefined && saved[id] !== ""
          ).length,
          can_commit: canCommit,
          commit: {
            state: "none",
            committed_at: null,
            answer_set_hash: null,
          },
        };
      },
    };
  }
  if (method === "POST" && String(url).endsWith("/answer")) {
    // The gate holds the response so the harness can observe the
    // in-flight ("Saving…") state.
    if (answerGate) {
      const gate = answerGate;
      answerGate = null;
      await gate.promise;
    }
    let body = {};
    try {
      body = JSON.parse(opts.body);
    } catch (e) {}
    if (body.value === FAIL_VALUE) {
      return {
        ok: false,
        status: 400,
        json: async function () {
          return { error: "invalid_answer", reason: "not an option" };
        },
      };
    }
    if (
      body.value === "" ||
      body.value === undefined ||
      body.value === null ||
      (Array.isArray(body.value) && body.value.length === 0)
    ) {
      return {
        ok: false,
        status: 400,
        json: async function () {
          return { error: "invalid_answer", reason: "empty text" };
        },
      };
    }
    saved[body.question_id] = body.value;
    const requiredIds = ["q_req", "q_req2"];
    const canCommit = requiredIds.every((id) => {
      const v = saved[id];
      return v !== null && v !== undefined && v !== "";
    });
    return {
      ok: true,
      status: 200,
      json: async function () {
        return {
          ok: true,
          view_id: "v1",
          question_id: body.question_id,
          saved_at: "2026-01-01T00:00:00Z",
          answer_count: 3,
          required_total: 2,
          required_answered: requiredIds.filter(
            (id) =>
              saved[id] !== null && saved[id] !== undefined && saved[id] !== ""
          ).length,
          can_commit: canCommit,
        };
      },
    };
  }
  if (method === "POST" && String(url).endsWith("/commit")) {
    return {
      ok: true,
      status: 200,
      json: async function () {
        return {
          ok: true,
          view_id: "v1",
          committed_at: "2026-01-01T00:00:00Z",
          answer_set_hash: "hash",
          answers: [],
        };
      },
    };
  }
  if (method === "POST" && String(url).endsWith("/notify")) {
    return {
      ok: true,
      status: 200,
      json: async function () {
        return { ok: true, job_id: "j", notified_agent_id: "ari" };
      },
    };
  }
  return {
    ok: false,
    status: 404,
    json: async function () {
      return { error: "not found" };
    },
  };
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
    "hydrate: optional question text says Saved",
    saveStateTextOf("q_opt") === "Saved",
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
  check(
    "hydrate: commit button disabled (can_commit false)",
    commitBtn.disabled === true,
    ""
  );
  const initialStateCalls = fetchCalls.filter(
    (c) => c.method === "GET" && String(c.url).endsWith("/state")
  ).length;
  check("initial loadState fetched /state", initialStateCalls >= 1, "");

  // ---------- the TEXT answer lane: TYPING (input) => DEBOUNCE ----------
  // The visitor types; the save is debounced (~400 ms) so a burst of
  // keystrokes is ONE request, and the request goes out WITHOUT the
  // visitor having to blur the field.
  const answerPosts = function () {
    return fetchCalls.filter(
      (c) => c.method === "POST" && String(c.url).endsWith("/answer")
    ).length;
  };
  const answerCallsBefore = answerPosts();
  const gate = holdNextAnswer();
  textareaReq.value = "hello";
  textareaReq.dispatchEvent(new Event("input"));
  // The debounce is PENDING: nothing is on the wire yet.
  check(
    "debounce: no /answer POST before the debounce settles",
    answerPosts() === answerCallsBefore,
    "posts=" + answerPosts()
  );
  // Let the debounce elapse: the request goes out and the response is
  // HELD, so the in-flight state is observable.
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
    "saved: text says Saved",
    saveStateTextOf("q_req") === "Saved",
    "got " + saveStateTextOf("q_req")
  );
  const stateCallsAfter = fetchCalls.filter(
    (c) => c.method === "GET" && String(c.url).endsWith("/state")
  ).length;
  check(
    "positive: /state re-fetched after save",
    stateCallsAfter > initialStateCalls,
    ""
  );
  // The SECOND required question is still unsaved -> commit stays off.
  check(
    "gate: commit still disabled (one required answer outstanding)",
    commitBtn.disabled === true,
    ""
  );

  // ---------- a SECOND typing burst: the pending edit is honest ----------
  const postsBeforeBurst = answerPosts();
  textareaReq.value = "hello again";
  textareaReq.dispatchEvent(new Event("input"));
  // The edit is newer than the server's copy: the state says so at
  // once, and NOTHING is on the wire yet (the debounce is pending).
  check(
    "debounce: a pending edit reads unsaved at once",
    saveStateOf("q_req") === "unsaved",
    "got " + saveStateOf("q_req")
  );
  check(
    "debounce: a pending edit reads Not saved at once",
    saveStateTextOf("q_req") === "Not saved",
    "got " + saveStateTextOf("q_req")
  );
  check(
    "debounce: no /answer POST for the pending burst yet",
    answerPosts() === postsBeforeBurst,
    "posts=" + answerPosts()
  );
  await flush(550);
  check(
    "debounce: the burst produced exactly ONE /answer POST",
    answerPosts() === postsBeforeBurst + 1,
    "posts=" + answerPosts()
  );
  check(
    "saved: the burst's answer is saved",
    saveStateOf("q_req") === "saved",
    "got " + saveStateOf("q_req")
  );

  // ---------- the FAILURE lane ----------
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
    "failure: text says Failed to save — <reason>",
    saveStateTextOf("q_req") === "Failed to save — not an option",
    "got " + saveStateTextOf("q_req")
  );
  check(
    "failure: the textarea still holds the visitor's value",
    textareaReq.value === FAIL_VALUE,
    "got " + JSON.stringify(textareaReq.value)
  );
  check(
    "failure: commit stays disabled",
    commitBtn.disabled === true,
    ""
  );

  // ---------- the second required question (a RADIO) ----------
  radioB.checked = true;
  radioB.dispatchEvent(new Event("change"));
  await flush(80);
  check(
    "radio: the radio answer was posted",
    saved.q_req2 === "b",
    "got " + saved.q_req2
  );
  check(
    "radio: second required answer saved",
    saveStateOf("q_req2") === "saved",
    "got " + saveStateOf("q_req2")
  );
  // The failed text answer left the required text question in the
  // error state -> the gate must still be closed.
  check(
    "gate: commit disabled while a required answer failed",
    commitBtn.disabled === true,
    ""
  );

  // ---------- the gate needs EVERY required answer SAVED ----------
  textareaReq.value = "hello again";
  textareaReq.dispatchEvent(new Event("input"));
  await flush(550);
  check(
    "gate: required text answer saved again",
    saveStateOf("q_req") === "saved",
    "got " + saveStateOf("q_req")
  );
  check(
    "gate: commit ENABLED once every required answer is saved",
    commitBtn.disabled === false,
    ""
  );

  // ---------- the SERVER may disagree ----------
  forceCanCommitFalse = true;
  textareaReq.value = "hello once more";
  textareaReq.dispatchEvent(new Event("input"));
  await flush(550);
  check(
    "gate: commit disabled when the server's can_commit disagrees",
    commitBtn.disabled === true,
    ""
  );
  forceCanCommitFalse = false;
  textareaReq.value = "final";
  textareaReq.dispatchEvent(new Event("input"));
  await flush(550);
  check(
    "gate: commit re-enabled when the server agrees again",
    commitBtn.disabled === false,
    ""
  );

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
  check(
    "flush: text says Saved",
    saveStateTextOf("q_req") === "Saved",
    "got " + saveStateTextOf("q_req")
  );

  // ---------- commit flow (the gate is OPEN here) ----------
  const commitCallsBefore = fetchCalls.filter(
    (c) => c.method === "POST" && String(c.url).endsWith("/commit")
  ).length;
  commitBtn.click();
  await flush(80);
  const commitCalls = fetchCalls.filter(
    (c) => c.method === "POST" && String(c.url).endsWith("/commit")
  );
  check(
    "commit: POST /commit occurred",
    commitCalls.length === commitCallsBefore + 1,
    ""
  );
  check(
    "commit: committed-state visible",
    committedState.hidden === false &&
      committedState.textContent === "Committed",
    "hidden=" + committedState.hidden + " text=" + committedState.textContent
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
  check(
    "negative: commit disabled again",
    commitBtn.disabled === true,
    ""
  );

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
