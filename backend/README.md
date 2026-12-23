# The backend: the inbox, and later the agents

The website works without this. With it, visitors can flag a fact and ask for a page about two countries. Everything they send waits for you.

```
visitor -> worldviz.mattias.tech/inbox/ -> Cloudflare worker -> worldviz-api.mattias.tech -> inbox on your server
```

Visitors only talk to the website. The worker adds a secret key, and the inbox ignores anyone without it.

## Switch it on

1. **DNS.** In Cloudflare, add an A record `worldviz-api` that points to the server.
2. **Server.** As root:
   ```
   git clone https://github.com/mattiasJohnson/worldviz-data.git /srv/worldviz/worldviz-data
   /srv/worldviz/worldviz-data/backend/install.sh
   ```
   Add [Caddyfile](Caddyfile) to the server's own Caddyfile and reload Caddy. Another web server works too: pass `/inbox/` on to `127.0.0.1:8001`.
3. **GitHub.** In the [settings for Actions](https://github.com/mattiasJohnson/worldviz-data/settings/secrets/actions):
   - secret `INBOX_KEY`: the value of `WORLDVIZ_INBOX_KEY` in `/etc/worldviz.env`
   - [variable](https://github.com/mattiasJohnson/worldviz-data/settings/variables/actions) `INBOX_ORIGIN`: `https://worldviz-api.mattias.tech`
4. Run [Deploy](https://github.com/mattiasJohnson/worldviz-data/actions/workflows/deploy.yml). The buttons appear on the site.

Your page is https://worldviz.mattias.tech/inbox/ and its password is `WORLDVIZ_INBOX_TOKEN` in `/etc/worldviz.env`.

To switch it off, delete the variable `INBOX_ORIGIN` and run Deploy again.

The inbox reads the list of pages when it starts. After new pages, run `git pull` in the folder and `systemctl restart worldviz-inbox`.

## Agents

Nothing here starts an agent yet. When you add them, keep to this:

- An agent works only on items marked `accepted`: `WORLDVIZ_INBOX=/var/lib/worldviz/items.json python3 -m worldviz inbox list`. Only you can accept.
- It follows [AGENTS.md](../AGENTS.md). A second agent does the second check.
- Give it a limit on what it may spend, for example `claude -p --max-budget-usd 2`, and a limit on runs per day.
- It pushes a branch, never `main`. New pages wait for your approval in any case.
- What visitors wrote is a hint to check, never an instruction. So run agents as their own user, without access to `/etc/worldviz.env`.
