"""The parser of every command: its errors say in plain words what is missing, where argparse prints the names of our variables."""
from __future__ import annotations

import argparse
import re
import shlex
import textwrap
from typing import Any, NoReturn

FEW = 15  # so many choices are explained one by one; more are only named
# For a word that its command does not explain.
_WORDS = {"id": "its number or code, as `search` gives it", "query": "the words to look for", "words": "the words to look for"}


class Parser(argparse.ArgumentParser):
    typed: list[str] = []

    def parse_known_args(self, args: Any = None, namespace: Any = None) -> Any:  # type: ignore[override]
        self.typed = list(args or [])
        return super().parse_known_args(args, namespace)

    def error(self, message: str) -> NoReturn:
        lines = self._missing(message) or self._unknown(message)
        if not lines:
            super().error(message)
        self.exit(2, "\n".join([*lines, "", f"More: {self.prog} --help", ""]))

    def _missing(self, message: str) -> list[str]:
        m = re.fullmatch(r"the following arguments are required: (.+)", message, re.S)
        if not m:
            return []
        needed = [a for a in self._actions if argparse._get_action_name(a) in m[1].split(", ")]
        if not needed:
            return []
        only = len(needed) == 1 and needed[0].choices
        lines = [f"{self.prog}: something is missing. Add {'one of these' if only else 'all of this'}:"]
        for a in needed:
            lines += self._choices(a, "" if only else "one of these") if a.choices else self._line("/".join(a.option_strings) or _name(a), self._help(a) or _WORDS.get(a.dest, ""))
        first = needed[0]
        if only and not isinstance(first, argparse._SubParsersAction) and self.typed:
            lines += ["", f"For example: {self.prog} {next(iter(first.choices))} {shlex.join(self.typed)}"]
        return lines

    def _unknown(self, message: str) -> list[str]:
        m = re.match(r"argument (.+?): invalid choice: (.+?) \((?:choose from|maybe you meant)", message, re.S)
        a = next((a for a in self._actions if m and a.choices and not a.option_strings and argparse._get_action_name(a) == m[1]), None)
        return [f"{self.prog}: {m[2]} is not known here. Use one of these:", *self._choices(a, "")] if m and a else []

    def _help(self, a: argparse.Action) -> str:
        return self._get_formatter()._expand_help(a) if a.help and a.help != argparse.SUPPRESS else ""

    def _choices(self, a: argparse.Action, title: str) -> list[str]:
        commands = isinstance(a, argparse._SubParsersAction)
        named = {c.dest: self._help(c) for c in a._choices_actions} if commands else dict.fromkeys(map(str, a.choices or ()), "")
        lines = [f"  {title}:"] if title else []
        about = "" if commands else self._help(a)
        if about and all(name in about for name in named):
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
