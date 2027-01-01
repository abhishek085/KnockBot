# Security

## Reporting a problem

Please don't open a public issue. Use **Security → Report a vulnerability** on [GitHub](https://github.com/abhishek085/KnockBot/security). Say what happens, how to repeat it, and which version (commit) you used. Leave out real keys and personal data.

KnockBot is a small community project, so there is no fixed response time. Fixes go to the latest version only.

## What counts

Most useful are ways for a bot or a web page to get around the protections:

- doing something risky without a knock, or making a knock show something else than what happens
- reaching a site that isn't allowed, your home network, or KnockBot's own controls
- reading or changing files outside the shared folder, or files hidden from bots
- another website using KnockBot's API in your browser
- keys, chats, memories or personal details ending up in logs
- a web page or file putting something in a bot's memory without your yes

## Known limits

These are by design or not solved yet, and are explained in the [README](README.md#safety-and-privacy):

- There is no login. KnockBot listens on `127.0.0.1` only; anyone who can use your computer can use it. Don't expose the port.
- The model key, *My details* and memories are stored unencrypted in the Docker volume.
- Risky buttons and personal details are recognised by patterns, which can miss unusual ones.
- A web page can influence what a bot does within what you allowed.
