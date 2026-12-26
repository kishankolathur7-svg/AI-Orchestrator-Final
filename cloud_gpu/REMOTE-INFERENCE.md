# Remote GPU integration
Nexus supports an explicitly configured OpenAI-compatible **chat completions** endpoint. This requires a GPU host that permits serving inference through an authenticated network endpoint. It is not a free unlimited server or a virtual GPU added to Windows.

The optional interactive notebook in this directory uses your previously tested Tesla T4 / Qwen2.5-Coder combination. Colab sessions are for active notebook work, and may stop or consume compute units. Nexus deliberately does not tunnel an interactive notebook into a permanent service or automate keep-alives.

If you later have an authorized host:
1. Deploy an OpenAI-compatible inference service (e.g. a suitable GPU-backed model server) according to that host's instructions. Use an authentication token, HTTPS, a request timeout, explicit resource controls, and a model compatible with the GPU.
2. In the Nexus root .env set:
   ```dotenv
   REMOTE_URL=https://your-authorized-host.example/v1/chat/completions
   REMOTE_API_KEY=your-server-token
   REMOTE_MODEL=exact-served-model-id
   REMOTE_ALLOW=true
   REMOTE_DAILY_LIMIT=10
   ```
   The example URL is a placeholder; do not use it as-is. Only HTTPS is permitted except for local loopback HTTP. Nexus never follows endpoint redirects.
3. Enable Hybrid and cloud consent in Settings. Add remote to provider priority where desired. On AI infrastructure choose Test this provider. Review evidence.
4. Stop the GPU host when not needed. Nexus automatically skips remote when it is unconfigured, rate/budget-limited, or in cooldown.

The local request cap is not a measurement of GPU compute units. Your hosting provider controls pricing, billing and session availability.
