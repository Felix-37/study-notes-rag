# Study Notes RAG

[English](README.md) · [Español](README.es.md) · [Português](README.pt-BR.md) · **简体中文**

> 本译文尚未经母语者校对。如有出入，以[英文版](README.md)为准。欢迎指正。

针对你自己的学习笔记提问，得到的答案会注明出自哪篇笔记、哪一页。如果笔记里没有答案，它会直接告诉你。

这是一个在你自己电脑上运行的小型 API，可以使用你自己的 Gemini 密钥，也可以通过 Ollama 使用本地模型。没有托管版本，没有注册，也没有遥测。

```json
{
  "status": "answered",
  "answer": "You used phenolphthalein [1]. Methyl orange does not work because it changes colour in an acidic medium, before the equivalence point [1].",
  "sources": [
    { "number": 1, "note_id": 1, "title": "Acids and bases", "page": 3, "excerpt": "Titulamos 25 mL de vinagre diluido con hidróxido de sodio..." }
  ]
}
```

这里的问题是英文，而笔记是一份西班牙语 PDF。

## 快速开始

你需要 Docker 和一个 [Gemini API 密钥](https://aistudio.google.com/apikey)。上传任何内容之前，请先阅读[隐私](#隐私)。

```bash
git clone https://github.com/Felix-37/study-notes-rag.git
cd study-notes-rag
cp .env.example .env      # 填写 GEMINI_API_KEY、JWT_SECRET 和 POSTGRES_PASSWORD
docker compose up --build --detach
docker compose exec api python -m app.cli create-user ana
```

打开 <http://localhost:8000/docs>，点击 **Authorize** 登录，然后试试 `POST /notes` 和 `POST /query`。

<details>
<summary>不使用 Docker（Python 3.12 或更新版本，SQLite）</summary>

```bash
python3 -m venv .venv          # Windows: py -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install --require-hashes -r requirements.txt
cp .env.example .env           # 填写 GEMINI_API_KEY
alembic upgrade head
python -m app.cli create-user ana
uvicorn app.main:app
```

</details>

<details>
<summary>使用 Ollama，数据不离开你的电脑</summary>

```bash
ollama pull embeddinggemma
ollama pull qwen3.5:4b
```

在 `.env` 中设置 `LLM_PROVIDER=ollama`，然后按上面的步骤启动。此方式仍是实验性的：只用模拟响应测试过，我还没有用真实模型运行过。如果 Ollama 运行在 Linux 上而 API 运行在 Docker 中，Ollama 还需要监听 Docker 网络。

</details>

## 工作原理

```mermaid
flowchart LR
    A[TXT、MD 或 PDF] --> B[按页面和<br>段落切分]
    B --> C[为每个片段<br>生成向量]
    C --> D[(SQLite 或<br>PostgreSQL)]
    Q[问题] --> E[生成向量]
    E --> F[该用户最相近的<br>4 个片段]
    D --> F
    F --> G[模型回答<br>并给出引用]
    G --> H{有有效<br>引用吗？}
    H -- 是 --> I[答案和原文摘录]
    H -- 否 --> J[not_found]
```

| 接口 | 作用 |
|---|---|
| `POST /auth/login` | 返回一个 12 小时内有效的令牌 |
| `POST /notes` | 上传 `.txt`、`.md` 或 `.pdf` 文件 |
| `GET /notes` | 列出你的笔记 |
| `DELETE /notes/{id}` | 删除一篇笔记及其片段 |
| `POST /query` | 根据你的笔记回答问题 |
| `POST /auth/delete-account` | 删除账户及其全部内容 |

账户在服务器的终端中管理：`python -m app.cli create-user`、`reset-password` 和 `reindex`。更换服务商或向量模型之后，需要运行最后一个命令。

## 效果如何

我为几门虚构的课程（从操作系统到化学）写了八篇英文和西班牙文笔记，并针对它们写了 30 个问题。部分问题与笔记使用不同的语言，另有八个问题的答案并不在笔记中。使用 `gemini-embedding-2` 和 `gemini-3.5-flash-lite`，2026 年 12 月 22 日的结果如下：

| 测量项目 | 结果 |
|---|---|
| 正确段落在搜索中排在第一位 | 22 / 22 |
| 答案正确并引用了该段落 | 22 / 22 |
| 笔记中没有答案时返回 `not_found` | 8 / 8 |

这是我自己编写的小型测试，可搜索的片段只有 17 个：它说明整个流程可以工作，但不能说明面对数百篇笔记时的表现。它也太简单，无法区分两种片段大小：800 和 1,200 个字符的得分相同。答案是否正确，是用匹配关键信息的模式来检查的。之前的一次测量中，最后一行的结果是 7 / 8：答案说明了笔记没有给出日期，但没有标记为 `not_found`。我把这条指令写得更清楚，用新的问题验证后，重新测量了全部项目。

[问题](eval/questions.json)和[全部答案](eval/results.json)都在仓库中。要用你自己的密钥重复测试，请运行 `python -m eval.run`。

## 设计取舍

- **不使用向量数据库。** 每个用户最多 2,000 个片段，因此搜索直接在 Python 中逐一比较。这样可以少维护一个服务；如果数据量更大，这会是首先要改的地方。
- **答案必须有依据。** 模型必须说明用到了哪些段落。不存在的编号会被丢弃，如果没有任何有效引用，结果就是 `not_found`。摘录来自数据库，而不是模型。
- **不开放注册。** 密钥的费用由运行服务器的人承担，所以只有这个人能创建账户。
- **依赖很少。** 只有一个文件 [`llm.py`](app/services/llm.py) 通过 HTTP 调用服务商，它也是笔记离开本进程的唯一出口。

## 隐私

- **服务器上保存：** 用户名、密码的 bcrypt 哈希，以及每篇笔记的标题、提取出的文本和向量。原始文件不会保留。运行服务器的人可以读到笔记内容。
- **使用 Gemini 时：** Google 会收到你上传的每篇笔记的标题和文本、每个问题，以及用于回答的段落。在免费层级，Google 可能用这些内容改进其产品，也可能有人工审核，因此[请勿提交个人或机密信息](https://aistudio.google.com/docs/terms#unpaid-services)。该条款还规定最低年龄为 18 岁；向欧洲经济区、瑞士或英国的用户提供本应用时，必须使用付费层级。
- **使用 Ollama 时：** 笔记和问题只会发送到 `OLLAMA_BASE_URL` 指定的地址，默认就是你的电脑。
- **`/docs` 页面**会从公共 CDN 加载脚本，因此你的浏览器会与其建立连接。API 本身不需要它。

### 接入网络之前

Docker 只在 `127.0.0.1` 上开放端口。项目没有 HTTPS，也不限制登录尝试次数，所以请不要直接暴露到互联网。[SECURITY.md](SECURITY.md) 说明了哪些风险已覆盖、哪些没有。

## 限制

- 不支持扫描版 PDF，因为没有 OCR。文本文件应使用 UTF-8 编码。
- 每个文件最多 5 MB、100 页、200,000 个字符，每个用户最多 2,000 个片段。
- Gemini 免费层级每分钟处理 100 个片段。更长的笔记会等到下一分钟继续，可能需要几分钟。
- 每个问题相互独立，没有对话历史。
- 除 `/docs` 外没有网页界面。这是我接下来最想添加的功能。

## 参与贡献

请阅读 [CONTRIBUTING.md](CONTRIBUTING.md)。许可证：[MIT](LICENSE)。
