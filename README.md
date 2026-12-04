# Transcritor

Site simples: recebe um vídeo/áudio (arquivo ou link), devolve o texto para copiar. Depois de transcrever, dá para baixar o vídeo (links) ou só o áudio em MP3; os arquivos são apagados em 30 minutos.
Transcrição: Whisper large-v3-turbo via Groq. Download de links: yt-dlp.

## Como publicar (Render, grátis)

### 1. Pegar a chave do Groq
1. Entre em https://console.groq.com e crie uma conta grátis.
2. Menu **API Keys** → **Create API Key** → copie a chave (começa com `gsk_`). Guarde para o passo 3.

### 2. Subir os arquivos no GitHub
1. Crie uma conta grátis em https://github.com.
2. Clique em **New repository**, dê o nome `transcritor` e marque **Private**. Depois clique em **Create repository**.
3. Na página do repositório, clique em **uploading an existing file**.
4. Arraste os 5 arquivos desta pasta: `app.py`, `index.html`, `Dockerfile`, `requirements.txt` e `README.md`.
5. Clique em **Commit changes**.

### 3. Publicar no Render
1. Crie uma conta grátis em https://render.com, entrando com o GitHub.
2. Clique em **New +** → **Web Service** e escolha o repositório `transcritor`. Se ele não aparecer, dê acesso a ele no GitHub.
3. Preencha:
   - **Language/Runtime:** Docker
   - **Instance Type:** Free
4. Em **Environment Variables**, adicione:
   - `GROQ_API_KEY` = a chave do passo 1
   - `SENHA` (opcional) = se existir, o site pede essa senha antes de transcrever.
5. Clique em **Deploy**. Em uns 5 minutos aparece o endereço do site, algo como `https://transcritor-xxxx.onrender.com`.

No plano grátis, o site "dorme" depois de 15 min sem uso. Quando você abrir de novo, ele leva uns 50 segundos para acordar.

### 4. (Opcional) Cookies da conta extra, para YouTube e Instagram
1. No Chrome, abra uma **janela anônima** e entre na conta criada só para isso (YouTube e/ou Instagram).
2. Instale a extensão **Get cookies.txt LOCALLY**, permita que ela rode no modo anônimo e exporte os cookies do site.
3. **Feche a janela anônima sem sair da conta.** Se você sair, os cookies param de valer.
4. No Render, abra **Environment**, crie a variável `COOKIES` e cole nela todo o conteúdo do arquivo `cookies.txt`. Dá para juntar o do YouTube e o do Instagram no mesmo campo, um embaixo do outro.

Mesmo com cookies, o YouTube às vezes bloqueia servidores. Quando isso acontecer, baixe o vídeo e envie o arquivo.

## Teste, nesta ordem
1. Um arquivo pequeno de áudio ou vídeo. Isso testa a chave do Groq e a conversão.
2. Um link do TikTok.
3. Um link de Reel do Instagram.
4. Um link do YouTube.
