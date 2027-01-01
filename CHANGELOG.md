# Changelog

What people using KnockBot will notice. The format follows [Keep a Changelog](https://keepachangelog.com).

## Unreleased

### Added

- **Jobs**: each has its own chat, history and browser, and up to three work at once
- **Bots** you make in the app, with instructions, skills, their own model and stricter rules. Export and import them
- **Memory**: one page with what your bots know about you, as a list and a map. They learn it from your own words, you choose which bots may use what, and you can edit, undo, export or forget all of it
- **About you**: a short text every bot reads, written from your memories and approved by you
- **Links**: every link you share is kept with the date and your words, so you can ask for it later
- **Teamwork**: bots hand work to each other
- **Workflows** with approval steps and schedules
- **Files**: a folder tree, viewer and editor, PDFs, old versions, and what bots may do with each file
- **A site list**, enforced by the network: the browser container has no internet of its own
- **Personal details**: a knock before they go to a website
- **Web search** in its own container, without an account or paid API
- **Improve**: thumbs down keeps a job's whole trace, and changes are tested in practice runs before you see them
- **Advanced**: everything a bot reads, visible and editable
- **Dashboard**, activity list, daily spending limit and *Stop everything*

### Changed

- Files live in a Docker volume and are shown in the app. The `shared/` folder isn't mounted any more
- Replacing a file from an earlier job always asks, and can save a new copy instead
- Bots may save their own skills without asking, unless the job used the web

## First session

- One bot, a headless browser, the first knocks and house rules
