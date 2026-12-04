"""Transcritor: recebe arquivo ou link, devolve o texto. Nada fica guardado."""
import os
import glob
import shutil
import subprocess
import tempfile

import requests
from flask import Flask, jsonify, request, send_file

GROQ_KEY = os.environ.get("GROQ_API_KEY", "")
SENHA = os.environ.get("SENHA", "")          # opcional: protege o site
COOKIES = os.environ.get("COOKIES", "")      # opcional: cookies.txt da conta só para isso
MODELO = os.environ.get("MODELO", "whisper-large-v3-turbo")
GROQ_URL = "https://api.groq.com/openai/v1/audio/transcriptions"
PEDACO_SEG = 20 * 60                          # pedaços de 20 min (< 25 MB cada)

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 1024 * 1024 * 1024  # 1 GB


class ErroAmigavel(Exception):
    pass


@app.get("/")
def pagina():
    return send_file(os.path.join(os.path.dirname(__file__), "index.html"))


@app.get("/logo.png")
def logo():
    return send_file(os.path.join(os.path.dirname(__file__), "logo.png"), max_age=86400)


@app.get("/config")
def config():
    return jsonify(precisa_senha=bool(SENHA))


def baixar_link(url, pasta):
    cmd = ["yt-dlp", "-f", "bestaudio/best", "--no-playlist", "--no-progress",
           "-o", os.path.join(pasta, "midia.%(ext)s"), url]
    if COOKIES:
        cookie_path = os.path.join(pasta, "cookies.txt")
        with open(cookie_path, "w", encoding="utf-8") as f:
            f.write(COOKIES)
        cmd[1:1] = ["--cookies", cookie_path]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    arquivos = glob.glob(os.path.join(pasta, "midia.*"))
    if r.returncode != 0 or not arquivos:
        err = (r.stderr or "").lower()
        if "youtu" in url and ("sign in" in err or "bot" in err):
            raise ErroAmigavel("O YouTube bloqueou o download deste vídeo. Baixe o vídeo e envie o arquivo aqui.")
        if "instagram" in url and ("login" in err or "rate" in err or "empty media" in err):
            raise ErroAmigavel("O Instagram bloqueou o download (pediu login). Baixe o vídeo e envie o arquivo aqui.")
        if "private" in err:
            raise ErroAmigavel("Este vídeo é privado. Baixe o vídeo e envie o arquivo aqui.")
        if "unsupported url" in err:
            raise ErroAmigavel("Esse link não é de um site suportado.")
        ultima = (r.stderr or "").strip().splitlines()[-1:] or ["erro desconhecido"]
        raise ErroAmigavel("Não consegui baixar esse link (" + ultima[0][:200] + "). Baixe o vídeo e envie o arquivo aqui.")
    return arquivos[0]


def extrair_audio(entrada, pasta):
    """Converte para mp3 mono leve e corta em pedaços de 20 min."""
    padrao = os.path.join(pasta, "parte_%03d.mp3")
    r = subprocess.run(
        ["ffmpeg", "-hide_banner", "-loglevel", "error", "-i", entrada, "-vn",
         "-ac", "1", "-ar", "16000", "-b:a", "32k",
         "-f", "segment", "-segment_time", str(PEDACO_SEG), padrao],
        capture_output=True, text=True, timeout=900)
    partes = sorted(glob.glob(os.path.join(pasta, "parte_*.mp3")))
    if r.returncode != 0 or not partes:
        raise ErroAmigavel("Esse arquivo não tem áudio que eu consiga ler.")
    return partes


def transcrever(parte, idioma):
    dados = {"model": MODELO, "response_format": "text", "temperature": "0"}
    if idioma:
        dados["language"] = idioma
    with open(parte, "rb") as f:
        r = requests.post(GROQ_URL, headers={"Authorization": "Bearer " + GROQ_KEY},
                          data=dados, files={"file": (os.path.basename(parte), f, "audio/mpeg")},
                          timeout=600)
    if r.status_code == 429:
        raise ErroAmigavel("Limite grátis do Groq atingido por agora. Tente de novo daqui a pouco.")
    if r.status_code == 401:
        raise ErroAmigavel("A chave do Groq está errada ou faltando (GROQ_API_KEY).")
    if r.status_code != 200:
        raise ErroAmigavel("O Groq recusou o áudio: " + r.text[:200])
    return r.text.strip()


@app.post("/transcrever")
def rota_transcrever():
    if not SENHA:
        return jsonify(erro="Falta configurar a SENHA do site (variável SENHA)."), 500
    if request.headers.get("X-Senha", "") != SENHA:
        return jsonify(erro="Senha errada."), 401
    if not GROQ_KEY:
        return jsonify(erro="Falta configurar a chave do Groq (GROQ_API_KEY) no site."), 500

    idioma = request.form.get("idioma", "pt")
    link = (request.form.get("link") or "").strip()
    arquivo = request.files.get("arquivo")

    pasta = tempfile.mkdtemp()
    try:
        if arquivo and arquivo.filename:
            entrada = os.path.join(pasta, "upload" + os.path.splitext(arquivo.filename)[1])
            arquivo.save(entrada)
        elif link.startswith("http"):
            entrada = baixar_link(link, pasta)
        else:
            return jsonify(erro="Envie um arquivo ou cole um link."), 400

        partes = extrair_audio(entrada, pasta)
        textos = [transcrever(p, idioma) for p in partes]
        return jsonify(texto="\n\n".join(t for t in textos if t))
    except ErroAmigavel as e:
        return jsonify(erro=str(e)), 422
    except requests.RequestException:
        return jsonify(erro="Não consegui falar com o Groq agora. Tente de novo."), 502
    except subprocess.TimeoutExpired:
        return jsonify(erro="Demorou demais. Tente um vídeo menor ou envie o arquivo."), 504
    finally:
        shutil.rmtree(pasta, ignore_errors=True)  # não guarda nada


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=7860)
