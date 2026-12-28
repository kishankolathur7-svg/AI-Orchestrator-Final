# AI Orchestrator — OpenVINO in hosted mode

This patch applies to the AI-Orchestrator-Production package after the Workspace
Performance update. It retains the current login, Neon database, existing
account keys, encryption key, admin dashboard, and cloud routing.

## Installation on Windows
1. Stop the running server with Ctrl+C; back up the project and data securely.
2. Extract the archive and copy its files over the existing AI-Orchestrator
   directory, preserving the included paths. Do not replace .env.production,
   hosted_cli.py, the encryption key, or hosted-data. No migration needed.
3. In the existing Python environment, only if OpenVINO is not already installed:

   ```powershell
   python -m pip install -r requirements-openvino.txt
   python -c "from openvino import Core; import openvino_genai; print(Core().available_devices)"
   ```

4. Find the directory of your working OpenVINO IR model, which contains
   openvino_model.xml (and the corresponding weights and tokenizer files).
   Append these values to your **existing** .env.production, replacing the
   example directory with your actual model directory:

   ```dotenv
   NEXUS_OPENVINO_MODEL_DIR=D:/Models/Qwen3.5-4B-INT4
   NEXUS_OPENVINO_DEVICE=GPU
   NEXUS_OPENVINO_ALLOW_USERS=false
   NEXUS_OPENVINO_MAX_TOKENS=2048
   NEXUS_OPENVINO_MAX_INPUT_CHARS=24000
   ```

   No new encryption key or database URL is needed. GPU is an example: use a
   working CPU, GPU or NPU device validated in the desktop environment.
   By default only administrators may use the server device. Set
   NEXUS_OPENVINO_ALLOW_USERS=true only to intentionally share the device;
   every regular-user local inference is charged against that account's AI
   quota. The regular-user shared *cloud* pool does not fund local inference.
   The input-character cap is a conservative guard, not a measured context
   window in tokens. Reduce it if the device runs out of memory.

5. Run the tests, then start the hosted application using the new wrapper.
   The wrapper loads only the five OpenVINO variables, then invokes the
   existing hosted_cli.py unchanged. The normal CLI alone does not read those
   five .env.production values. OS environment variables take precedence.

   ```powershell
   python -m unittest discover -s tests -v
   python hosted_openvino_cli.py check
   python hosted_openvino_cli.py serve
   ```

6. Open http://127.0.0.1:8000/login (or your configured loopback origin).
   Log in as the administrator and press Ctrl+F5. Open Settings, select
   **OpenVINO · server GPU / CPU / NPU**, set local output tokens (768 for a
   quick test, up to 2048 for engineering), and save. Then select
   **AI Infrastructure → OpenVINO (server) → Test this provider**.
   A configured card is not proof of actual device success; run the test.

## Hybrid
Select Hybrid and choose a provider priority of openvino,groq,nvidia,gemini,openrouter
to try local inference first. Alternatively use groq,nvidia,gemini,openrouter,openvino
to try eligible cloud routes first. The local route requires explicit inclusion
in the order. Cloud consent is required for external calls; when not granted,
Hybrid with an eligible local route uses only the local device. A direct named
probe never silently falls back. The existing no-fallback rule on cloud content
filtering, account exhaustion, suspended access and revoked consent is retained.
No model path or device can be set through tenant requests. The authenticated
server's model path is not returned to browsers.

## Resource and deployment boundaries
- One loaded native pipeline and one active local inference across the hosted
  process. Busy device attempts fail fast, without charging quota for the busy
  attempt. Cloud inference retains its existing bounded concurrency.
- No hard cancellation of an in-progress native generation or guaranteed
  latency: input/output limits bound the request, but a native driver stall
  requires operator intervention. Failed native sessions discard their
  pipeline before future use. Real device and model behavior remains to test.
- Hosted authentication and state still require Neon connectivity. Local
  inference avoids external AI provider calls, but this hosted app is not
  fully offline.
- The model and runtime are installed on the server machine, not the browser.
  Deploying the website to Render does not automatically attach your Windows
  GPU. A production server needs compatible hardware, the optional
  requirements-openvino.txt runtime, model files, and operator environment
  variables. Keep the model and credentials private and outside Git.
- Local token counts are not measured by the existing native engine; evidence
  records attempts, completion status, and wall-clock latency, not fabricated
  token counts.
- Tested with local SQLite account fixtures, mocked OpenVINO engine and cloud
  transport, and frontend view tests. Neither live Neon nor real Intel hardware
  is accessible from the test environment.
