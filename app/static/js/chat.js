// sophiAI customer chat. Text from the API only ever goes into the page with textContent,
// never innerHTML, so a message like "<img onerror=...>" is shown as text, not run (XSS).
// New messages arrive by polling every 3 s (see README "Why polling").

const POLL_MS = 3000;
const LABELS = { sophiai: "sophiAI", human_agent: "Human agent" };
const state = { conversationId: null, lastId: 0, busy: false };
const $ = (id) => document.getElementById(id);

async function api(path, body) {
  const options = body === undefined ? {} : {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  };
  const response = await fetch(path, options);
  const data = await response.json().catch(() => ({}));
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

function show(node) {
  $("messages").append(node);
  $("messages").scrollTop = $("messages").scrollHeight;
  return node;
}

function bubble(message) {
  if (message.sender === "system") return show(el("p", "note", message.text));
  const node = el("div", `bubble ${message.sender}`);
  if (LABELS[message.sender]) node.append(el("span", "sender", LABELS[message.sender]));
  node.append(richText("text", message.text));
  if (message.tools.length) {
    const chips = el("ul", "chips");
    chips.setAttribute("aria-label", "Tools sophiAI used");
    for (const tool of message.tools) chips.append(el("li", "chip", tool));
    node.append(chips);
  }
  return show(node);
}

async function poll() {
  const id = state.conversationId;
  if (!id) return;
  let messages;
  try {
    messages = await api(`/api/conversations/${id}/messages?after_id=${state.lastId}`);
  } catch {
    return; // try again at the next poll
  }
  if (id !== state.conversationId) return; // the customer picked someone else meanwhile
  for (const message of messages) {
    if (message.id <= state.lastId) continue; // an overlapping poll already showed it
    if (message.sender === "customer") document.querySelector(".pending")?.remove();
    bubble(message);
    state.lastId = message.id;
  }
}

function setBusy(busy) {
  state.busy = busy;
  $("send").disabled = busy;
  $("typing").hidden = !busy;
}

// Sends one request that returns an AgentReply. The messages themselves come from poll(), so
// nothing is shown twice; the reply only says what to show next.
async function run(request) {
  const id = state.conversationId;
  setBusy(true);
  try {
    const reply = await request();
    if (id !== state.conversationId) return;
    await poll();
    if (reply.status === "awaiting_confirmation") confirmation(reply.pending_action);
    if (reply.status === "error") show(el("p", "note", reply.text));
  } catch (error) {
    document.querySelector(".pending")?.remove(); // if it was saved, the next poll shows it
    show(el("p", "note error", error.message));
  } finally {
    setBusy(false);
  }
}

function confirmation(pending) {
  const card = el("div", "confirm-card");
  card.append(el("p", "confirm-title", "Please confirm"), el("p", "text", pending.summary));
  const yes = el("button", "button", "Potvrdi");
  const no = el("button", "button secondary", "Odustani");
  const actions = el("div", "confirm-actions");
  for (const [button, action] of [[yes, "confirm"], [no, "cancel"]]) {
    button.type = "button";
    button.lang = "hr";
    button.addEventListener("click", () => {
      if (state.busy) return;
      yes.disabled = no.disabled = true; // one click only
      const path = `/api/conversations/${state.conversationId}/${action}`;
      run(() => api(path, { token: pending.token }));
    });
    actions.append(button);
  }
  card.append(actions);
  show(card);
}

async function start() {
  const option = $("customer").selectedOptions[0];
  state.conversationId = null;
  state.lastId = 0;
  setBusy(false);
  $("messages").replaceChildren();
  $("hint").textContent = `Try: ${option.dataset.hint}`;
  try {
    const { conversation_id } = await api("/api/conversations", { account_number: option.value });
    if ($("customer").value !== option.value) return; // switched again while waiting
    state.conversationId = conversation_id;
    show(el("p", "note", `New conversation as ${option.dataset.name}.`));
  } catch (error) {
    show(el("p", "note error", error.message));
  }
}

$("composer").addEventListener("submit", (event) => {
  event.preventDefault();
  const text = $("text").value.trim();
  if (!text || state.busy || !state.conversationId) return;
  $("text").value = "";
  bubble({ sender: "customer", text, tools: [] }).classList.add("pending");
  run(() => api(`/api/conversations/${state.conversationId}/messages`, { text }));
});

$("text").addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey) {
    event.preventDefault();
    $("composer").requestSubmit();
  }
});

async function init() {
  for (const customer of await api("/api/demo/customers")) {
    const label = `${customer.name}, ${customer.city} (${customer.account_number})`;
    const option = el("option", "", label);
    option.value = customer.account_number;
    option.dataset.hint = customer.hint;
    option.dataset.name = customer.name;
    $("customer").append(option);
  }
  $("customer").addEventListener("change", start);
  await start();
  setInterval(poll, POLL_MS);
}

init().catch((error) => show(el("p", "note error", error.message)));
