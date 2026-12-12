// sophiAI human agent console. Text from the API only ever goes into the page with
// textContent, never innerHTML, so customer text cannot inject HTML or scripts (XSS).
// The token lives in sessionStorage only: gone when the tab closes, never in the URL.

const POLL_MS = 5000;
const LABELS = { customer: "Customer", sophiai: "sophiAI", human_agent: "Human agent" };
const STATUS = {
  human: "waiting for your reply",
  ai: "sophiAI is handling it",
  closed: "closed",
};
const state = { openId: null, handoffId: null, sending: false };
const drafts = {}; // unsent replies by conversation id, so one customer never gets another's
const $ = (id) => document.getElementById(id);

class OfflineError extends Error {}

async function api(path, body) {
  const options = { headers: { "X-Console-Token": sessionStorage.getItem("consoleToken") || "" } };
  if (body !== undefined) {
    options.method = "POST";
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(body);
  }
  const response = await fetch(path, options).catch(() => {
    throw new OfflineError("Can't reach the server. Check the conversation before you send again.");
  });
  const data = await response.json().catch(() => ({}));
  if (response.status === 401) logout("Wrong console token.");
  if (!response.ok) {
    const known = response.status < 500 && typeof data.detail === "string";
    throw new Error(known ? data.detail : "Something went wrong on the server. Please try again.");
  }
  return data;
}

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

// Message text with paragraphs and **bold** shown as <strong>. Still only text nodes, no HTML parsing.
function richText(className, text) {
  const node = el("div", className);
  for (const paragraph of text.split(/\n{2,}/)) {
    const p = el("p");
    paragraph.split(/\*\*(.+?)\*\*/).forEach((part, i) => {
      if (part) p.append(i % 2 ? el("strong", "", part) : part);
    });
    node.append(p);
  }
  return node;
}

function waited(seconds) {
  const minutes = Math.floor(seconds / 60);
  if (minutes < 1) return `${seconds} s`;
  if (minutes < 60) return `${minutes} min`;
  if (minutes < 24 * 60) return `${Math.floor(minutes / 60)} h ${minutes % 60} min`;
  return `${Math.floor(minutes / (24 * 60))} d ${Math.floor(minutes / 60) % 24} h`;
}

// "refund_request" as "Refund request"
function readable(name) {
  const words = name.replaceAll("_", " ");
  return words[0].toUpperCase() + words.slice(1);
}

// Redraws a list only when its data changed. The page polls every 5 s, and redrawing the same
// content would lose the agent's text selection and make screen readers read it all again.
const drawn = {};
function changed(name, data) {
  const key = JSON.stringify([state.openId, data]);
  if (drawn[name] === key) return false;
  drawn[name] = key;
  return true;
}

function renderQueue(queue) {
  const focused = document.activeElement.dataset?.conversation; // the redraw would lose it
  const items = queue.map((item) => {
    const button = el("button", "queue-item");
    button.type = "button";
    button.dataset.conversation = item.conversation_id;
    button.setAttribute("aria-current", String(item.conversation_id === state.openId));
    const top = el("span", "queue-top");
    top.append(el("strong", "", item.customer_name || "Unknown customer"));
    const wait = el("span", "wait");
    wait.append(el("span", "visually-hidden", "waiting "), waited(item.waiting_seconds));
    top.append(wait);
    const preview = item.preview.length < 120 ? item.preview : `${item.preview}…`; // cut by the API
    button.append(top, el("span", "badge", readable(item.reason)), el("span", "preview", preview));
    button.addEventListener("click", () => open(item.conversation_id));
    const li = el("li");
    li.append(button);
    if (item.conversation_id === focused) queueMicrotask(() => button.focus({ preventScroll: true }));
    return li;
  });
  $("queue").replaceChildren(...items);
  if (!queue.length) {
    $("queue").append(el("li", "muted", "Nobody is waiting. New cases appear here by themselves."));
  }
  if (!state.openId && $("conv-empty")) {
    $("conv-empty").textContent = queue.length
      ? "Pick a case from the queue to read the conversation and reply. The longest wait is at the top."
      : "The queue is empty. sophiAI is handling every open conversation.";
  }
}

function messageNode(message) {
  if (message.sender === "system") {
    return el("p", "note", message.text.replace(/^\[([^]*)\]$/, "$1")); // without the [ ]
  }
  const node = el("div", `bubble ${message.sender}`);
  node.append(el("span", "sender", LABELS[message.sender]), richText("text", message.text));
  if (message.tools.length) {
    const chips = el("ul", "chips");
    chips.setAttribute("aria-label", "Tools sophiAI used");
    for (const tool of message.tools) chips.append(el("li", "chip", tool));
    node.append(chips);
  }
  return node;
}

function renderSummary(handoff) {
  const box = $("summary");
  if (!handoff) return box.replaceChildren(el("p", "muted", "No handoff in this conversation."));
  const reason = el("p", "badge", readable(handoff.reason));
  const parts = Object.entries(handoff.parts);
  if (parts.every(([, value]) => !value)) {
    return box.replaceChildren(reason, el("p", "text", handoff.summary)); // not in the 4-part format
  }
  const list = el("dl", "summary");
  for (const [label, value] of parts) {
    const wants = label === "Customer wants" ? "wants" : "";
    list.append(el("dt", "", label), el("dd", wants, value || "Not stated"));
  }
  box.replaceChildren(reason, list);
}

