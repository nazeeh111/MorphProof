# Coding-agent integration

The application workflow exposes a local [MCP stdio server](https://modelcontextprotocol.io/specification/2025-06-18/server/tools).
Use a study created by `morphproof migrate`, optionally with `--prepare-only`.
Choose one study per server. Nothing edits a client configuration automatically.

```sh
codex mcp add morphproof -- morphproof mcp "$PWD/runs/png"
claude mcp add --transport stdio morphproof -- morphproof mcp "$PWD/runs/png"
```

These are independent client options. See the [Codex configuration](../integrations/codex.toml)
and [Claude Code configuration](../integrations/claude.json), the
[Codex MCP guide](https://developers.openai.com/codex/mcp/) and
[Claude Code MCP guide](https://code.claude.com/docs/en/mcp).

By default, `study`, `evidence` and `source` are read-only. Ask the agent to
locate an error, inspect the exact failing call, compare the minimized witness
and identify a correction to the existing code. If the agent may save edits,
append `--allow-edits` to the server invocation. `write_source` accepts only
`port.rs` or `bindings.py` in the edit directory and checks the previous SHA-256
to prevent a stale overwrite. A save is explicitly unverified. Only on trusted
workspaces, `--allow-test` also enables `test_edits` to build and run the
development workload. The server offers no tool to read or change held-out
inputs, export releases or switch a live application. A client with separate
filesystem permissions may have broader access. The client determines which
data is sent to its model.

For a read-only setup check, use `codex mcp get morphproof --json`.
That reports registration. To verify the live server, check that the
client discovers exactly `study`, `source` and `evidence` before enabling
edits. Codex CLI 0.177.4 discovered all three through its app server with
the installed 0.2.0 wheel in an isolated profile. In an ephemeral
read-only thread, `study` returned the selected PyPNG plan and `source`
returned Rust matching the file digest. The [stdio tests](../tests/test_mcp.py)
also exercise refused paths and stale writes. The Claude Code
configuration is an example and was not exercised in a live client.

The release itself is a local import. No agent, MCP server or account is
needed to execute it.

## Original file handoff

MorphProof does not require a model API key. Its bounded AST backend is deterministic.
For transformations beyond that subset, or targeted repairs, let your existing
coding agent write the candidate and keep verification in a separate process.
The generator does not choose acceptance or edit reference tests.

## Codex

```sh
morphproof prepare-agent examples/kernels.py runs/native \
  --contract examples/contract.json -o runs/agent-task
# Read runs/agent-task/TASK.md; give it to your current Codex session, or:
cd runs/native
codex exec --sandbox workspace-write "Read ../agent-task/TASK.md and repair this candidate. Do not modify acceptance files."
```

Run with your existing supported Codex authentication and permission settings.
The [official non-interactive documentation](https://learn.chatgpt.com/docs/non-interactive-mode)
describes `codex exec`. MorphProof neither handles credentials nor overrides your
model, permissions, or spending choices. Do not use permission-bypass flags.

Then return to the repository root:

```sh
morphproof check-agent runs/agent-task
morphproof verify runs/agent-task/acceptance/reference.py runs/native/candidate.py \
  --contract runs/agent-task/acceptance/contract.json -o runs/repaired --budget 256
morphproof replay runs/agent-task/acceptance/reference.py runs/native/candidate.py --evidence runs/failed
```

When changing Rust, rebuild using `morphproof.transform.build_candidate(Path(...))`
before verification. Loading an old binary is not verification of edited Rust.
`morphproof-build.json` lists native/source files whose hashes the verifier records.

## Claude Code and other agents

Open only the candidate working directory and provide the generated `TASK.md`,
the failed report and counterexamples. The same `check-agent`, `verify` and
`replay` commands apply. No model-specific protocol is required. This handoff also works without the MCP integration or a separate account.

## Acceptance boundaries

`prepare-agent` copies the reference and contract and records SHA-256 checksums.
`check-agent` detects changes to those snapshots. Verification rejects source or
listed build-artifact changes during a run. This protects against accidental
acceptance drift, not a malicious agent with access to both evidence and hashes.
Use a separate user/container with read-only acceptance mounts for hostile code.
A sibling task folder is organizational isolation, not a security boundary.

Existing repository tests remain valuable. Run them separately in the original
and candidate environments, preserve their commands and outputs, and attach them
to your review. MorphProof does not silently modify or replace your test suite.
