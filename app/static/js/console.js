// sophiAI human agent console. Text from the API only ever goes into the page with
// textContent, never innerHTML, so customer text cannot inject HTML or scripts (XSS).
// The token lives in sessionStorage only: gone when the tab closes, never in the URL.

const POLL_MS = 5000;
const LABELS = { customer: "Customer", sophiai: "sophiAI", human_agent: "Human agent" };
const state = { openId: null, handoffId: null };
const $ = (id) => document.getElementById(id);

async function api(path, body) {
  const options = { headers: { "X-Console-Token": sessionStorage.getItem("consoleToken") || "" } };
  if (body !== undefined) {
    options.method = "POST";
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(body);
  }
  const response = await fetch(path, options);
  const data = await response.json().catch(() => ({}));
  if (response.status === 401) logout("Wrong console token.");
  if (!response.ok) {
    throw new Error(typeof data.detail === "string" ? data.detail : "Something went wrong.");
  }
  return data;
}

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

// Message text with **bold** shown as <strong>. Still only text nodes, no HTML parsing.
function richText(className, text) {
  const node = el("p", className);
  text.split(/\*\*(.+?)\*\*/).forEach((part, i) => {
    if (part) node.append(i % 2 ? el("strong", "", part) : part);
  });
  return node;
}

function waited(seconds) {
  return seconds < 60 ? `${seconds} s` : `${Math.floor(seconds / 60)} min`;
}

function renderQueue(queue) {
  const items = queue.map((item) => {
    const button = el("button", "queue-item");
    button.type = "button";
    button.setAttribute("aria-current", String(item.conversation_id === state.openId));
    const top = el("span", "queue-top");
    top.append(el("strong", "", item.customer_name || "Unknown customer"));
    top.append(el("span", "wait", `waiting ${waited(item.waiting_seconds)}`));
    button.append(top, el("span", "badge", item.reason.replaceAll("_", " ")));
    button.append(el("span", "preview", item.preview));
    button.addEventListener("click", () => open(item.conversation_id));
    const li = el("li");
    li.append(button);
    return li;
  });
  $("queue").replaceChildren(...items);
  if (!queue.length) $("queue").append(el("li", "muted", "Nobody is waiting."));
}

function messageNode(message) {
  if (message.sender === "system") return el("p", "note", message.text);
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
  const parts = Object.entries(handoff.parts);
  if (parts.every(([, value]) => !value)) {
    return box.replaceChildren(el("p", "text", handoff.summary)); // not in the 4-part format
  }
  const list = el("dl", "summary");
  for (const [label, value] of parts) list.append(el("dt", "", label), el("dd", "", value || "—"));
  box.replaceChildren(list);
}

function renderTrace(trace) {
  $("trace").replaceChildren(...trace.map((step) => {
    const escalation = step.type === "escalation" || step.tool_name === "escalate_to_human";
    const li = el("li", escalation ? "escalation" : "");
    li.append(el("strong", "", step.tool_name || step.type.replace("_", " ")));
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
    `${customer.plan || "No active plan"} · ${customer.city} · status: ${detail.status}`;
  const box = $("conv-messages");
  const atBottom = box.scrollHeight - box.scrollTop - box.clientHeight < 40;
  box.replaceChildren(...detail.messages.map(messageNode));
  if (atBottom) box.scrollTop = box.scrollHeight;

  const human = detail.status === "human";
  state.handoffId = detail.handoff?.status === "waiting" ? detail.handoff.id : null;
  for (const id of ["reply", "send-reply", "return"]) $(id).disabled = !human;
  $("resolve").disabled = !state.handoffId;
  renderSummary(detail.handoff);
  renderTrace(detail.trace);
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
}

function showError(error) {
  $("console-error").textContent = error.message;
}

function open(conversationId) {
  state.openId = conversationId;
  $("console-error").textContent = "";
  refresh().then(() => {
    $("conv-messages").scrollTop = $("conv-messages").scrollHeight;
  }, showError);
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
  if (!text) return;
  if (await act(`/api/console/conversations/${state.openId}/reply`, { text })) $("reply").value = "";
});
$("return").addEventListener("click", () => {
  act(`/api/console/conversations/${state.openId}/return-to-ai`);
});
$("resolve").addEventListener("click", () => act(`/api/console/handoffs/${state.handoffId}/resolve`));

function showApp() {
  $("login").hidden = true;
  $("app").hidden = false;
  refresh().catch(showError);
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
  if (!$("app").hidden) refresh().catch(showError);
}, POLL_MS);
