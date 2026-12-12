// sophiAI customer chat. Text from the API only ever goes into the page with textContent,
// never innerHTML, so a message like "<img onerror=...>" is shown as text, not run (XSS).
// New messages arrive by polling every 3 s (see README "Why polling").

const POLL_MS = 3000;
const LABELS = { sophiai: "sophiAI", human_agent: "Human agent" };
// The public notes that say who answers now (FIXED_TEXTS in agent/agent.py, checked by
// tests/test_static.py). They only change how the page looks; an unknown note is shown as a note.
const HANDED_OFF = ["A human agent will reply shortly.", "Naš djelatnik javit će vam se uskoro."];
const RETURNED = ["sophiAI is back in the conversation.", "sophiAI je ponovno u razgovoru."];
const state = { conversationId: null, lastId: 0, busy: false, human: false };
const $ = (id) => document.getElementById(id);

async function api(path, body) {
  const options = body === undefined ? {} : {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  };
  const response = await fetch(path, options).catch(() => {
    throw new Error("We can't reach AdriaTel right now. Check your connection, and if your message isn't shown above, send it again.");
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const known = response.status < 500 && typeof data.detail === "string";
    throw new Error(known ? data.detail : "Something went wrong on our side. Please try again in a moment.");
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

function show(node) {
  $("messages").append(node);
  $("messages").scrollTop = $("messages").scrollHeight;
  return node;
}

// Who the customer is talking to: "sophiai", "waiting" (handed off) or "human" (an agent wrote).
function talkingTo(who) {
  state.human = who !== "sophiai";
  const line = {
    sophiai: ["Chatting with ", el("strong", "", "sophiAI"), ", AdriaTel's AI assistant"],
    waiting: [el("strong", "", "Waiting for a human agent")],
    human: ["Chatting with ", el("strong", "", "a human agent")],
  };
  $("talking-to").replaceChildren(...line[who]);
}

function note(text) {
  if (RETURNED.includes(text)) talkingTo("sophiai");
  if (!HANDED_OFF.includes(text)) return show(el("p", "note", text));
  talkingTo("waiting");
  const card = el("div", "handoff-card");
  card.append(el("p", "handoff-title", "Passed to a human agent"), el("p", "text", text));
  card.append(el("p", "confirm-hint", "They can read this whole conversation and will answer right here."));
  return show(card);
}

function bubble(message) {
  if (message.sender === "system") return note(message.text);
  if (message.sender === "human_agent") talkingTo("human");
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
  $("typing-text").textContent = state.human ? "Sending your message…" : "sophiAI is typing…";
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
    if (reply.status === "error") show(el("p", "note error", reply.text));
  } catch (error) {
    document.querySelector(".pending")?.remove(); // if it was saved, the next poll shows it
    show(el("p", "note error", error.message));
  } finally {
    setBusy(false);
  }
}

// "2027-01-01" in the backend's summary as "1 January 2027".
function readableDates(text) {
  return text.replace(/\b\d{4}-\d{2}-\d{2}\b/g, (iso) => {
    const options = { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" };
    return new Date(iso).toLocaleDateString("en-GB", options);
  });
}

function confirmation(pending) {
  const card = el("div", "confirm-card");
  card.setAttribute("role", "group");
  card.setAttribute("aria-label", "Confirm the change");
  const title = el("p", "confirm-title", "Please confirm");
  const hint = el("p", "confirm-hint", "Nothing changes unless you confirm.");
  card.append(title, el("p", "text", readableDates(pending.summary)), hint);
  const yes = el("button", "button", "Potvrdi");
  const no = el("button", "button secondary", "Odustani");
  const actions = el("div", "confirm-actions");
  for (const [button, action, english] of [[yes, "confirm", "Confirm"], [no, "cancel", "Cancel"]]) {
    const label = button.textContent;
    button.type = "button";
    button.lang = "hr";
    const gloss = el("span", "gloss", english);
    gloss.lang = "en";
    button.append(" ", gloss);
    button.addEventListener("click", () => {
      if (state.busy) return;
      yes.disabled = no.disabled = true; // one click only
      // The card shows what was pressed; whether it worked is the backend's note below it.
      title.textContent = `You pressed ${label} (${english})`;
      card.classList.add("answered");
      card.tabIndex = -1;
      card.focus({ preventScroll: true }); // the pressed button is about to disappear
      actions.remove();
      hint.remove();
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
  talkingTo("sophiai");
  setBusy(false);
  $("messages").replaceChildren();
  $("hint").textContent = `Try: ${option.dataset.hint}`;
  try {
    const { conversation_id } = await api("/api/conversations", { account_number: option.value });
    if ($("customer").value !== option.value) return; // switched again while waiting
    state.conversationId = conversation_id;
    const intro = show(el("p", "note"));
    intro.append(el("strong", "", `New conversation as ${option.dataset.name}`));
    intro.append("Ask about your bill, your plan, an outage or your eSIM.");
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

init().catch((error) => {
  $("messages").replaceChildren();
  show(el("p", "note error", error.message));
});
