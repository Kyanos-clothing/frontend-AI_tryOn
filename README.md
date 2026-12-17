# Kyanos Virtual Try-On Studio

Kyanos Studio is a local playground for virtual try-on experiments using a person photo, a garment photo, and a prompt. Its Python package, FastAPI server, and static interface follow the [Kyanos AI Studio in ai-clothing-classifier](https://github.com/Kyanos-clothing/ai-clothing-classifier) at commit `45df6f2`.

## Getting started

Use Python 3.10 or later and GNU Make to install the dependencies and start the Studio.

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
.\.venv-windows\Scripts\python.exe app.py
```

Open [127.0.0.1:7860](http://127.0.0.1:7860). With the virtual environment active, you can also run `kyanos-tryon-studio --port 7860`.

1. Select or drag in the person and garment photos. The Studio accepts JPEG, PNG, and WebP files up to 10 MB and 32 megapixels per image.
2. Write a prompt or choose a preset. Select a resolution and, optionally, enter a model label to distinguish your experiments.
3. Select **Validate test**. The API checks the inputs and returns the image dimensions and processing time. Use the session history to restore the settings from any of the last ten tests.

The Studio starts in local validation mode with `make dev`. Validation checks the inputs and does not generate an image. Previews and history last for the current page session. The Studio does not retain uploads.

## Test prompts with Cloudflare Workers AI

In WSL, run `make install` to install the Studio dependencies. Then export your Cloudflare credentials and start the playground.

```bash
read -r -p "Cloudflare Account ID: " CF_ACCOUNT_ID
read -rs -p "Workers AI API token: " CF_API_TOKEN
printf '\n'
export CF_ACCOUNT_ID CF_API_TOKEN
make dev-cloudflare
```

If the credentials are already set in the same shell, start with `export CF_ACCOUNT_ID CF_API_TOKEN`. The Studio backend uses the token to call Workers AI and keeps it out of the browser and repository.

Open [127.0.0.1:7860](http://127.0.0.1:7860), add both photos, and select **FLUX.2 [klein] 4B (Cloudflare)** under **Test settings → Model**. Edit the prompt and choose **Generate try-on**. The Studio forwards the prompt as written, with the person photo as image 0 and the garment photo as image 1. It resizes each reference image to at most 480 pixels on its longer edge. The output uses 1K resolution and seed 42. A local GPU is optional for this workflow. [Cloudflare FLUX.2 [klein] 4B documentation](https://developers.cloudflare.com/workers-ai/models/flux-2-klein-4b/)

Use this prompt to repeat the shirt replacement experiment.

```text
Replace only the shirt on the person in image 0 with the garment from image 1. Preserve the face, hair, pose, trousers, accessories, and background.
```

To select between the local and Cloudflare models in one session, set up the local runtime and run `make dev-flux CLOUDFLARE=1` with the Cloudflare credentials exported.

## Run FLUX.2 [klein] 4B locally

On WSL, set up the managed PyTorch ROCm runtime as described in the classifier repository. With a CUDA or ROCm GPU visible to PyTorch, run:

```sh
make install-flux
make dev-flux
```

The install target detects the ROCm runtime when `rocm` is on your PATH and reuses its PyTorch installation in a separate `.venv-flux` environment. To select a different GPU-enabled Python, run `make install-flux FLUX_PYTHON=/path/to/python`.

Open [127.0.0.1:7860](http://127.0.0.1:7860), add both photos, and choose **Generate try-on**. The first generation downloads approximately 16 GB of Diffusers weights from Hugging Face. Subsequent generations reuse the cached weights. Photos and prompts are processed locally. The FLUX adapter supports 1K output, with the longer edge at 1,024 pixels and the aspect ratio based on the person photo. On ROCm, each reference image is capped at 512 pixels on its longer edge to reduce attention memory.

The Studio passes the person photo followed by the garment photo and the prompt to the [FLUX.2 [klein] 4B pipeline](https://huggingface.co/black-forest-labs/FLUX.2-klein-4B). It uses four inference steps and a fixed seed so prompt experiments can be compared.

## API and integration

The interactive API reference is available at [`/docs`](http://127.0.0.1:7860/docs), and the OpenAPI schema is at `/openapi.json`. `GET /api/v1/health` returns the registered models, their labels and supported output sizes, which models run remotely, and the input limits.

`POST /api/v1/try-ons` accepts the multipart fields `person_image`, `garment_image`, `prompt`, `image_size`, `model`, and `validate_only`.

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
