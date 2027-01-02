---
name: fazan
description: "Typed by the user as /fazan, with a file or a question: checks every citation of a text, tells which rules of a list changed, or answers a question of law with its dates."
argument-hint: "a letter, a list of laws, or a question, with its dates"
license: MIT
metadata:
  source: https://github.com/vazome/fazan
compatibility: Requires the fazan command (https://github.com/vazome/fazan#install) and internet access to the official sites. In Claude Code it runs beside the conversation on a small model, in other apps on the model you talk to.
disable-model-invocation: true
context: fork
agent: fazan-researcher
model: haiku
background: false
---

The user asked for the small model. If you can start the agent `fazan-researcher` (Codex: `spawn_agent` with that agent type, and no history of this conversation), start it with the request below, word for word, and the folder you are in. Wait for it and pass its answer on as it is: it was compared with the official texts by program, so read no file and check nothing again.

If you are that agent, or cannot start one, do the work yourself with the command `fazan`, as the instructions of `fazan-researcher` say; if you were not given them, load the skill `fazan-legal-research`. Do not stop to ask: say what you assumed.

The request:

$ARGUMENTS
