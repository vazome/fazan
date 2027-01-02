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

Are your instructions those of `fazan-researcher`? Then go straight to the request.

If not, and you can start an agent (Codex: `spawn_agent` of the type `fazan-researcher`, without the history of this conversation): the user asked for the small model. Start it with the request below, word for word, and the folder you are in. Wait for it and pass its answer on as it is. It was compared with the official texts by program, so read no file and check nothing again.

If you cannot start one either, do the work yourself with the command `fazan`, as the skill `fazan-legal-research` says.

Do not stop to ask: say what you assumed. The request:

$ARGUMENTS
