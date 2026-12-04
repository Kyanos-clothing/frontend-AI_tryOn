# Kyanos Virtual Try-On Studio

Playground local para preparar experiências de prova virtual com uma fotografia da pessoa, uma imagem da peça e um prompt. A estrutura em Python, o servidor FastAPI e a interface estática seguem o [Kyanos AI Studio do ai-clothing-classifier](https://github.com/Kyanos-clothing/ai-clothing-classifier), a partir do commit `45df6f2`.

## Começar

Com Python 3.10 ou superior e GNU Make, instala as dependências e inicia o Studio:

```sh
make install
make dev
```

`make install` cria um ambiente virtual em `.venv` no Linux e no WSL, ou em `.venv-windows` no Windows. Os restantes comandos do Makefile usam esse ambiente sem precisares de o ativar.

Se o Ubuntu indicar que falta o módulo `venv` ou o `ensurepip`, instala `python3-venv` com `sudo apt install python3-venv` e repete `make install`.

Podes alterar a porta com `make dev PORT=8000` ou escolher o Python que cria o ambiente com `make install PYTHON=python3.12`.

Se estiveres a usar PowerShell sem GNU Make, os comandos equivalentes para arrancar são:

```powershell
python -m venv .venv-windows
.\.venv-windows\Scripts\python.exe -m pip install -e .
.\.venv-windows\Scripts\python.exe app.py
```

Abre [127.0.0.1:7860](http://127.0.0.1:7860). Com o ambiente virtual ativado, também podes iniciar com `kyanos-tryon-studio --port 7860`.

1. Seleciona ou arrasta a foto da pessoa e a foto da peça. São aceites ficheiros JPEG, PNG e WebP até 10 MB e 32 megapíxeis por imagem.
2. Escreve um prompt ou escolhe uma das sugestões. Podes indicar a resolução pretendida e uma etiqueta de modelo para distinguir experiências.
3. Seleciona **Validar teste**. A API valida as entradas e devolve as dimensões das imagens e o tempo de processamento. O histórico permite voltar a preencher a configuração dos últimos dez testes na página.

O Studio arranca em modo de validação local. A validação não requer chaves, modelos ou chamadas externas e não gera uma imagem. As pré-visualizações e o histórico são temporários e os uploads não são guardados pela aplicação.

## API e integração

A documentação interativa está em [`/docs`](http://127.0.0.1:7860/docs) e o esquema em `/openapi.json`. `GET /api/v1/health` devolve a lista de modelos registados e os limites das entradas.

`POST /api/v1/try-ons` recebe os campos `person_image`, `garment_image`, `prompt`, `image_size`, `model` e `validate_only` em multipart. Por exemplo:

```powershell
curl.exe http://127.0.0.1:7860/api/v1/try-ons `
  -F "person_image=@pessoa.jpg" `
  -F "garment_image=@peca.png" `
  -F "prompt=Vestir a pessoa com a peça da segunda imagem e preservar o rosto e a pose." `
  -F "image_size=2K" `
  -F "model=experiencia-a" `
  -F "validate_only=true"
```

Em validação, a resposta tem estado `validated` e `output: null`. Com um modelo, tem estado `completed` e `output` contém `text` e `images`. Um pedido de geração sem modelos disponíveis devolve HTTP 503. As respostas do endpoint incluem `X-Request-ID`.

Para ligar um modelo, implementa `TryOnModel.generate(TryOnInput) -> TryOnOutput` em [`try_on.py`](src/kyanos_tryon/try_on.py) e passa uma instância a `create_app(models={"nome-do-modelo": adapter})` em [`webapp.py`](src/kyanos_tryon/webapp.py). O adaptador recebe os bytes das imagens, o prompt sem alterações e a resolução solicitada. A interface deteta os modelos registados e apresenta as imagens devolvidas no painel de resultados.

## Estrutura e testes

- `src/kyanos_tryon/webapp.py` serve a interface e trata os pedidos.
- `src/kyanos_tryon/try_on.py` define os dados e o contrato do adaptador.
- `src/kyanos_tryon/web_assets/` contém o HTML, CSS e JavaScript do Studio.
- `tests/` verifica a API em modo de validação e com um adaptador de teste.

Usa `make test` para correr os testes ou `make check` para correr o Ruff e os testes. Para testar sem GNU Make:

```powershell
.\.venv-windows\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv-windows\Scripts\python.exe -m pytest
```
