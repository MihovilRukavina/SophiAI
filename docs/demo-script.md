# sophiAI demo video: 2-minute shot list

## Before you record

1. Start from clean demo data:
   - Docker: `RESET_DEMO_DATA=true docker compose up -d`, then `docker compose up -d` once more
     so the next restart keeps the data.
   - Local: `python -m app.seed` (the server can keep running).
2. Reload both pages after a reset (old conversations are gone).
3. Two browser windows side by side: the chat (http://localhost:8000) on the left, the console
   (http://localhost:8000/console, logged in with your `CONSOLE_TOKEN`) on the right. Browser
   zoom 110-125 % so the text is readable in a small video.
4. Have the eval report open in a third tab or your editor (`evals/results/<run_id>/report.md`
   and the output of `python -m evals.compare <before> <after>`).
5. Do one dry run. sophiAI's replies take a few seconds: cut the waiting in the edit, never
   fake a reply.

## Shot list

| Time | Screen | Do | Say |
|---|---|---|---|
| 0:00 | Chat | Nothing yet. | "Support teams answer the same questions all day. sophiAI answers them, does simple actions safely, and hands hard cases to a human." |
| 0:10 | Chat | Pick **Marko K.** Type: "Why is my November bill so high?" | "Marko's bill is more than twice the usual." |
| 0:20 | Chat | Point at the answer and the tool chips. | "sophiAI read his bill and the policy. The cause is data roaming in Bosnia, outside the EU. It cites the policy section." |
| 0:35 | Chat | Type: "I want a refund." | "There is no refund tool. Money is a human decision, so sophiAI hands over." |
| 0:45 | Console | Click Marko's conversation in the queue. | "The human sees the queue and the AI summary: issue, cause, what the customer wants, the policy." |
| 0:55 | Console | Scroll the **Agent trace**. | "Every step is in the trace: each model call and tool call, with tokens, time and cost." |
| 1:05 | Console, then chat | Reply: "Hi Marko, I've approved a one-time goodwill credit of 19.45 EUR, half of the roaming charge. You'll see it on your December bill." Then look at the chat. | "The human answers in the same chat. Marko sees it a few seconds later." |
| 1:15 | Chat | Pick **Tomislav R.** Type: "I keep running out of data. Can I get a bigger plan?" | "Tomislav is on Mobile 5 and pays for extra data every month." |
| 1:22 | Chat | Press **Potvrdi** (Confirm) on the card. | "sophiAI can only prepare a change. Only the customer's click makes it." |
| 1:30 | Eval report | Show the before/after table. | "I test it with 21 scenarios. Code checks the database and the trace; an LLM judge scores the answers. Task success went from [before] to [after]." |
| 1:50 | README, Safety section | Nothing. | "The prompt guides sophiAI; the code guarantees the rules: no money tools, no other customer's data, no action without a click." |
| 2:00 | | End. | |

Fill in [before] and [after] from your own `evals.compare` output. Never say a number you did
not measure. If you have no eval run yet, show the scenario list in
`evals/scenarios/scenarios.yaml` instead and say "21 scenarios".

## Screenshots for the README

They are in `docs/images/`. Take them again when the UI changes:

- `demo.gif`: the Marko flow (question, answer, refund, handoff, the human's reply), at the top of
  the README. Ask "Why is my November bill so high? I thought roaming was free.": with the shorter
  question sophiAI often answers from the bill alone and cites no policy.
- `demo.mp4`: the same flow with the chat and the console side by side, then Tomislav's plan change.
- `chat.png`, `confirm.png`, `croatian.png`: Marko's answer, Tomislav's Confirm card, Lucija's eSIM
  answer. Only the phone card, about 450 px wide at 2x.
- `console.png`: Marko's conversation with the queue, the handoff summary and the trace, 1440x1000
  at 2x.
- `eval-report.png`: the scenarios table of the latest `evals/results/<run_id>/report.md`. Update
  the numbers under "Results" in the README at the same time.

## Tools

**Recording (free):**

- macOS: the built-in Screenshot app (Cmd+Shift+5, "Record Selected Portion"), or OBS Studio.
- Windows: the Snipping Tool's screen recording (Win+Shift+R, Windows 11), or OBS Studio.

Record at 1920x1080 (or a 1280x720 area), 30 fps, MP4 or MOV.

**Video to GIF (free):**

- ffmpeg (macOS: `brew install ffmpeg`, Windows: `winget install Gyan.FFmpeg`). A two-pass palette
  keeps the GIF sharp and small:

  ```bash
  ffmpeg -ss 00:00:10 -t 20 -i demo.mov \
    -vf "fps=10,scale=960:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=128[p];[b][p]paletteuse=dither=bayer" \
    -loop 0 docs/images/demo.gif
  ```

- gifski (macOS and Windows) for better quality at the same size; ScreenToGif (Windows)
  records straight to an editable GIF; Kap (macOS) does the same.

**GIF settings:** 960 px wide (800 if it is still big), 10 fps, 15-25 seconds, at most 128
colors. Keep it under about 5 MB so the README loads fast; GitHub refuses files over 100 MB in a
repository and accepts images up to 10 MB when you drag them into an issue or the web editor.

**The full 2-minute video:** an MP4 dragged into the README in GitHub's web editor (free
accounts: up to 10 MB), or an unlisted YouTube video linked under the GIF.
