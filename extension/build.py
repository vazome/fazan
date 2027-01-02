"""Pack the tracked Fazan source and its lockfile with the official MCPB CLI."""
from pathlib import Path
import os
import shutil
import subprocess
import sys
import tempfile


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    output = Path(sys.argv[1] if len(sys.argv) > 1 else "fazan.mcpb").resolve()
    files = subprocess.check_output(
        ["git", "ls-files", "-z", "--", "fazan", ".agents/skills", ".agents/agents",
         "pyproject.toml", "uv.lock", "README.md", "LICENSE"],
        cwd=root,
    )
    command = ["npx.cmd" if os.name == "nt" else "npx", "--yes", "@anthropic-ai/mcpb@2.1.2"]
    with tempfile.TemporaryDirectory(prefix="fazan-mcpb-") as temp:
        stage = Path(temp)
        shutil.copyfile(root / "extension" / "manifest.json", stage / "manifest.json")
        for name in files.decode("utf-8").split("\0"):
            if name:
                target = stage / name
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(root / name, target)
        subprocess.run([*command, "validate", "manifest.json"], cwd=stage, check=True)
        subprocess.run([*command, "pack", ".", str(output)], cwd=stage, check=True)


if __name__ == "__main__":
    main()
