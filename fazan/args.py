"""The parser of every command: its errors say in plain words what is missing, where argparse prints the names of our variables."""
from __future__ import annotations

import argparse
import ast
import difflib
import re
import shlex
import sys
import textwrap
from typing import Any, NoReturn

FEW = 15  # so many choices are explained one by one; more are only named
# For a word that its command does not explain.
_WORDS = {"id": "its number or code, as `search` gives it", "query": "the words to look for", "words": "the words to look for"}


class Once(argparse.Action):
    """An option that takes one value. argparse would keep the last of several and say nothing."""

    def __call__(self, parser: argparse.ArgumentParser, namespace: argparse.Namespace, values: Any, option_string: str | None = None) -> None:
        if getattr(namespace, self.dest, None) is not self.default:
            parser.error(f"{option_string} is given twice, and one run takes only one: run the command once for each")
        setattr(namespace, self.dest, values)


class Parser(argparse.ArgumentParser):
    typed: list[str] = []

    def add_argument(self, *names: Any, **how: Any) -> Any:  # type: ignore[override]
        made = super().add_argument(*names, **how)
        if "--out" in names and not self.prog.endswith(" deadline"):  # a deadline prints no receipt
            super().add_argument("--json", action="store_true", help="print the full record of each saved file, as in manifest.jsonl, and not only its receipt")
        return made

    def parse_known_args(self, args: Any = None, namespace: Any = None) -> Any:  # type: ignore[override]
        self.typed = list(sys.argv[1:] if args is None else args)
        return super().parse_known_args(args, namespace)

    def error(self, message: str) -> NoReturn:
        lines = self._one_word() or self._missing(message) or self._unknown(message)
        if not lines:
            super().error(message)
        self.exit(2, "\n".join([*lines, "", f"More: {self.prog} --help", ""]))

    def _one_word(self) -> list[str]:
        """Several options that a shell passed on as one word, as zsh does with a variable: `fazan deadline $options`."""
        known = {o for a in self._actions for o in a.option_strings}
        glued = next((w for w in self.typed if w.startswith("--") and w.split()[0] in known and len(w.split()) > 1), "")
        if not glued:
            return []
        return [f"{self.prog}: {glued!r} came as one word, with its spaces inside.", "Write each option and each value apart, without quotation marks around them all. In zsh, a variable that holds several is split only as ${=name}."]

    def _missing(self, message: str) -> list[str]:
        m = re.fullmatch(r"the following arguments are required: (.+)", message, re.S)
        if not m:
            return []
        needed = [a for a in self._actions if argparse._get_action_name(a) in m[1].split(", ")]
        if not needed:
            return []
        # argparse names a choice of options, of which one is needed, only when nothing else is missing.
        words = {w.partition("=")[0] for w in self.typed}
        choice = [a for g in self._mutually_exclusive_groups if g.required and not words & {o for a in g._group_actions for o in a.option_strings} for a in g._group_actions]
        first = needed[0]
        only = len(needed) == 1 and not choice and bool(first.choices)
        if only:
            flag = "/".join(first.option_strings)
            head = f"{self.prog}: missing {flag}. Add {flag} with one of these:" if flag else f"{self.prog}: something is missing. Add one of these:"
            lines = [head, *self._choices(first, "")]
            if not isinstance(first, argparse._SubParsersAction) and self.typed:
                sample = shlex.quote(str(next(iter(first.choices))))
                add = f"{first.option_strings[0]} {sample}" if first.option_strings else sample
                lines += ["", f"For example: {self.prog} {add} {shlex.join(self.typed)}"]
            return lines
        return [f"{self.prog}: something is missing. Add:", *(line for a in needed for line in self._one(a)), *(["One of these too:"] if choice else []), *(line for a in choice for line in self._one(a))]

    def _unknown(self, message: str) -> list[str]:
        m = re.match(r"argument (.+?): invalid choice: (.+?)(?:, maybe you meant (.+?)\?)? \(choose from ", message, re.S)
        a = next((a for a in self._actions if m and a.choices and argparse._get_action_name(a) == m[1]), None)
        if not (m and a):
            return []
        bad, guess = m[2], m[3] or _closest(m[2], a.choices)
        did = f" Did you mean {guess}?" if guess else ""
        if a.option_strings:
            flag = "/".join(a.option_strings)
            head = f"{self.prog}: {bad} is not a valid {flag}.{did} Use one of these:"
        else:
            head = f"{self.prog}: {bad} is not known here.{did} Use one of these:"
        return [head, *self._choices(a, "")]

    def _one(self, a: argparse.Action) -> list[str]:
        if isinstance(a, argparse._SubParsersAction):
            return self._choices(a, "one of these")
        label = "/".join(a.option_strings) or _name(a)
        about = self._help(a) or _WORDS.get(a.dest, "")
        if not a.choices:
            return self._line(label, about)
        names = [str(c) for c in a.choices]
        if about and _names_all(about, names):
            return self._line(label, about)
        listed = f"one of: {', '.join(names)}"
        return self._line(label, f"{listed} ({about})" if about else listed)

    def _help(self, a: argparse.Action) -> str:
        return self._get_formatter()._expand_help(a) if a.help and a.help != argparse.SUPPRESS else ""

    def _choices(self, a: argparse.Action, title: str) -> list[str]:
        commands = isinstance(a, argparse._SubParsersAction)
        named = {c.dest: self._help(c) for c in a._choices_actions} if commands else dict.fromkeys(map(str, a.choices or ()), "")
        lines = [f"  {title}:"] if title else []
        about = "" if commands else self._help(a)
        if about and _names_all(about, named):
            return lines + self._line("", about)
        if len(named) > FEW or not any(named.values()):
            lines += textwrap.wrap(", ".join(named), 100, initial_indent="    ", subsequent_indent="    ", break_on_hyphens=False)
            return lines + self._line("", about)
        return lines + [line for name, text in named.items() for line in self._line(f"  {name}", text)]

    def _line(self, name: str, text: str) -> list[str]:
        if not name and not text:
            return []
        return textwrap.wrap(f"{name:<14}  {text}" if name else text, 100, initial_indent="  " if name else "    ", subsequent_indent=" " * (18 if name else 4), break_on_hyphens=False, drop_whitespace=True) if text else [f"  {name}"]


def _name(a: argparse.Action) -> str:
    return a.metavar if isinstance(a.metavar, str) else a.dest


def _names_all(text: str, names: Any) -> bool:
    return all(re.search(rf"\b{re.escape(name)}\b", text) for name in names)


def _closest(bad: str, choices: Any) -> str:
    try:
        value = ast.literal_eval(bad)
    except (SyntaxError, ValueError):
        return ""
    items = list(choices)
    if not isinstance(value, str) or not all(isinstance(c, str) for c in items):
        return ""
    hits = difflib.get_close_matches(value, items, 1)
    return repr(hits[0]) if hits else ""
