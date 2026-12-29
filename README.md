<p align="center"><img src="design/icon/knockbot-icon.svg" width="120" alt="KnockBot"></p>
<h1 align="center">KnockBot</h1>
<p align="center"><b>Bots that knock first.</b><br>An open-source home for your bots, from the <a href="https://nokast.substack.com">Nokast</a> community.</p>

![A bot asks before it presses Place order](design/first-session.png)

KnockBot runs bots on your own computer, or any machine you have. They work in containers, browse the web for you, and use a local model, Claude or OpenAI. You don't need to be technical to use it.

## The knock

Most bots either ask about everything or tell you nothing. A KnockBot bot gets on with the job and **knocks when it needs you**. There are three kinds of knock:

| Knock | When | Does it wait for you? |
|---|---|---|
| **May I?** | Before something risky, like pressing *Place order* | Yes, for as long as you take |
| **A question** | It needs something only you know | Yes |
| **Just so you know** | The job is done, or something came up | No |

You decide what needs a knock under **Rules**: Allow, Knock or Block. Buying, sending and deleting can never be set to Allow.

The knock is enforced by plain code, not by the bot:

- **You see what the page says.** The knock shows the button's real label and a picture of the page, not the bot's own description.
- **A yes counts once, for what you saw.** If the button or its page address changes before the bot acts, the yes is void.
- **Knocks keep.** Restart KnockBot and the knock is still there. An action that was cut off is never repeated by itself.

## Start it

You need [Docker Desktop](https://www.docker.com/products/docker-desktop/) (or Docker on Linux) and either a local model or an API key.

```sh
git clone https://github.com/abhishek085/KnockBot.git
cd KnockBot
docker compose up --build
```

Open **http://localhost:8000**, go to **Brain**, choose a model, then give Admin a job:

> Find three quiet desk fans, compare them, and save the comparison in my shared folder.

**Using a local model?** Choose *Local or other endpoint*. Any server with an OpenAI-style API works if the model can call tools.

| Server on the same computer | Address |
|---|---|
| Ollama | `http://host.docker.internal:11434/v1` |
| LM Studio | `http://host.docker.internal:1234/v1` |
| vLLM | `http://host.docker.internal:8001/v1` (port 8000 is KnockBot's) |

On Linux, the model server has to listen on more than `127.0.0.1` for the container to reach it.

**Running it on another machine**, like a DGX Spark? KnockBot has no login, so it only answers on the machine it runs on. Reach it through SSH, then open the same address:

```sh
ssh -L 8000:localhost:8000 you@your-machine
```

## What works today

This is the first working session. The [design](design/) shows where it's going.

- [x] Chat with a bot
- [x] A headless browser, with a picture after each step
- [x] All three knocks, with a knock sound and notifications
- [x] House rules, and "stop asking on this site" for ordinary buttons
- [x] One shared folder
- [ ] Helping a bot sign in to a site
- [ ] Making bots in the UI, and Admin suggesting new ones
- [ ] Bots that hand work to each other
- [ ] Workflows with approval steps, and schedules
- [ ] Knocks on your phone

## Good to know

- **Bots can't sign in yet**, so they only reach public pages. They're told never to type passwords.
- **KnockBot spots risky buttons by their words**, in English. A misleading or unusual label can get past that, which is why every button knocks by default. Think before you set *Press buttons* to Allow.
- **Following links doesn't knock** unless the link's words look risky.
- **Web pages can try to trick a bot.** The knock limits what a tricked bot can do, but it can still read your shared folder and open pages. Only share files you'd be fine with it reading.
- **Your API key** is stored unencrypted in KnockBot's Docker volume.
- **What a bot reads goes to the model you chose.** With a local model it stays with you.

## Make it yours

A bot is a folder in `bots/`: `bot.yaml` for its name and look, `instructions.md` for its job. Copy `bots/admin`, change it, and run `docker compose restart engine`. Bots share one browser, so one works at a time.

| File | What it does |
|---|---|
| `engine/gate.py` | The house rules: what needs a knock |
| `engine/agent.py` | The loop: think, check, act or knock |
| `engine/brain.py` | Talks to the model |
| `engine/browser.py` | Talks to [Playwright MCP](https://github.com/microsoft/playwright-mcp) |
| `engine/app.py`, `engine/store.py`, `engine/tools.py` | Web server, memory, tools |
| `web/` | The UI: plain HTML, CSS and JavaScript, no build step |

Run the tests with Python 3.13:

```sh
pip install -r requirements.txt pytest
python -m pytest
```

Come build with us on the [Nokast Discord](https://discord.gg/VUrwPVqgmD).

## License

[MIT](LICENSE). The fonts in `web/fonts` have their own open licenses.