function renderTrace(trace) {
  $("trace").replaceChildren(...trace.map((step) => {
    const escalation = step.type === "escalation" || step.tool_name === "escalate_to_human";
    const model = step.type === "llm_call";
    const li = el("li", escalation ? "escalation" : model ? "model" : "");
    li.append(el("span", "step", model ? "Model call" : step.tool_name || readable(step.type)));
    li.append(el("span", "time", step.latency_ms === null ? "" : `${step.latency_ms} ms`));
    li.append(el("span", "result", (step.result_summary || "").slice(0, 140)));
    return li;
  }));
  const sum = (key) => trace.reduce((total, step) => total + (step[key] || 0), 0);
  $("totals").textContent = trace.length
    ? `Total: ${sum("latency_ms")} ms · ${sum("input_tokens")} in / ${sum("output_tokens")} out ` +
      `tokens · about ${sum("estimated_cost_eur").toFixed(4)} EUR`
    : "";
}

function renderConversation(detail) {
  const { customer } = detail;
  $("conv-title").textContent = `${customer.name} (${customer.account_number})`;
  $("conv-customer").textContent =
    `${customer.plan || "No active plan"} · ${customer.city} · ${STATUS[detail.status] || detail.status}`;
  $("reply-form").hidden = false;
  $("reply-label").textContent = `Reply to ${customer.name} as a human agent`;
  const box = $("conv-messages");
  const atBottom = box.scrollHeight - box.scrollTop - box.clientHeight < 40;
  if (changed("messages", detail.messages)) box.replaceChildren(...detail.messages.map(messageNode));
  if (atBottom) box.scrollTop = box.scrollHeight;

  const human = detail.status === "human";
  state.handoffId = detail.handoff?.status === "waiting" ? detail.handoff.id : null;
  for (const id of ["reply", "send-reply", "return"]) $(id).disabled = !human;
  $("resolve").disabled = !state.handoffId;
  if (changed("summary", detail.handoff)) renderSummary(detail.handoff);
  if (changed("trace", detail.trace)) renderTrace(detail.trace);
}

async function refresh() {
  const [stats, queue] = await Promise.all([
    api("/api/console/stats"),
    api("/api/console/handoffs?status=waiting"),
  ]);
  $("stat-today").textContent = stats.conversations_today;
  $("stat-ai").textContent =
    stats.resolved_by_ai_pct === null ? "–" : `${stats.resolved_by_ai_pct}%`;
  $("stat-waiting").textContent = stats.waiting_for_human;
  renderQueue(queue);
  if (state.openId) renderConversation(await api(`/api/console/conversations/${state.openId}`));
  $("conversation").removeAttribute("aria-busy");
  $("offline").hidden = true;
}

function showError(error) {
  $("conversation").removeAttribute("aria-busy");
  $("console-error").textContent = error.message;
}

// A refresh nobody asked for failed: one notice that the next good refresh takes away.
function showPollError(error) {
  if (error instanceof OfflineError) $("offline").hidden = false;
  else showError(error);
}

function open(conversationId) {
  if (state.openId !== conversationId) {
    // Until the new case is drawn the old one is still on screen: no reply may be sent from it.
    $("conversation").setAttribute("aria-busy", "true");
    for (const id of ["reply", "send-reply", "return", "resolve"]) $(id).disabled = true;
    drafts[state.openId] = $("reply").value;
    $("reply").value = drafts[conversationId] || "";
  }
  state.openId = conversationId;
  $("console-error").textContent = "";
  refresh().then(() => {
    $("conv-messages").scrollTop = $("conv-messages").scrollHeight;
  }, showPollError);
}

// Runs a console action, then reloads everything. Returns true if it worked.
async function act(path, body = {}) {
  try {
    await api(path, body);
    $("console-error").textContent = "";
    await refresh();
    return true;
  } catch (error) {
    showError(error);
    return false;
  }
}

$("reply-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const text = $("reply").value.trim();
  if (!text || state.sending) return; // a double click must not send the reply twice
  const id = state.openId;
  state.sending = true;
  $("send-reply").textContent = "Sending…";
  const sent = await act(`/api/console/conversations/${id}/reply`, { text });
  state.sending = false;
  $("send-reply").textContent = "Send";
  if (!sent) return;
  if (id === state.openId) $("reply").value = "";
  else drafts[id] = ""; // the agent opened another case meanwhile
});
$("return").addEventListener("click", () => {
  act(`/api/console/conversations/${state.openId}/return-to-ai`);
});
$("resolve").addEventListener("click", () => act(`/api/console/handoffs/${state.handoffId}/resolve`));

function showApp() {
  $("login").hidden = true;
  $("app").hidden = false;
  refresh().catch(showPollError);
}

function logout(message = "") {
  sessionStorage.removeItem("consoleToken");
  state.openId = null;
  $("app").hidden = true;
  $("login").hidden = false;
  $("login-error").textContent = message;
}

$("login-form").addEventListener("submit", (event) => {
  event.preventDefault();
  sessionStorage.setItem("consoleToken", $("token").value);
  $("token").value = "";
  showApp();
});
$("logout").addEventListener("click", () => logout());

if (sessionStorage.getItem("consoleToken")) showApp();
setInterval(() => {
  if (!$("app").hidden) refresh().catch(showPollError);
}, POLL_MS);
