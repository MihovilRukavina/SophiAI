# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

**Primary: people reviewing the work.** Recruiters, hiring managers and engineers who give
sophiAI a few minutes. They see it as images and a GIF in the README, as a 2-minute demo video,
or presented live by the author. Their job is to judge whether this is well-built software and
how it works.

**The users the product plays to.** AdriaTel is fictional, but both screens must be believable
for the people who would use them:

- **An AdriaTel customer** with a problem (a high bill, no internet, an eSIM to set up) who wants
  an answer or a simple change in the chat.
- **A human support agent** who picks up the cases sophiAI hands over, and needs to understand
  each one quickly and reply.

When the two conflict, the reviewer comes first.

## Product Purpose

sophiAI is an AI customer support agent for AdriaTel, a fictional Croatian mobile operator. It
answers questions from the customer's own data and the company policies, makes simple changes only
after the customer confirms them, and hands difficult cases to a human with a summary.

**Success:** a reviewer comes away thinking it is a finished product, something a company could
switch on, not a student or weekend project.

## Positioning

The prompt guides sophiAI; the code guarantees the rules. No tool can move money, the backend
(never the model) chooses whose data is read, and only the customer's own click on Confirm runs a
change. Every step can be checked in the trace.

## Operating Context

- **How it is seen:** README images and GIF, where the screens are shown small; the demo video,
  with chat and console side by side in two browser windows at 110-125% zoom; and live
  presentations from the author's laptop. A hosted public demo is not a current target (the deploy
  guide in `docs/deploy.md` is marked "Not deployed").
- **Two surfaces:** the customer chat at `/` and the support console at `/console`, opened with a
  shared token.
- **The main story** (`docs/demo-script.md`): Marko asks why his November bill is so high, gets
  the cause with a policy citation, asks for a refund and is handed over; the human reads the
  summary and the trace and replies in the same chat. Then Tomislav confirms a plan change.
- **Customer flow:** pick a demo customer, write, read the answer and its source, confirm or
  cancel a prepared change, or be handed to a human in the same chat.
- **Agent flow:** pick a waiting case, read the 4-part summary (Issue, Cause found, Customer
  wants, Relevant policy), check the conversation and the trace, then reply, return the
  conversation to sophiAI, or resolve and close it.

## Capabilities and Constraints

**Must not change:** the names of the tools sophiAI used stay visible to the customer under its
replies. They show that answers come from real data.

**Interface language:** the customer chat's own text (title, buttons, hints) is English. sophiAI
still replies in the customer's language, Croatian or English. Exception: the confirmation buttons
are "Potvrdi" and "Odustani", each with its English meaning under it.

**True of the product today:**

- A change is prepared first and runs only when the customer presses Confirm. One change can wait
  at a time, and it expires after 10 minutes.
- Refunds, credits and contract terminations always go to a human. sophiAI never promises an
  outcome.
- After a handoff sophiAI stays silent until a human returns the conversation.
- The chat shows tool names only: never tool results, tokens, cost or the internal trace. Those
  belong to the console.
- Replies take a few seconds. New messages arrive by polling, every 3 s in the chat and every 5 s
  in the console.
- Text from the API is inserted as text, never as HTML.
- The screens are plain HTML, CSS and JavaScript without a build step, served by FastAPI from one
  container. This is how it is built now, not a fixed requirement.

**Undecided:**

- Short system notes inside the chat ("You confirmed the change.") follow the customer's language
  on file, so they can be Croatian in an otherwise English interface. Keep or change?

## Brand Commitments

- Current names: **sophiAI** (lowercase s) for the assistant, **AdriaTel** for the fictional
  operator. The author did not mark names or interface terms as fixed.
- sophiAI's replies are friendly, short and clear, in plain words without jargon
  (`agent/prompts/system_v1.md`).
- It must stay clear that AdriaTel is fictional and not connected to any real company.

## Evidence on Hand

**Real and usable:**

- Seven demo customers, each set up for one story, plus 50 generated ones (`app/seed.py`).
- Plans and add-ons (`data/plans.yaml`, `data/addons.yaml`) and six policy documents
  (`data/policies/`).
- Retrieval results on 20 questions (`evals/results/`).
- 21 agent test scenarios (`evals/scenarios/scenarios.yaml`).

**Missing, never to be invented:**

- `docs/images/chat.png`, `console.png`, `eval-report.png` and `demo.gif` are blank grey
  placeholders, so the README shows no real screens yet.
- The agent evaluation has not been run: there is no task success number.
- There are no real customers, testimonials, usage numbers or business results.

## Product Principles

1. **Finished, not flashy.** Judge every screen by whether a company could switch it on as it is.
   Rough edges cost more than missing features.
2. **Clear without a guide.** In a small image or a short video, a reviewer should see what
   happened and why.
3. **Show the proof.** Sources, tool names, the confirm step and the trace are the argument that
   sophiAI can be trusted, so they stay easy to find.
4. **Believable for its users.** The chat must work for a customer with a problem, and the console
   for an agent with a queue.
5. **Never claim what was not measured.** No invented numbers, replies or results.

## Accessibility & Inclusion

Target: WCAG 2.2 AA on both surfaces, including contrast, full keyboard use, screen reader support
and reduced motion. It has not been audited yet. Croatian text inside the English interface needs
the right language tag so screen readers pronounce it correctly.
