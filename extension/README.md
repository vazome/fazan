# Fazan: check legal citations

Open `fazan.mcpb` in Claude Desktop and follow the install prompt. Use a Claude Desktop version that supports MCPB bundles with the UV runtime. It sets up Python when the extension starts. You can ask, for example, “Find the Spanish law on urban leases.”

To build the file, run this from a Git checkout with uv and Node.js installed:

```sh
uv run --frozen python extension/build.py
```

The script copies tracked Fazan files into a temporary folder, then runs the official `npx @anthropic-ai/mcpb` commands to validate the manifest and pack `fazan.mcpb`. Give the script an output path to save the bundle elsewhere.
