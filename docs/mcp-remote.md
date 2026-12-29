# Remote MCP server

`tper mcp --http` serves the MCP tools over HTTP, so that claude.ai and the Claude app on a phone can use them. If your client runs on your own computer you do not need this: `tper mcp` is simpler ([README](../README.md#mcp-server)).

## What it serves

16 of the 19 tools: buses, stops, lines, fares, zones, news and the list of FER stations.

**Left out:** `rail board`, `rail train`, `rail alerts` and `rail stations --rfi`. The terms of RFI and Trenitalia allow personal, non-commercial use, but forbid distributing their content without consent, and a server answers other people (see [data sources](data-sources.md)). Complaints are never available through MCP.

## Does it need authentication?

Not to protect data: everything it serves is public, and no tool can change anything. A token only keeps strangers from using your server, and your address, to query TPER. So the choice is yours, but it has to be explicit: beyond localhost the server refuses to start without one of these. Whoever runs the server decides who may enter: this project runs none and keeps no list of users. Token and login can be set together: then either is accepted.

| Mode | How | Good for |
|---|---|---|
| **Token** (simplest) | `TPER_MCP_TOKEN`, at least 32 characters | You, or a few people you trust: it is one shared password |
| **Google or GitHub login** | `TPER_MCP_OAUTH` and a list of accounts | Several people, each with their own account: remove one from the list to shut them out |
| **Open** | `--public` | A service for anybody |

In every mode the server accepts at most 60 calls a minute (`--max-per-minute`), from all users together: requests from claude.ai come from Anthropic's servers, so users cannot be told apart by address. At most four commands run at the same time.

## Try it on your computer

```bash
pipx install --force "tper-cli[remote]"
tper mcp --http          # http://127.0.0.1:8000/mcp, for programs on this computer only
```

## Put it on a server

You need a machine with Docker and a domain name that points to it. claude.ai needs HTTPS on port 443; [Caddy](https://caddyserver.com/) gets the certificate by itself.

**1.** Create `mcp.env`, readable only by you (`chmod 600 mcp.env`):

```bash
TPER_MCP_PUBLIC_URL=https://tper.example.com
# the output of: openssl rand -hex 32
TPER_MCP_TOKEN=...
```

For the login use the variables [below](#google-or-github-login) instead of the token, or with it.

**2.** Next to it, `compose.yaml`:

```yaml
services:
  tper:
    build: https://github.com/rolench/tper-cli.git
    env_file: mcp.env
    volumes: ["data:/data"]
    restart: unless-stopped
    read_only: true
    tmpfs: ["/tmp"]
    cap_drop: ["ALL"]
    security_opt: ["no-new-privileges:true"]
  caddy:
    image: caddy:2
    command: caddy reverse-proxy --from tper.example.com --to tper:8000
    ports: ["80:80", "443:443"]
    volumes: ["caddy:/data"]
    restart: unless-stopped
volumes:
  data:
  caddy:
```

For an open server, leave the token out and add `command: ["--public"]` to the `tper` service.

**3.** Start it and check it:

```bash
docker compose up -d --build
curl https://tper.example.com/health                                            # {"status":"ok"}
curl -s -o /dev/null -w '%{http_code}\n' -X POST https://tper.example.com/mcp   # 401, unless the server is open
```

**On a hosting platform**, deploy the `Dockerfile`, store the variables as secrets and add `--port N` if the platform expects a port other than 8000. Use one instance: the limit of calls is counted in memory.

## Google or GitHub login

Anyone can sign in with Google or GitHub, but only the accounts you list get an answer. The server asks only who they are, and reads nothing from their account.

| Variable | Value |
|---|---|
| `TPER_MCP_OAUTH` | `google` or `github` |
| `TPER_MCP_OAUTH_CLIENT_ID`, `TPER_MCP_OAUTH_CLIENT_SECRET` | From the OAuth application you create, see below |
| `TPER_MCP_ALLOWED_USERS` | Separated by commas. Google: e-mail addresses. GitHub: user names or, better, numeric ids (`https://api.github.com/users/NAME`), which cannot pass to someone else. A user name made only of digits is not accepted: use its id |
| `TPER_MCP_PUBLIC_URL` | Required: the public address, `https://`, without a path |

- **GitHub:** *Settings → Developer settings → OAuth Apps → New OAuth App*. Authorization callback URL: `https://tper.example.com/auth/callback`.
- **Google:** [Google Cloud console](https://console.cloud.google.com/auth/clients) → *Create client* → *Web application*. Authorized redirect URI: `https://tper.example.com/auth/callback`.

The state of the logins is kept in `/data/fastmcp`, so keep that volume. After changing the list, run `docker compose up -d`.

## Connect it

**claude.ai and the phone:** on the web, *Customize → Connectors*, add a custom connector with the address `https://tper.example.com/mcp`. Choose the sign-in that matches the server: OAuth for the Google or GitHub login, API key sent as `Authorization: Bearer` for a token, no sign-in for an open server. The connector is then available in the mobile app too, with the same account. See the [Claude documentation](https://support.claude.com/en/articles/11175166-get-started-with-custom-connectors-using-remote-mcp).

**Claude Code:**

```bash
claude mcp add --scope user --transport http tper https://tper.example.com/mcp \
  --header "Authorization: Bearer $TPER_MCP_TOKEN"
```

With the login, leave out the header, then run `/mcp` in a session and choose to authenticate.

## Troubleshooting

| Problem | What to do |
|---|---|
| `unsafeOrInvalidSetup` at start | The message says which setting is missing or wrong. |
| `missingDependency` | Install the `remote` extra, not only `mcp`. |
| `401` | The token is missing or wrong, or the account is not in `TPER_MCP_ALLOWED_USERS`. |
| `redirect_uri` error | The callback set at Google or GitHub must be exactly your public address followed by `/auth/callback`. |
| `421` | The `Host` header is not the one of `TPER_MCP_PUBLIC_URL`: fix the variable, or make the proxy pass the original host. |
| `rateLimited` | More than `--max-per-minute` calls in a minute. |
