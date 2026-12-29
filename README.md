# Lightweight Receiver

Receives signed deploy requests from GitHub Actions and redeploys the matching Portainer stack straight away. It's reached through a Cloudflare Tunnel, so no port forwarding is required and Portainer itself is never exposed.

```
trigger: merge to main
            → shared workflow builds and publishes the image
            → signed request to https://deploy.example.com/hook
            → Cloudflare Tunnel → receiver checks it → Portainer stack webhook → redeploy
```

## Safety

Requests must be signed with the shared secret and are rejected after 5 minutes. The receiver can only call the webhooks listed in `TARGETS`. It has no Docker access and has no published ports.

## Configuration

| Variable | Required | Description |
|----------|----------|-------------|
| `WEBHOOK_SECRET` | Yes | Shared secret. Must match `DEPLOY_SECRET` in each calling repo |
| `TARGETS` | Yes | One `owner/repo=portainer-webhook-url` per line. Repo names, not image names |
| `PORT` | No | Port to listen on (default `8080`) |

## Setup

### 1. Get a Portainer webhook for each stack to deploy

In Portainer, open the stack, go to the Editor tab and turn on the stack webhook. Copy the URL, then click Update the stack.

Replace the start of the URL with a hostname that has a valid certificate, e.g. via
Nginx Proxy Manager:

```
https://portainer.example.com/api/stacks/webhooks/<id>
```

The receiver rejects Portainer's self-signed certificate.

### 2. Generate the shared secret

On your server (i.e. Linux) or via git bash if you are on windows:

```sh
openssl rand -hex 32
```

Keep it somewhere safe. It goes in Portainer (step 4) and in each calling repo (step 6).

### 3. Create the Cloudflare Tunnel

In the Cloudflare dashboard, go to **Zero Trust → Networks → Tunnels**, create a **Cloudflared** tunnel, and copy its token. Don't add a public hostname yet.

### 4. Deploy the stack in Portainer

```yaml
services:
  receiver:
    image: ghcr.io/hannah-personal/receiver:latest
    container_name: receiver
    restart: unless-stopped
    read_only: true
    environment:
      WEBHOOK_SECRET: ${WEBHOOK_SECRET}
      TARGETS: |
        hannah-personal/my-app=${MY_APP_WEBHOOK}

  cloudflared:
    image: cloudflare/cloudflared:latest
    container_name: cloudflared
    restart: unless-stopped
    command: tunnel --no-autoupdate run
    environment:
      TUNNEL_TOKEN: ${TUNNEL_TOKEN}
```

Set `WEBHOOK_SECRET`, `TUNNEL_TOKEN` and each webhook URL under **Environment variables** on the stack page. The receiver's log should show:

```
receiver listening on port 8080 for: hannah-personal/my-app
```

### 5. Add the public hostname

In the tunnel's settings, add a public hostname:

| Field | Value |
|-------|-------|
| Subdomain / domain | `deploy` / `example.com` |
| Service URL | `http://receiver:8080` |
| Path (optional) | `^/hook$` |
| Service type | `HTTP` |


Cloudflare creates the DNS record. `receiver` works as a hostname because both containers are in the same stack.

### 6. Set up the first calling repo

In the repo, go to **Settings → Secrets and variables → Actions** and add:

| Secret | Value |
|--------|-------|
| `DEPLOY_URL` | `https://deploy.example.com/hook` |
| `DEPLOY_SECRET` | The secret from step 2 |

Then use the shared workflow with `deploy: true`:

```yaml
jobs:
  image:
    uses: hannah-personal/shared-workflows/.github/workflows/docker-publish.yml@v1
    with:
      image: my-app
      deploy: true
    secrets:
      DEPLOY_URL: ${{ secrets.DEPLOY_URL }}
      DEPLOY_SECRET: ${{ secrets.DEPLOY_SECRET }}
```

Merge a change, and the workflow's **Trigger deploy** step should succeed. The receiver logs `deploy requested`, then `redeploy triggered`.

## Adding another repo

1. Turn on its stack's webhook in Portainer (step 1).
2. Add a line to `TARGETS` and its webhook variable, then update the receiver stack.
3. Add `DEPLOY_URL` and `DEPLOY_SECRET` to the repo, and set `deploy: true` (step 6).

Each stack should be redeployed by one thing only - This is an update/replacement for the older [deployer](https://github.com/hannah-personal/lightweight-deployer)

## Troubleshooting

| Symptom | Likely cause |
|---------|--------------|
| `rejected: bad signature` | `DEPLOY_SECRET` in the repo doesn't match `WEBHOOK_SECRET` |
| `rejected: request too old` | The sending machine's clock is wrong, or a request was replayed |
| `no target configured` | The repo isn't in `TARGETS`, or its name is misspelled there |
| `redeploy failed: ... CERTIFICATE_VERIFY_FAILED` | The webhook URL uses Portainer's self-signed certificate (see step 1) |
| Workflow step fails with a connection error | The tunnel is down: check the `cloudflared` logs and the tunnel status in Cloudflare |

## Development

`main` is protected: changes go through a pull request. Builds use the shared `docker-publish` workflow. Pull requests build the image as a check, and merging to `main` publishes it to GHCR.