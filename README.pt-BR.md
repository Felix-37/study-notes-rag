# Study Notes RAG

[English](README.md) · [Español](README.es.md) · **Português** · [简体中文](README.zh-CN.md)

> Tradução ainda não revisada por um falante nativo. Em caso de dúvida, vale a [versão em inglês](README.md). Correções são bem-vindas.

Faça perguntas sobre as suas próprias anotações de estudo e receba respostas que citam a anotação e a página de onde vieram. Se a resposta não estiver nas suas anotações, o sistema avisa.

É uma API pequena que você executa no seu computador, com a sua própria chave do Gemini ou com um modelo local por meio do Ollama. Não há versão hospedada, cadastro nem telemetria.

```json
{
  "status": "answered",
  "answer": "You used phenolphthalein [1]. Methyl orange does not work because it changes colour in an acidic medium, before the equivalence point [1].",
  "sources": [
    { "number": 1, "note_id": 1, "title": "Acids and bases", "page": 3, "excerpt": "Titulamos 25 mL de vinagre diluido con hidróxido de sodio..." }
  ]
}
```

A pergunta estava em inglês e a anotação, um PDF, em espanhol.

## Início rápido

Você precisa do Docker e de uma [chave da API do Gemini](https://aistudio.google.com/apikey). Leia [Privacidade](#privacidade) antes de enviar qualquer coisa.

```bash
git clone https://github.com/Felix-37/study-notes-rag.git
cd study-notes-rag
cp .env.example .env      # preencha GEMINI_API_KEY, JWT_SECRET e POSTGRES_PASSWORD
docker compose up --build --detach
docker compose exec api python -m app.cli create-user ana
```

Abra <http://localhost:8000/docs>, clique em **Authorize**, entre com o usuário criado e experimente `POST /notes` e `POST /query`.

<details>
<summary>Sem Docker (Python 3.12 ou mais recente, SQLite)</summary>

```bash
python3 -m venv .venv          # Windows: py -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install --require-hashes -r requirements.txt
cp .env.example .env           # preencha GEMINI_API_KEY
alembic upgrade head
python -m app.cli create-user ana
uvicorn app.main:app
```

</details>

<details>
<summary>Com Ollama, para que nada saia do seu computador</summary>

```bash
ollama pull embeddinggemma
ollama pull qwen3.5:4b
```

Defina `LLM_PROVIDER=ollama` no `.env` e inicie como acima. Essa opção é experimental: foi testada com respostas simuladas e ainda não a executei com um modelo real. Se o Ollama roda no Linux e a API no Docker, o Ollama também precisa escutar na rede do Docker.

</details>

## Como funciona

```mermaid
flowchart LR
    A[TXT, MD ou PDF] --> B[Divisão por página<br>e parágrafo]
    B --> C[Embedding de<br>cada trecho]
    C --> D[(SQLite ou<br>PostgreSQL)]
    Q[Pergunta] --> E[Embedding]
    E --> F[Os 4 trechos mais<br>próximos desse usuário]
    D --> F
    F --> G[O modelo responde<br>com citações]
    G --> H{Alguma citação<br>válida?}
    H -- sim --> I[Resposta e trechos]
    H -- não --> J[not_found]
```

| Endpoint | O que faz |
|---|---|
| `POST /auth/login` | Retorna um token válido por 12 horas |
| `POST /notes` | Envia um arquivo `.txt`, `.md` ou `.pdf` |
| `GET /notes` | Lista as suas anotações |
| `DELETE /notes/{id}` | Exclui uma anotação e os seus trechos |
| `POST /query` | Responde a uma pergunta com base nas suas anotações |
| `POST /auth/delete-account` | Exclui a conta e tudo o que há nela |

As contas são administradas pelo terminal do servidor: `python -m app.cli create-user`, `reset-password` e `reindex`. O último é necessário depois de trocar o provedor ou o modelo de embeddings.

## Funciona?

Escrevi oito anotações de cursos fictícios, de sistemas operacionais a química, em inglês e espanhol, e 30 perguntas sobre elas. Algumas estão em um idioma diferente do da anotação, e oito pedem coisas que as anotações não dizem. Com `gemini-embedding-2` e `gemini-3.5-flash-lite`, em 22 de dezembro de 2026:

| Medição | Resultado |
|---|---|
| A passagem certa veio em primeiro lugar na busca | 22 de 22 |
| Resposta correta que cita essa passagem | 22 de 22 |
| Disse `not_found` quando as anotações não tinham a resposta | 8 de 8 |

É um teste pequeno que eu mesmo escrevi, com apenas 17 trechos onde buscar: mostra que o sistema funciona, mas não como ele se comporta com centenas de anotações. Também foi fácil demais para diferenciar dois tamanhos de trecho, pois 800 e 1.200 caracteres tiveram a mesma pontuação. As respostas corretas são verificadas com um padrão que procura o dado principal. Uma medição anterior deu 7 de 8 na última linha: a resposta dizia que as anotações não informavam a data, mas não foi marcada como `not_found`. Deixei essa instrução mais clara, verifiquei com perguntas novas e medi tudo de novo.

As [perguntas](eval/questions.json) e [todas as respostas](eval/results.json) estão no repositório. Para repetir o teste com a sua chave, execute `python -m eval.run`.

## Decisões de projeto

- **Sem banco de dados vetorial.** Cada usuário tem no máximo 2.000 trechos, então a busca compara todos eles em Python. Isso evita mais um serviço, e seria a primeira coisa a mudar para uma coleção maior.
- **As respostas precisam de evidência.** O modelo tem de informar quais passagens usou. Descarto os números que não existem e, sem nenhum válido, o resultado é `not_found`. Os trechos exibidos vêm do banco de dados, não do modelo.
- **Sem cadastro público.** Quem executa o servidor paga pela chave, então só essa pessoa cria contas.
- **Poucas dependências.** O provedor é chamado por HTTP a partir de um único arquivo, [`llm.py`](app/services/llm.py), que também é o único ponto por onde as anotações saem do processo.

## Privacidade

- **No servidor:** o nome de usuário, um hash bcrypt da senha, e o título, o texto extraído e os vetores de cada anotação. O arquivo original não é guardado. Quem executa o servidor pode ler as anotações.
- **Com o Gemini:** o Google recebe o título e o texto de cada anotação enviada, cada pergunta e as passagens usadas para respondê-la. No plano gratuito, o Google pode usar esse conteúdo para melhorar os seus produtos e pessoas podem revisá-lo, portanto [não envie informações pessoais ou confidenciais](https://aistudio.google.com/docs/terms#unpaid-services). Esses termos também definem a idade mínima de 18 anos e exigem o plano pago para oferecer o aplicativo a usuários do Espaço Econômico Europeu, da Suíça ou do Reino Unido.
- **Com o Ollama:** as anotações e perguntas vão apenas para o endereço em `OLLAMA_BASE_URL`, que por padrão é o seu computador.
- **A página `/docs`** carrega os seus scripts de uma CDN pública, e o seu navegador se conecta a ela. A API em si não precisa disso.

### Antes de colocar em uma rede

O Docker publica a porta apenas em `127.0.0.1`. Não há HTTPS nem limite de tentativas de login, então não exponha o serviço à internet como está. O [SECURITY.md](SECURITY.md) lista o que está coberto e o que não está.

## Limites

- PDFs digitalizados não funcionam, porque não há OCR. Os arquivos de texto devem estar em UTF-8.
- Até 5 MB, 100 páginas e 200.000 caracteres por arquivo, e 2.000 trechos por usuário.
- O plano gratuito do Gemini processa 100 trechos por minuto. Uma anotação maior espera o minuto seguinte e pode levar vários.
- Cada pergunta é independente: não há histórico de conversa.
- Não há interface web além de `/docs`. É a próxima coisa que eu gostaria de adicionar.

## Como contribuir

Veja [CONTRIBUTING.md](CONTRIBUTING.md). Licença [MIT](LICENSE).
