# Kyanos Virtual Try-On API

API Flask para aplicar uma peça de roupa à foto de uma pessoa usando `models/gemini-3.1-flash-image`. A interface web é uma bancada de desenvolvimento; a UI de produto e o pedido final podem viver no `frontend-kyanos` usando o mesmo contrato.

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

### Criar um virtual try-on

`POST /api/v1/try-ons`

```bash
curl -X POST http://127.0.0.1:5000/api/v1/try-ons \
	-F "person_image=@./person.jpg" \
	-F "garment_image=@./garment.png" \
	-F "prompt=Criar um virtual try-on fotorrealista, preservando rosto, pose e fundo; vestir a pessoa com a peça da segunda imagem" \
	-F "image_size=1K"
```

O pedido usa `multipart/form-data`. `person_image`, `garment_image` e `prompt` são obrigatórios. O prompt é definido integralmente pelo cliente e encaminhado ao Gemini sem composição adicional no servidor. As imagens aceitam JPEG, PNG ou WebP até 10 MB cada; o pedido completo está limitado a 20 MB. `image_size` (`1K`, `2K` ou `4K`) é opcional.

No browser, envie um `FormData` sem definir manualmente o header `Content-Type`:

```javascript
const body = new FormData();
body.append("person_image", personFile);
body.append("garment_image", garmentFile);
body.append("prompt", "Create a photorealistic virtual try-on and preserve the person's identity, pose and background.");

const response = await fetch("http://127.0.0.1:5000/api/v1/try-ons", {
	method: "POST",
	body,
});
```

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