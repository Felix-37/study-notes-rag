# Study Notes RAG

[English](README.md) · **Español** · [Português](README.pt-BR.md) · [简体中文](README.zh-CN.md)

Haz preguntas sobre tus propios apuntes y recibe respuestas que citan el apunte y la página de donde salen. Si la respuesta no está en tus apuntes, te lo dice.

Es una API pequeña que ejecutas en tu computador, con tu propia clave de Gemini o con un modelo local mediante Ollama. No hay versión alojada, registro ni telemetría.

```json
{
  "status": "answered",
  "answer": "You used phenolphthalein [1]. Methyl orange does not work because it changes colour in an acidic medium, before the equivalence point [1].",
  "sources": [
    { "number": 1, "note_id": 1, "title": "Acids and bases", "page": 3, "excerpt": "Titulamos 25 mL de vinagre diluido con hidróxido de sodio..." }
  ]
}
```

La pregunta estaba en inglés y el apunte, un PDF, en español.

## Inicio rápido

Necesitas Docker y una [clave de la API de Gemini](https://aistudio.google.com/apikey). Lee [Privacidad](#privacidad) antes de subir algo.

```bash
git clone https://github.com/Felix-37/study-notes-rag.git
cd study-notes-rag
cp .env.example .env      # completa GEMINI_API_KEY, JWT_SECRET y POSTGRES_PASSWORD
docker compose up --build --detach
docker compose exec api python -m app.cli create-user ana
```

Abre <http://localhost:8000/docs>, pulsa **Authorize**, inicia sesión y prueba `POST /notes` y `POST /query`.

<details>
<summary>Sin Docker (Python 3.12 o posterior, SQLite)</summary>

```bash
python3 -m venv .venv          # Windows: py -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install --require-hashes -r requirements.txt
cp .env.example .env           # completa GEMINI_API_KEY
alembic upgrade head
python -m app.cli create-user ana
uvicorn app.main:app
```

</details>

<details>
<summary>Con Ollama, para que nada salga de tu computador</summary>

```bash
ollama pull embeddinggemma
ollama pull qwen3.5:4b
```

Pon `LLM_PROVIDER=ollama` en `.env` y arranca como arriba. Esta opción es experimental: está probada con respuestas simuladas y todavía no la he ejecutado con un modelo real. Si Ollama corre en Linux y la API en Docker, Ollama también debe escuchar en la red de Docker.

</details>

## Cómo funciona

```mermaid
flowchart LR
    A[TXT, MD o PDF] --> B[División por página<br>y párrafo]
    B --> C[Embedding de<br>cada fragmento]
    C --> D[(SQLite o<br>PostgreSQL)]
    Q[Pregunta] --> E[Embedding]
    E --> F[Los 4 fragmentos más<br>cercanos de ese usuario]
    D --> F
    F --> G[El modelo responde<br>con citas]
    G --> H{¿Alguna cita<br>válida?}
    H -- sí --> I[Respuesta y extractos]
    H -- no --> J[not_found]
```

| Endpoint | Qué hace |
|---|---|
| `POST /auth/login` | Devuelve un token válido durante 12 horas |
| `POST /notes` | Sube un archivo `.txt`, `.md` o `.pdf` |
| `GET /notes` | Lista tus apuntes |
| `DELETE /notes/{id}` | Borra un apunte y sus fragmentos |
| `POST /query` | Responde una pregunta a partir de tus apuntes |
| `POST /auth/delete-account` | Borra la cuenta y todo su contenido |

Las cuentas se administran desde la terminal del servidor: `python -m app.cli create-user`, `reset-password` y `reindex`. Este último hace falta después de cambiar de proveedor o de modelo de embeddings.

## ¿Funciona?

Escribí ocho apuntes de cursos ficticios, de sistemas operativos a química, en inglés y español, y 30 preguntas sobre ellos. Algunas están en un idioma distinto al del apunte, y ocho piden cosas que los apuntes no dicen. Con `gemini-embedding-2` y `gemini-3.5-flash-lite`, el 22 de diciembre de 2026:

| Medición | Resultado |
|---|---|
| El pasaje correcto salió primero en la búsqueda | 22 de 22 |
| Respuesta correcta que cita ese pasaje | 22 de 22 |
| Dijo `not_found` cuando los apuntes no tenían la respuesta | 8 de 8 |

Es una prueba pequeña que escribí yo mismo, con solo 17 fragmentos donde buscar: muestra que el sistema funciona, pero no cómo se comporta con cientos de apuntes. También resultó demasiado fácil para distinguir dos tamaños de fragmento, porque 800 y 1.200 caracteres obtuvieron la misma nota. Las respuestas correctas se comprueban con un patrón que busca el dato clave. Una medición anterior dio 7 de 8 en la última fila: la respuesta decía que los apuntes no daban la fecha, pero no quedó marcada como `not_found`. Aclaré esa instrucción, la comprobé con preguntas nuevas y volví a medir todo.

Las [preguntas](eval/questions.json) y [todas las respuestas](eval/results.json) están en el repositorio. Para repetir la prueba con tu clave, ejecuta `python -m eval.run`.

## Decisiones de diseño

- **Sin base de datos vectorial.** Cada usuario tiene como máximo 2.000 fragmentos, así que la búsqueda los compara todos en Python. Eso ahorra un servicio más, y sería lo primero que cambiaría para una colección mayor.
- **Las respuestas necesitan evidencia.** El modelo debe indicar qué pasajes usó. Descarto los números que no existen y, sin ninguno válido, el resultado es `not_found`. Los extractos salen de la base de datos, no del modelo.
- **Sin registro público.** Quien ejecuta el servidor paga la clave, así que solo esa persona crea cuentas.
- **Pocas dependencias.** Al proveedor se le llama por HTTP desde un solo archivo, [`llm.py`](app/services/llm.py), que es también el único lugar por el que los apuntes salen del proceso.

## Privacidad

- **En el servidor:** el nombre de usuario, un hash bcrypt de la contraseña, y el título, el texto extraído y los vectores de cada apunte. El archivo original no se guarda. Quien ejecuta el servidor puede leer los apuntes.
- **Con Gemini:** Google recibe el título y el texto de cada apunte que subes, cada pregunta y los pasajes usados para responderla. En el plan gratuito Google puede usar ese contenido para mejorar sus productos y puede haber personas que lo revisen, así que [no envíes información personal ni confidencial](https://aistudio.google.com/docs/terms#unpaid-services). Esos términos también fijan una edad mínima de 18 años y exigen el plan de pago para ofrecer la aplicación a usuarios del Espacio Económico Europeo, Suiza o el Reino Unido.
- **Con Ollama:** los apuntes y las preguntas solo van a la dirección de `OLLAMA_BASE_URL`, que por defecto es tu computador.
- **La página `/docs`** carga sus scripts desde una CDN pública, y tu navegador se conecta a ella. La API en sí no la necesita.

### Antes de ponerlo en una red

Docker publica el puerto solo en `127.0.0.1`. No hay HTTPS ni límite de intentos de inicio de sesión, así que no lo expongas a internet tal como está. [SECURITY.md](SECURITY.md) detalla qué está cubierto y qué no.

## Límites

- Los PDF escaneados no funcionan, porque no hay OCR. Los archivos de texto deben estar en UTF-8.
- Hasta 5 MB, 100 páginas y 200.000 caracteres por archivo, y 2.000 fragmentos por usuario.
- El plan gratuito de Gemini procesa 100 fragmentos por minuto. Un apunte más largo espera al minuto siguiente y puede tardar varios.
- Cada pregunta es independiente: no hay historial de conversación.
- No hay más interfaz web que `/docs`. Es lo próximo que me gustaría agregar.

## Contribuir

Consulta [CONTRIBUTING.md](CONTRIBUTING.md). Licencia [MIT](LICENSE).
