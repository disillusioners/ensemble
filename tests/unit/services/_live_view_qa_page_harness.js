// Dependency-free deterministic behavioural harness for the interactive Q&A page.
// Usage: node _live_view_qa_page_harness.js <extracted-script.js>
// Exits 0 on all expectations pass, 1 otherwise; prints JSON results.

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

// required text question (unanswered)
const q1 = el("div", {
  class: "question",
  "data-question-id": "q_req",
  "data-required": "true",
  "data-answer-type": "text",
});
const opts1 = el("div", { class: "options" });
const input1 = el("input", {
  type: "text",
  name: "q_q_req",
  id: "q_q_req",
  class: "text-input",
});
opts1.appendChild(input1);
const ss1 = el("div", { class: "save-state", "data-save-state": "unsaved" });
ss1.textContent = "Not saved";
q1.appendChild(opts1);
q1.appendChild(ss1);
questionsContainer.appendChild(q1);

// optional single question (answered 'a' in /state)
const q2 = el("div", {
  class: "question",
  "data-question-id": "q_opt",
  "data-required": "false",
  "data-answer-type": "single",
});
const opts2 = el("div", { class: "options" });
for (const v of ["a", "b"]) {
  const label = el("label", { class: "option" });
  const inp = el("input", { type: "radio", name: "q_q_opt", value: v });
  label.appendChild(inp);
  const t = el("span", {});
  t.textContent = " " + v;
  label.appendChild(t);
  opts2.appendChild(label);
}
const ss2 = el("div", { class: "save-state", "data-save-state": "unsaved" });
ss2.textContent = "Not saved";
q2.appendChild(opts2);
q2.appendChild(ss2);
questionsContainer.appendChild(q2);

const commitBtn = el("button", { id: "commit-btn" });
commitBtn.disabled = true;
commitBtn.textContent = "Commit answers";

const notifyBtn = el("button", { id: "notify-btn" });
notifyBtn.textContent = "Notify the creator";

const committedState = el("div", { id: "committed-state" });
committedState.style.display = "none";

const errorDiv = el("div", { id: "error", class: "error" });
errorDiv.style.display = "none";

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
let answeredValue = null;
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
    const canCommit = answeredValue !== null && answeredValue !== "";
    const questions = [
      {
        id: "q_req",
        ordinal: 1,
        text: "Required Q",
        answer_type: "text",
        required: true,
        recommended_option: null,
        options: null,
        answer: answeredValue,
        saved_at: answeredValue ? "2026-01-01T00:00:00Z" : null,
      },
      {
        id: "q_opt",
        ordinal: 2,
        text: "Optional Q",
        answer_type: "single",
        required: false,
        recommended_option: null,
        options: ["a", "b"],
        answer: "a",
        saved_at: "2026-01-01T00:00:00Z",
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
          required_total: 1,
          required_answered: canCommit ? 1 : 0,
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
    let body = {};
    try {
      body = JSON.parse(opts.body);
    } catch (e) {}
    if (
      body.value === "" ||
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
    answeredValue = body.value;
    return {
      ok: true,
      status: 200,
      json: async function () {
        return {
          ok: true,
          view_id: "v1",
          question_id: body.question_id,
          saved_at: "2026-01-01T00:00:00Z",
          answer_count: 1,
          required_total: 1,
          required_answered: 1,
          can_commit: true,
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

  // --- hydration assertions ---
  check(
    "hydrate: optional question save-state saved",
    saveStateOf("q_opt") === "saved",
    "got " + saveStateOf("q_opt")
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
    "hydrate: commit button disabled (can_commit false)",
    commitBtn.disabled === true,
    ""
  );
  const initialStateCalls = fetchCalls.filter(
    (c) => c.method === "GET" && String(c.url).endsWith("/state")
  ).length;
  check("initial loadState fetched /state", initialStateCalls >= 1, "");

  // --- positive: change on required text input ---
  const qreq = findQuestion("q_req");
  const textInput = qreq.querySelector('input[type="text"]');
  textInput.value = "hello";
  const answerCallsBefore = fetchCalls.filter(
    (c) => c.method === "POST" && String(c.url).endsWith("/answer")
  ).length;
  textInput.dispatchEvent(new Event("change"));
  await flush(80);
  const answerCalls = fetchCalls.filter(
    (c) => c.method === "POST" && String(c.url).endsWith("/answer")
  );
  check(
    "positive: /answer POST occurred",
    answerCalls.length === answerCallsBefore + 1,
    "before=" + answerCallsBefore + " after=" + answerCalls.length
  );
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
    "positive: body {question_id, value}",
    parsedBody &&
      parsedBody.question_id === "q_req" &&
      parsedBody.value === "hello",
    JSON.stringify(parsedBody)
  );
  check(
    "positive: save-state flipped to saved",
    saveStateOf("q_req") === "saved",
    "got " + saveStateOf("q_req")
  );
  const stateCallsAfter = fetchCalls.filter(
    (c) => c.method === "GET" && String(c.url).endsWith("/state")
  ).length;
  check(
    "positive: /state re-fetched after save",
    stateCallsAfter > initialStateCalls,
    ""
  );
  check(
    "positive: commit button enabled (can_commit true)",
    commitBtn.disabled === false,
    ""
  );

  // --- negative: empty text change sends NO /answer ---
  const answerCallsBeforeEmpty = fetchCalls.filter(
    (c) => c.method === "POST" && String(c.url).endsWith("/answer")
  ).length;
  textInput.value = "";
  textInput.dispatchEvent(new Event("change"));
  await flush(80);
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

  // --- commit flow ---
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
    committedState.style.display === "block" &&
      committedState.textContent === "Committed",
    "display=" + committedState.style.display + " text=" + committedState.textContent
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
