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

Are you `fazan-researcher`? Then go straight to the request, and do the work yourself.

If not, and you can start an agent (Codex: `spawn_agent` of the type `fazan-researcher`, without the history of this conversation): the user asked for the small model. Start it with the request below, word for word, and the folder you are in. Wait for it. Its words of the law were compared with the official texts by program, so read no file and check no quotation again.

- It compared a list: pass its answer on as it is.
- It checked a text: read the text once beside its findings, and look nothing up. Strike a finding that is only a short form or a strict reading, because the paragraph is right for this case. Do you believe that a paragraph without a finding states the law wrongly, or draws a wrong conclusion? Tell the same agent to look at it again, once, and report it only if the official text says so.
- It answered a question: judge only the choice, from what you know. Is this the rule that decides this very case, or is there a special act, the act of a region, a nearer article or an exception? If it is, pass the answer on. If you know of a nearer rule, tell the same agent what to look for, once, and pass on what it then says. Still in doubt? Say so in one sentence above the answer.

If you cannot start one either, do the work yourself with the command `fazan`, as the skill `fazan-legal-research` says.

Do not stop to ask: say what you assumed. The request:

$ARGUMENTS
