# Problem reports to a private Discord channel

Stream HQ Lite's problem report goes to this small Cloudflare Worker, which posts it in one private Discord channel. People don't need to join the server or see the channel.

- The channel's webhook address is the Worker's own secret, `DISCORD_WEBHOOK`. Never put it in the app, in this repository or in a chat.
- Limits: 200 KB for a report, 6 an hour and 20 a day for each sender, 40 an hour and 200 a day for everyone together.
- It keeps nothing from a report. It remembers the times of the last day's reports with a scrambled mark for each sender.
- It runs on Cloudflare's free plan.

[![Deploy to Cloudflare](https://deploy.workers.cloudflare.com/button)](https://deploy.workers.cloudflare.com/?url=https://github.com/USARM16A2/stream-hq-lite/tree/main/relay)

Open the Worker's address in a browser afterwards: it should say "Problem reports are ready." Then put that address in `reports` in `app/program/version.json`.

Test: `npm install`, then `npm test`. Discord is played by a stand-in.
