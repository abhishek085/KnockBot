<p align="center"><img src="assets/banner.png" alt="KnockBot. AI bots that do the work, and knock before anything risky. A bot in a wizard hat stands at a door and says: Knock knock. May I?"></p>

<p align="center">
<a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-6a5cff?style=flat-square" alt="License: MIT"></a>
<img src="https://img.shields.io/badge/runs_on-your_computer-0f9f9a?style=flat-square" alt="Runs on your computer">
<img src="https://img.shields.io/badge/model-local,_Claude_or_OpenAI-d6408f?style=flat-square" alt="Model: local, Claude or OpenAI">
<img src="https://img.shields.io/badge/tracking-none-e8612c?style=flat-square" alt="Tracking: none">
<a href="https://discord.gg/VUrwPVqgmD"><img src="https://img.shields.io/badge/chat-Nokast_Discord-2f7de1?style=flat-square" alt="Chat on the Nokast Discord"></a>
</p>

<p align="center"><b><a href="#quick-start">Quick start</a></b> &nbsp;|&nbsp; <a href="#a-look-inside">Screenshots</a> &nbsp;|&nbsp; <a href="#the-harness">The harness</a> &nbsp;|&nbsp; <a href="#how-is-it-different">How it's different</a> &nbsp;|&nbsp; <a href="#safety-and-privacy">Safety</a></p>

**KnockBot is an open-source app for AI bots that work for you, on your own computer.** Give a bot a job in plain words. It browses the web, writes files and works with your other bots. When it's about to do something that matters, it stops and knocks. You see what it wants to do, and you say yes or no.

![A recording of KnockBot: Scout is asked to add the cheapest hammer to a cart, opens the shop, knocks before pressing Add to cart, gets a yes, and reports the result](assets/demo.gif)

<p align="center"><sub>A real job on a practice shop, with a 30B open model. Waiting time is shortened.</sub></p>

## Why the knock?

An AI agent that asks about every little thing is tiring. One that never asks can order the wrong thing or send your address to a stranger. KnockBot bots do the harmless parts alone and ask at the moments that count.

| | A bot wants to | What happens |
|:-:|---|---|
| 🟢 | read a page on a site you allowed, or save a new file | It just does it |
| 🟡 | open a new site, press a button, or replace a file from an earlier job | **Knock knock. May I?** |
| 🟡 | give a website your email, phone number or address | **Knock knock. May I?** |
| 🔴 | do something you set to *Block* | It can't |

You choose the level for each kind of step. Some, like buying, sending and deleting, can never be set to go ahead without you.

- **You see the real page.** The knock shows the button's own label and a picture, not the bot's description of it.
- **A yes counts once, for what you saw.** If the page changes before the bot acts, the yes is void.
- **Bots wait.** Answer in a minute or tomorrow. The knock is still there after a restart.

## Quick start

