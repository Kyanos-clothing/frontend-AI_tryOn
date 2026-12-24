# Kyanos Virtual Try-On Studio

Kyanos Studio is a local playground for virtual try-on experiments using a person photo, a garment photo, and a prompt. Its Python package, FastAPI server, and static interface follow the [Kyanos AI Studio in ai-clothing-classifier](https://github.com/Kyanos-clothing/ai-clothing-classifier) at commit `45df6f2`.

## Getting started

Use Python 3.10 or later and GNU Make. Run `make install` once, then use `make dev` to start the Studio with the available Cloudflare and local GPU models.

```sh
make install
make dev
```

`make install` creates a virtual environment in `.venv` on Linux and WSL or `.venv-windows` on Windows. The Makefile uses that environment automatically.

If Ubuntu reports that `venv` or `ensurepip` is missing, run `sudo apt install python3-venv`, then retry `make install`.

Use `make dev PORT=8000` to change the port or `make install PYTHON=python3.12` to select the interpreter that creates the environment.

In PowerShell, you can start the Studio directly.

```powershell
python -m venv .venv-windows
.\.venv-windows\Scripts\python.exe -m pip install -e .
.\.venv-windows\Scripts\python.exe app.py --auto
```

Open [127.0.0.1:7860](http://127.0.0.1:7860). With the virtual environment active, you can also run `kyanos-tryon-studio --auto --port 7860`.

1. Select or drag in the person and garment photos. The Studio accepts JPEG, PNG, and WebP files up to 10 MB and 32 megapixels per image.
2. Open **Test settings**, choose a model, and write a prompt or choose a preset. Cloudflare is selected by default when both models are available.
3. Select **Generate try-on**. Use the session history to restore the settings from any of the last ten tests, including the selected model.

When neither model is available, **Validate test** checks the inputs and returns the image dimensions and processing time. Unavailable models are shown with setup instructions in **Test settings**. Previews and history last for the current page session. The Studio does not retain uploads.

## Import Shopify product data

Choose **Import product data** and paste a product link, handle, or Shopify product ID. The Studio loads the main garment photo and selects the full gallery for the collage. A link with a variant ID uses that variant's photo when available. The **Product try-on** preset identifies image 0 as the person to edit and image 1 as the garment reference. The Studio appends the product name, type, description, composition, and any selected variant details as JSON. You can inspect that block in **Test settings** and copy the full catalogue record in the import dialog.

After the test, you can preview or download the collage. To send separate images for comparison, turn off **Combine garment angles into one image** and select up to two extra views.

Set `SHOPIFY_STORE_DOMAIN` and `SHOPIFY_STOREFRONT_PRIVATE_TOKEN` in the Studio's `.env`, or point the Studio at the site's existing configuration without copying the token:

```sh
python app.py --auto --shopify-config ../kyanos/.env.local
```

## Test prompts with Cloudflare Workers AI

Create a `.env` file next to the Makefile once and fill in `CF_ACCOUNT_ID` and `CF_API_TOKEN`. If the file is missing, copy the example to get started.

```bash
cp .env.example .env
```

Run `make dev` from the project directory. The Studio reads `.env` on startup, and exported credentials take precedence. Restart the Studio after editing `.env`. Git ignores the file, and the token is used only by the backend.

Open [127.0.0.1:7860](http://127.0.0.1:7860), add both photos, and select **FLUX.2 [klein] 4B (Cloudflare)** under **Test settings → Model**. Edit the prompt and choose **Generate try-on**. The Studio forwards the prompt as written, with the person photo as image 0 and the garment photo as image 1. It resizes each reference image to at most 480 pixels on its longer edge. The output uses 1K resolution and seed 42. A local GPU is optional for this workflow. [Cloudflare FLUX.2 [klein] 4B documentation](https://developers.cloudflare.com/workers-ai/models/flux-2-klein-4b/)

Use this prompt to repeat the shirt replacement experiment.

```text
Replace only the shirt on the person in image 0 with the garment from image 1. Preserve the face, hair, pose, trousers, accessories, and background.
```

## Deploy a prompt for review

Start the Studio on [localhost](http://127.0.0.1:7860) with GitHub CLI installed and signed in. If you have not signed in, run `gh auth login --hostname github.com` once in the terminal where you run the Studio.

Edit the prompt in **Test settings**, then choose **Deploy prompt** next to **Generate try-on**. The Studio commits the editor text to [`prompts/try-on.json`](src/kyanos_tryon/prompts/try-on.json) on a new branch in `Kyanos-clothing/frontend-AI_tryOn` and opens a pull request against `main`. Follow **View pull request** to review and merge it. The PR contains the prompt file change. The Studio sends the prompt text to GitHub and keeps the uploaded photos in the test flow.

The Studio and the API Worker read that same file. Restart the Studio from the merged revision to load the new default in the editor. Deploying the Worker from the merged revision updates the prompt used by the site API. Explicit prompts still work in the Studio for experiments.

## Run FLUX.2 [klein] 4B locally

On WSL, set up the managed PyTorch ROCm runtime as described in the classifier repository. With a CUDA or ROCm GPU visible to PyTorch, run:

```sh
make install-flux
make dev
```

The install target detects the ROCm runtime when `rocm` is on your PATH and reuses its PyTorch installation in a separate `.venv-flux` environment. `make dev` uses this environment when it exists. To select a different GPU-enabled Python, run `make install-flux FLUX_PYTHON=/path/to/python`.

Open [127.0.0.1:7860](http://127.0.0.1:7860), choose **FLUX.2 [klein] 4B (Local GPU)** in **Test settings**, add both photos, and choose **Generate try-on**. The first generation downloads approximately 16 GB of Diffusers weights from Hugging Face. Subsequent generations reuse the cached weights. Photos and prompts are processed locally. The FLUX adapter supports 1K output, with the longer edge at 1,024 pixels and the aspect ratio based on the person photo. On ROCm, each reference image is capped at 512 pixels on its longer edge to reduce attention memory.

The Studio passes the person photo first and then the garment reference images to the [FLUX.2 [klein] 4B pipeline](https://huggingface.co/black-forest-labs/FLUX.2-klein-4B), along with the prompt. It uses four inference steps and a fixed seed so prompt experiments can be compared.

## Site API Worker

The API in [`worker/`](worker/) uses the same FLUX.2 [klein] 4B model and versioned prompt as the Studio. It prepares the two photos with Cloudflare Images and returns the generated image bytes. The Worker sets the prompt, model, and seed, and appends the product facts sent by the storefront's Shopify lookup. [Workers AI model](https://developers.cloudflare.com/workers-ai/models/flux-2-klein-4b/) · [Images binding](https://developers.cloudflare.com/images/optimization/binding/)

| Endpoint | Contract |
| --- | --- |
| `GET /api/v1/health` | Returns the service status and model ID. |
| `POST /api/v1/try-ons` | Takes `person_image` and `garment_image` as multipart files, plus optional `product_context` as JSON with `title` and any of `productType`, `description`, `composition`, and `variant`. Supports JPEG, PNG, and WebP up to 10 MB and 32 megapixels per image. A successful response contains the image bytes and their `Content-Type`. |

Errors return JSON with `id`, `error.code`, and `error.message`. Responses include `X-Request-ID` and `Cache-Control: no-store`.

Use Node.js 22 or later. On Windows, run these commands in PowerShell from the repository root.

```powershell
npm.cmd --prefix worker ci
npm.cmd --prefix worker test
npm.cmd --prefix worker run dev
```

With Node.js available in WSL or Linux, use `npm --prefix worker ci` once, then `make test-api` and `make dev-api`. Wrangler starts the API on [127.0.0.1:8787](http://127.0.0.1:8787/api/v1/health). The automated tests simulate Workers AI. Add `-- --local` to the npm dev command to check health and upload validation offline. For image generation through the Workers AI binding, sign in with `npm --prefix worker exec -- wrangler login` and start the regular dev command.

If the Studio's `.env` already has `CF_ACCOUNT_ID` and `CF_API_TOKEN`, you can start the local API with `npm --prefix worker run dev:rest` (`npm.cmd` on Windows). This runs the same API Worker locally and uses the Workers AI REST API for generation with the token. To use it from the storefront, run the Worker and the storefront on the same host so Wrangler can resolve the `TRY_ON` service binding.

```powershell
curl.exe --fail-with-body http://127.0.0.1:8787/api/v1/try-ons `
  -F "person_image=@person.jpg" `
  -F "garment_image=@garment.png" `
  --output try-on.jpg
```

The Worker config disables public and preview URLs. The site's server-side Worker can reach it through a Cloudflare service binding called `TRY_ON`, targeting `kyanos-try-on-api` in the same account. [Cloudflare HTTP service bindings](https://developers.cloudflare.com/workers/runtime-apis/bindings/service-bindings/http/)

Deploy `kyanos-try-on-api` before deploying the storefront version that sends `product_context`.

## Studio API

The interactive API reference is available at [`/docs`](http://127.0.0.1:7860/docs), and the OpenAPI schema is at `/openapi.json`. `GET /api/v1/health` returns the available models, their labels and supported output sizes, which models run remotely, and the input limits. It also reports setup instructions for unavailable models when auto-detection is enabled.

`POST /api/v1/try-ons` accepts the multipart fields `person_image`, `garment_image`, `prompt`, `image_size`, `model`, and `validate_only`. Send extra photos as repeated `garment_references` fields and set `combine_garment_views=true` to combine them as a sheet. Optionally pass `product_context` as a JSON object encoded in a text field.

```powershell
curl.exe http://127.0.0.1:7860/api/v1/try-ons `
  -F "person_image=@person.jpg" `
  -F "garment_image=@garment.png" `
  -F "prompt=Dress the person in the garment from the second image and preserve their face and pose." `
  -F "image_size=2K" `
  -F "model=experiment-a" `
  -F "validate_only=true"
```

Validation returns status `validated` and `output: null`. Successful generation returns status `completed` with `text` and `images` in `output`. A generation request without a registered model returns HTTP 503. Endpoint responses include `X-Request-ID`.

To connect a model, implement the `TryOnModel.generate(TryOnInput) -> TryOnOutput` contract defined in [`try_on.py`](src/kyanos_tryon/try_on.py). Pass the adapter to `create_app(models={"model-name": adapter})` in [`webapp.py`](src/kyanos_tryon/webapp.py). The adapter receives the image bytes, the original prompt, and the requested resolution. The interface detects registered models and displays their images in the results panel.

## Project structure and tests

- `src/kyanos_tryon/webapp.py` serves the interface and handles API requests.
- `src/kyanos_tryon/try_on.py` defines the adapter contract and data types.
- `src/kyanos_tryon/workers_ai.py` connects the Studio to FLUX.2 [klein] 4B on Cloudflare.
- `src/kyanos_tryon/web_assets/` contains the Studio's HTML, CSS, and JavaScript.
- `tests/` covers the API in validation mode and the Workers AI request and response handling.

Use `make test` to run the test suite or `make check` to run Ruff and the tests. In PowerShell, you can run the tests directly.

```powershell
.\.venv-windows\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv-windows\Scripts\python.exe -m pytest
```
