# Contributing to KnockBot

Thanks for helping. Small, focused changes are the easiest to review. For anything big, open an issue or ask on the [Nokast Discord](https://discord.gg/VUrwPVqgmD) first.

## Set up

You need Docker, and [uv](https://docs.astral.sh/uv/) for the tests. uv gets Python 3.13 and the packages by itself.

```sh
make test     # all tests. No model, key or network service needed: the model and browser are scripted
make lint     # finds mistakes in the Python code
make docs     # rebuilds the pages in docs/ from the code
make start    # builds the docs, then builds and starts KnockBot on http://localhost:8000
```

To try a change without touching the KnockBot you use, start a second copy with its own data. Put this in a file outside the repo, such as `/tmp/copy.yml`:

```yaml
services:
  engine:
    ports: !override ["127.0.0.1:8001:8000"]
```

```sh
docker compose -p knockbot-dev -f docker-compose.yml -f /tmp/copy.yml up --build
docker compose -p knockbot-dev down -v     # deletes that copy and its data
```

## Where things are

| Folder | What's in it |
|---|---|
| `engine/` | The server: the bot loop, house rules, tools, storage |
| `harness/` | What every bot reads: shared guidance and tool descriptions |
| `web/` | The UI: plain HTML, CSS and JavaScript, no build step |
| `search/` | The settings of the search container |
| `bots/` | The bot a new home starts with |
| `tests/` | Tests, with a scripted model and made-up data |
| `docgen/` | Builds the pages in `docs/` from the code |
| `assets/` | Pictures for the README, made with invented data |

`make docs` builds three pages. Only `docs/system-architecture.html` is in the repo. The other two stay on your computer: `docs/how-it-works.html`, and `docs/code-map.html`, which says what each file does and where to change what.

## House rules for code

- **Code decides, not the bot.** Anything a bot may do is sorted in `engine/gate.py`. A new tool needs a category there and a test.
- **When unsure, knock.**
- **Logs never hold** chats, page text, searches, personal details or keys.
- **Words in the app are plain.** Someone who has never used a terminal should follow every screen.
- New modules, routes, tables and UI files are listed in `docgen/`. A test fails until `make docs` has run.

## Packages

`requirements.txt` lists what KnockBot uses directly. `requirements.lock` has the exact version and hash of everything. After changing the first, run `make lock` and commit both.

## Before you open a pull request

- `make test` and `make lint` pass
- No keys, chats, databases, or screenshots with real data. CI looks for secrets, but look yourself too
- Add a line under *Unreleased* in [CHANGELOG.md](CHANGELOG.md) if people will notice the change
