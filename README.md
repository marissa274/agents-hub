# Agents Hub

*[Version française](README.fr.md)*

A live dashboard that shows what your Claude Code and Codex agents are doing.

## Why

I couldn't see my agents while they were working, so I built Agents Hub: a dashboard that shows, live, what my Claude Code and Codex agents are doing. It's my first open source project. I'm sharing it so anyone can use it, adapt it to their needs and fix the issues they run into.

![Agents Hub](docs/screenshot.png)

## What it does

- Shows your agents live: who is working, with which tool, on what.
- Works with **Claude Code** and **Codex**, the same way.
- **One window per task**, with its title at the top ("Project · Title"). Never two windows for the same task.
- The window opens **only when you ask for it** (see Usage). The rest of the time, activity is recorded in the background, so everything is there when you open it.
- A scoreboard for the reviewer: the bugs found in the task, over 3 review cycles.
- Three themes: Dark (default), Pink and Light.

The dashboard automatically uses English when your browser language is English; otherwise it keeps the original French interface. Agent prompts and transcripts remain in their original language.

## Install

Requirements: macOS or Linux, Python 3.8+, Claude Code and/or Codex. Chrome is optional (otherwise your usual browser is used).

```sh
git clone https://github.com/marissa274/agents-hub
cd agents-hub
./install.sh
```

The installer never replaces what you already have and backs up your settings before changing them (in `backups/`). Then:

- **Claude Code**: restart it.
- **Codex** (set up automatically if installed): run `codex`, type `/hooks`, then approve the Agents Hub hooks. Codex only runs them after you approve.

### Linux

Tested so far on:

| Distribution | Python | Display | Browser |
|---|---|---|---|
| Debian 12 (bookworm) | 3.11 | none | none |
| Ubuntu 26.04 LTS | 3.14 | XFCE | Brave 159 |
| Fedora 45 | 3.15 | XFCE | Chromium 159 |
| Arch Linux (January 2027) | 3.14 | XFCE | Chromium 159 |

Install, hooks, server and uninstall work on all of them. With a display, the hub window opens, follows the agents live and never opens twice for the same task; without one, the hub prints its URL instead of opening a window. Ubuntu, Fedora and Arch were tested in containers with a virtual screen and simulated Claude Code events.

If Google Chrome has never been opened on your machine, it first shows its terms of service: the hub window only appears once you have answered.

On Linux the hub looks for a Chromium based browser to open its window: Chrome (`google-chrome`, `google-chrome-stable`), Chromium (`chromium`, `chromium-browser`), Brave (`brave-browser`, and `brave` on Arch based distributions) and Edge (`microsoft-edge`, `microsoft-edge-stable`). If none of them is installed, your default browser is used instead.

If you test it on another distribution, please add it to this list (see [Contributing](CONTRIBUTING.md)).

## Usage

| | Claude Code | Codex |
|---|---|---|
| Open the window for the current task | `/hub` | `$hub` |
| Or simply say | "open the hub" | "open the hub" |

You can also run `bin/hub` in a terminal. Saying "use my agents" puts the team to work **without** opening a window.

The first time, Codex asks for permission to start the hub (it starts a small local server and opens your browser, which is outside its sandbox). Choose "always allow" so you don't have to do it again.

## Agents

Agents Hub shows **all** your agents: your project's and your computer's. It also ships with 6 base agents for when you don't have your own (their instructions are in French):

- `product-manager`: turns a need into user stories.
- `architecte`: plans the technical approach before coding.
- `ux-designer`: user flows, mockups and accessibility.
- `developpeur`: writes the code and the fixes, with tests.
- `redacteur-doc`: documentation and release notes.
- `reviewer`: hunts for bugs and scores points.

### Add your own agents

An agent is just a text file:

| | Claude Code | Codex |
|---|---|---|
| For one project | `.claude/agents/my-agent.md` | `.codex/agents/my-agent.toml` |
| For all your projects | `~/.claude/agents/my-agent.md` | `~/.codex/agents/my-agent.toml` |

Claude Code example:

```markdown
---
name: tester
description: Writes and runs the project's tests.
---
Write clear tests for each feature, then run them.
```

Codex example:

```toml
name = "tester"
description = "Writes and runs the project's tests."
developer_instructions = """
Write clear tests for each feature, then run them.
"""
```

Restart Claude Code or Codex so it sees the new agent.

## Update

```sh
cd agents-hub
git pull
./install.sh
```

If the open hub doesn't show the changes, stop its server (`pkill -f agents-hub/bin/server.py`), then open it again with `/hub`.

## Privacy

Everything stays on your machine: the hub only listens on `127.0.0.1` and sends nothing over the internet. The `logs/` folder contains your messages and your agents' activity: it is ignored by git, never publish it.

## Uninstall

```sh
./uninstall.sh
```

Removes the installed hooks, agents and skill (a file you modified is kept). Your logs and the project folder are not touched.

## Options and special cases

- `./install.sh --no-codex`: installs nothing for Codex.
- `CODEX_HOME` and `CLAUDE_CONFIG_DIR`: if Codex or Claude Code are not in their usual folder.
- You already have your own `hub` skill: it is kept. Rename it, then run `./install.sh` again to install the Agents Hub one.
- You move the `agents-hub` folder: run `./install.sh` again (and `/hooks` in Codex).
- Without approved hooks, Codex is still followed by reading its session files, with a little less detail.
- Windows is not supported yet.

## Contributing

Contributions are welcome, whether it's a bug report, an idea or code. Read [CONTRIBUTING.md](CONTRIBUTING.md) to get started, and look at the issues labeled [`good first issue`](https://github.com/marissa274/agents-hub/labels/good%20first%20issue) for an easy first step.

Questions and ideas go in [Discussions](https://github.com/marissa274/agents-hub/discussions).

## Our philosophy

Agents Hub is a free, open source community project.

Our goal is simple: make development tools accessible to as many people as possible, encourage learning and foster collaboration. Its development relies on sharing knowledge, helping each other and contributions from the community.

## License

Agents Hub is licensed under the [GNU AGPL v3.0](LICENSE).

- ✅ You can use it for free, for learning, teaching, personal projects and at work; copy it, modify it and share your versions.
- 🔁 If you share a modified version, or offer it as an online service, you must publish its full source code under the same license. This keeps Agents Hub and all its improvements free and open for everyone: nobody can turn it into a closed product.

The name "Agents Hub" and its logo are not covered by the license: please don't use them for a different product. For any question, contact me on [LinkedIn](https://www.linkedin.com/in/marissa-belle-bindeki-b32090333/).

Made by [Marissabelle Bindeki](https://www.linkedin.com/in/marissa-belle-bindeki-b32090333/)
