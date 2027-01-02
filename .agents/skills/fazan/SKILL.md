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

Do this work with the command `fazan`, as the instructions of `fazan-researcher` say; if you were not given them, load the skill `fazan-legal-research`. Do not stop to ask: say what you assumed.

$ARGUMENTS
