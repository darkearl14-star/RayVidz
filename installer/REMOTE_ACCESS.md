# RAYVIDZ remote access

RAYVIDZ can run as a studio Hub on one PC and as a full studio on other PCs. Approved, available GPU workers can claim queued 3D production renders from the Hub and return the finished MP4 for Hub validation.

## Install mode

Choose **Prepare protected LAN / tunnel access** in RAYVIDZ Setup. The app binds to `0.0.0.0:8000`, generates a browser token and an agent token, and encrypts both for the current Windows account. Use **Show access tokens** in the setup app to copy them when needed. The desktop shortcut starts RAYVIDZ with those settings.

The browser token is entered at the studio sign-in prompt. Agent clients send the agent token in `X-RayVidz-Agent-Token`; when network access is enabled, they must also authenticate the host API with the browser token as a bearer token or session cookie.

## Internet tunnel

For internet access, use a named Cloudflare Tunnel and put a Cloudflare Access policy in front of the hostname. Route the tunnel to `http://127.0.0.1:8000` on the same PC. Cloudflare requires an account and a domain for a locally managed public hostname. RAYVIDZ Setup does not log in to Cloudflare, publish a hostname, or store a tunnel credential.

1. Install `cloudflared` from Cloudflare's official [download page](https://developers.cloudflare.com/tunnel/downloads/).
2. Create a named tunnel and hostname in Cloudflare Zero Trust.
3. Add an Access policy for your admin identity. If Cloudflare Access protects worker API requests, also allow a Service Auth policy for worker clients; paste that service token into the worker connection form.
4. Run the tunnel on the Hub PC. Keep the browser and agent tokens private.
5. Use the Cloudflare hostname from a remote browser or agent. Do not port-forward the RAYVIDZ port on your router.

RAYVIDZ's tokens protect its API, while Cloudflare Access limits who can reach the public hostname. Keep both protections enabled for internet access.

## GPU worker enrollment

On the Hub, open **GPU sharing** and create a one-use invitation. It expires after 30 minutes. On the worker PC, open **GPU sharing**, enter the Hub URL and invitation, and request access. The Hub admin must approve the request before the worker can turn on **Available for sharing GPU**. Enrollment requires an NVIDIA GPU detected by `nvidia-smi`. Each worker receives its own random credential; the Hub stores only its hash, and the worker stores its credential protected for the current Windows account.

Approval is performed by an authenticated user in the Hub studio. This version uses the existing shared Hub access token; named accounts and separate admin roles are not implemented yet.

If Cloudflare Access uses a service-auth policy for worker API requests, enter that service token on the worker connection form. Otherwise, leave those fields blank. The worker polls the Hub over HTTPS for remote Hub URLs. Keep the worker app running and the PC awake while it is available; only 3D production renders are dispatched to remote workers. Blender uses EEVEE, but this version does not collect per-render GPU utilization telemetry. Other exports remain on the Hub. If a worker is offline, a queued production render waits until an approved available worker reconnects. The current transfer supports procedural scenes and referenced audio assets, not arbitrary image or mesh files.