You need [Docker Desktop](https://www.docker.com/products/docker-desktop/) (or Docker on Linux), and either a local model or an API key.

```sh
git clone https://github.com/abhishek085/KnockBot.git
cd KnockBot
docker compose up --build
```

1. Open **http://localhost:8000**.
2. Go to **Brain**, choose a model, and press *Test and save*.
3. Go to **Jobs** and try this:

> Find three quiet desk fans, compare them, and save the comparison in my files.

The first knock comes quickly, because every new website needs your yes.

<details>
<summary><b>Using a local model</b></summary>

Choose *Local or other server*. Any server with an OpenAI-style API works, if the model can call tools.

| Server on the same computer | Address |
|---|---|
| Ollama | `http://host.docker.internal:11434/v1` |
| LM Studio | `http://host.docker.internal:1234/v1` |
| vLLM | `http://host.docker.internal:8001/v1` (port 8000 is KnockBot's) |

On Linux, the model server has to listen on more than `127.0.0.1` for the container to reach it.
</details>

<details>
<summary><b>Running it on another machine</b></summary>

KnockBot has no login, so it only answers on the machine it runs on. Don't open the port to your network. Reach it through SSH, then open the same address:

```sh
ssh -L 8000:localhost:8000 you@your-machine
```
</details>

<details>
<summary><b>Putting it in your Dock, and shortcuts</b></summary>

In Safari choose *File → Add to Dock*, in Chrome *Cast, save and share → Install page as app*. Docker still has to be running.

| Key | What it does |
|---|---|
| `N` | New job |
| `⌘K` | Find a job |
| `⌘↩` | Say yes to the knock you're looking at |
</details>

## A look inside

<table>
<tr>
<td width="50%" valign="top"><img src="assets/workflows.png" alt="The Sunday newsletter workflow: a writing step, an Ask me first step in gold, and another writing step"><br><b>Workflows</b><br>Put steps in a row, with your approval in between. Run them by hand or on a schedule.</td>
<td width="50%" valign="top"><img src="assets/files.png" alt="The Files page with a table of hammers and prices that the bot Scout made"><br><b>Files</b><br>See what bots made, edit it, and get old versions back. Hide a file from bots with one click.</td>
</tr>
<tr>
<td valign="top"><img src="assets/dashboard.png" alt="The dashboard with counts of jobs, knocks, bots, sites and files"><br><b>Dashboard</b><br>What's running, who's knocking and which bot made what. <i>Stop everything</i> is always in reach.</td>
<td valign="top"><img src="assets/improve.png" alt="A suggested change on the Improve page, right in 0 of 3 practice runs before and 3 of 3 with the change"><br><b>Improve</b><br>Press thumbs down on a bad answer. KnockBot looks for the cause and tests a fix before you see it.</td>
</tr>
<tr>
<td valign="top"><img src="assets/rules.png" alt="House rules: each kind of step is set to Allow, Knock or Block"><br><b>Rules</b><br>Allow, knock or block, for each kind of step. A single bot can be stricter.</td>
<td valign="top"><img src="assets/advanced.png" alt="The Advanced page with the shared guidance that every bot reads, open for editing"><br><b>Advanced</b><br>The words every bot reads before it works. Nothing is hidden, and the guidance is yours to edit.</td>
</tr>
</table>

You also make your own **bots**, each with its own look, instructions, skills and model. Bots can hand work to each other, and you can export one to share it.

## It gets to know you

Tell a bot something once and the others know it too. **Memory** is one page for all your bots:

![The Memory map: Sam in the middle, with lines to projects, goals, interests, places and people, such as building Birdfeed and looking for a sales engineer job](assets/memory.png)

- **It learns from your own words.** After a job, KnockBot picks out what will help later: your projects, goals and how you like things done. What it only guesses waits for your yes.
- **"Always" means always.** Say *always*, *never* or *from now on*, and bots read it before every step from then on. *Undo* is right there in the chat.
- **You decide who knows what.** Each memory is for every bot or only the ones you choose. Edit it, forget it, or export everything.
- **Links have their own shelf.** Share a link and it's kept with the date and your reason. Later, ask *"what was that link about herons?"*

It takes one short extra call to your model per job, and you can turn it off.

## The harness

A language model only writes text. The **harness** is the code around it that turns text into work: it hands the model its instructions, carries out the steps, and decides which steps are allowed. It matters as much as the model, so KnockBot's is small, open and easy to read.

![The model suggests one step at a time. The KnockBot harness holds the guidance, house rules, the knock, the door and practice runs. Behind it are the websites and files you allowed. You have the last word.](assets/harness.png)

One step of a job goes like this:

1. The bot's instructions and skills, what it may know about you, and the job so far go to your model. It suggests **one step**.
2. Code in [`engine/gate.py`](engine/gate.py) sorts that step: allow, knock or block. No model takes part in this decision.
3. If it's a knock, the bot waits for you. If it's allowed, the harness does it and gives the result back to the model.
4. This repeats until the job is done. After 60 steps a run pauses, so a confused bot can't go on forever.

**Bots get better, with proof.** After a thumbs down, *Find improvements* suggests one small change to what the bot reads. Then it does the job again: three practice runs without the change and three with it, on recorded pages, so nothing real gets pressed. You see the change only if it clearly helped, and it starts only when you say yes.

### Where everything runs

```mermaid
flowchart LR
    You(["You, in your<br>web browser"]) <-->|jobs and knocks| Engine
    subgraph Docker["Docker, on your computer"]
        Engine["<b>engine</b><br>the harness, the app<br>and your data"]
        Browser["<b>browser</b><br>Chromium with no<br>internet of its own"]
        Search["<b>search</b><br>SearXNG"]
        Engine <--> Browser
        Engine --> Search
    end
    Engine <--> Model(["Your model<br>local, Claude or OpenAI"])
    Browser -.->|through the engine,<br>only sites you allowed| Web(["Websites"])
    Search --> SE(["Public search engines"])
    classDef you fill:#ffc42e,stroke:#18181b,color:#18181b
    classDef engine fill:#6a5cff,stroke:#18181b,color:#ffffff
    classDef box fill:#0b7f7b,stroke:#18181b,color:#ffffff
    classDef model fill:#c22f7b,stroke:#18181b,color:#ffffff
    classDef out fill:#e4e4e7,stroke:#18181b,color:#18181b
    class You you
    class Engine engine
    class Browser,Search box
    class Model model
    class Web,SE out
```

The browser can't reach the internet by itself. Its only way out is a door in the engine, which opens for sites on your list. For the data model, settings and logs, download the [system architecture page](docs/system-architecture.html) and open it in your browser.

## How is it different?

There are other good projects. Pick the one that fits you.

| Project | What it's made for | How KnockBot differs |
|---|---|---|
| [OpenClaw](https://github.com/openclaw/openclaw) | A personal assistant you talk to in your chat apps. Its tools run on your computer unless you [turn on sandboxing](https://github.com/openclaw/openclaw/blob/main/docs/gateway/sandboxing.md) | Bots always work in containers and can't see your computer's folders. You use an app with jobs, files and knocks instead of a chat channel |
| [Hermes Agent](https://github.com/NousResearch/hermes-agent) | An agent for the terminal and chat apps that writes and improves its own skills. It can run in many places, including Docker | Made for people who don't use a terminal day to day. Changes from *Improve* are tested in practice runs, and you approve them |
| [browser-use](https://github.com/browser-use/browser-use) | A Python library for developers who build browser agents | A finished app. There's no code to write |
| [n8n](https://github.com/n8n-io/n8n) | Connecting hundreds of services in visual workflows, under a "fair-code" license | Far fewer connections. You describe steps in plain words, and the license is MIT |

<sub>Based on each project's own documentation in December 2026. Something wrong or out of date? Please open an issue.</sub>

**Choose something else if** you want to talk to your assistant in WhatsApp or Telegram, need ready-made connections to other services, or want a bot that works in your own signed-in accounts. KnockBot doesn't do these today.

### Truly open source

- **All of it is here, under the [MIT license](LICENSE).** There's no paid edition, no locked feature and no KnockBot account.
- **The prompts are open too.** The guidance and tool descriptions that bots read are in [`harness/`](harness), and you can see them in the app under *Advanced*.
- **No tracking.** KnockBot doesn't report to us or anyone else.
- **It can run without any paid service.** Use an open model on your own hardware. Web search comes with it and needs no key.
- **Your work isn't locked in.** Bots, skills and workflows are plain text files you can copy, read and share.

## Safety and privacy

**What KnockBot does**

- Bots live in containers. No folder of your computer is mounted; they see only the files you add to the app.
- The browser reaches only sites you allowed, and never your home network.
- Before a bot gives a website an email, phone number, address or anything you listed under *My details*, it knocks.
- KnockBot learns about you only from what you write, never from web pages. Passwords and card numbers are refused, and health, money and family are left out unless you ask it to remember them.
- Your data stays in Docker volumes on your computer. There is no tracking.

**What you should know**

- **What a bot reads goes to the model you chose**, including the memories it may use. With a local model it stays with you.
- **Web searches leave your computer.** They go to public search engines, without an account.
- **Web pages can try to trick a bot.** Knocks limit the damage, but a tricked bot can still read the files you share and send things to sites you allowed. Mark private files *Not see it*, or leave them out.
- **It isn't perfect at spotting things.** Risky buttons are found by their English words, and personal details by how they look or what the field is called. An unusual label or a reworded detail can get past. That's why every button knocks at first.
- **Your API key, My details and memories are stored unencrypted** in KnockBot's Docker volume.
- **Bots can't sign in to websites yet**, so they only use public pages.

Found a security problem? See [SECURITY.md](SECURITY.md).

## Your data

Everything is in three Docker volumes: `files` (what you share with bots), `home` (bots and workflows, as plain files) and `data` (chats, memories, links, settings, your key). To back up the first two:

```sh
docker compose cp engine:/shared ./backup-files
docker compose cp engine:/home/knockbot ./backup-home
```

`docker compose down` keeps your data. `docker compose down -v` deletes it. To update, run `git pull` and then `docker compose up --build`.

## What's next

KnockBot is young, so expect rough edges. Next on the list:

- [ ] Downloading files from websites into Files
- [ ] Extra tools through MCP, such as a calendar or notes
- [ ] Trying your own edit of a skill side by side before you save it
- [ ] A "worth keeping?" check after longer jobs, so bots save or improve a skill without being told
- [ ] Signing in to websites
- [ ] A Mac app of its own

What changed is in the [changelog](CHANGELOG.md).

## Join in

KnockBot comes from the [Nokast](https://nokast.substack.com) community. Bug reports, ideas and code are welcome.

- **Talk to us** on the [Nokast Discord](https://discord.gg/VUrwPVqgmD)
- **Change the code**: [CONTRIBUTING.md](CONTRIBUTING.md) shows how to run the tests, which need no model and no key
- **Share a bot** you made: export it and post it on Discord

## License

[MIT](LICENSE). The fonts in `web/fonts` have their own open licenses. [SearXNG](https://github.com/searxng/searxng) (AGPL-3.0) and [Playwright MCP](https://github.com/microsoft/playwright-mcp) (Apache-2.0) run as separate containers under their own licenses. The word vectors that find memories by meaning are [potion-base-8M](https://huggingface.co/minishlab/potion-base-8M) (MIT).
