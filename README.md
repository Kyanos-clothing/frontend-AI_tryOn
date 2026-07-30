# Gemini Image API

API Flask para receber pedidos de geração de imagem e responder usando `models/gemini-3.1-flash-lite-image`. A interface web é um cliente de teste do mesmo endpoint público.

## Setup

1. Create a Google AI Studio API key at <https://aistudio.google.com/apikey>.
2. Copy `.env.example` to `.env` and replace the placeholder with your key.
3. Install and run the app:

```powershell
py -m pip install -r requirements.txt
py app.py
```

4. Abra <http://127.0.0.1:5000> para usar a UI de teste.

A chave é lida apenas pelo servidor Flask e nunca é enviada ao navegador.

## API

### Criar uma geração

`POST /api/v1/generations`

```bash
curl -X POST http://127.0.0.1:5000/api/v1/generations \
	-H "Content-Type: application/json" \
	-d '{"prompt":"Um tênis futurista em um estúdio branco","temperature":1,"image_size":"1K"}'
```

Resposta:

```json
{
	"id": "2a09f217-b59c-47c7-9c1a-8787fef49ff1",
	"status": "completed",
	"model": "models/gemini-3.1-flash-lite-image",
	"output": {
		"text": "",
		"images": [
			{
				"mime_type": "image/png",
				"data_url": "data:image/png;base64,..."
			}
		]
	}
}
```

O identificador também é retornado no header `X-Request-ID`. Erros seguem o formato `{ "id", "status": "failed", "error": { "code", "message" } }`.

### Estado do serviço

`GET /api/v1/health` informa se o servidor está ativo e se a chave Gemini foi configurada.

A especificação completa está em [`openapi.yaml`](openapi.yaml).

## Testes

```powershell
py -m unittest -v
```