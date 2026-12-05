"""Transcritor: recebe arquivo ou link, devolve o texto.
O vídeo/áudio fica disponível para baixar por 30 min e depois é apagado."""
import os
import glob
import json
import re
import secrets
import shutil
import subprocess
import tempfile
import time

import requests
from flask import Flask, jsonify, request, send_file

GROQ_KEY = os.environ.get("GROQ_API_KEY", "")
SENHA = os.environ.get("SENHA", "")          # opcional: protege o site
COOKIES = os.environ.get("COOKIES", "")      # opcional: cookies.txt da conta só para isso
MODELO = os.environ.get("MODELO", "whisper-large-v3-turbo")
GROQ_URL = "https://api.groq.com/openai/v1/audio/transcriptions"
PEDACO_SEG = 20 * 60                          # pedaços de 20 min (< 25 MB cada)
GUARDA = os.path.join(tempfile.gettempdir(), "transcritor-baixar")
VALIDADE_SEG = 30 * 60                        # arquivos para baixar somem em 30 min
FORMATO_VIDEO = ("bv*[vcodec^=avc][height<=1080]+ba[ext=m4a]/b[ext=mp4][height<=1080]"
                 "/bv*[height<=1080]+ba/b[height<=1080]/b")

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


def baixar_link(url, pasta, formato=FORMATO_VIDEO, prefixo="midia"):
    """Baixa o vídeo (até 1080p, mp4). Devolve (caminho, título)."""
    cmd = ["yt-dlp", "-f", formato, "--merge-output-format", "mp4",
           "--no-playlist", "--no-progress", "--no-simulate", "--print", "after_move:%(title)s",
           "-o", os.path.join(pasta, prefixo + ".%(ext)s"), url]
    if COOKIES:
        cookie_path = os.path.join(pasta, "cookies.txt")
        with open(cookie_path, "w", encoding="utf-8") as f:
            f.write(COOKIES)
        cmd[1:1] = ["--cookies", cookie_path]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    finally:
        if COOKIES:
            try:
                os.remove(os.path.join(pasta, "cookies.txt"))
            except OSError:
                pass
    arquivos = [a for a in glob.glob(os.path.join(pasta, prefixo + ".*")) if not a.endswith((".part", ".ytdl"))]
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
    titulo = ((r.stdout or "").strip().splitlines() or [""])[-1]
    return max(arquivos, key=os.path.getsize), titulo


def tem_faixa(arquivo, tipo):
    """tipo 'a' = som, 'v' = imagem."""
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", tipo,
                        "-show_entries", "stream=index", "-of", "csv=p=0", arquivo],
                       capture_output=True, text=True, timeout=60)
    return bool(r.stdout.strip())


def garantir_audio(url, pasta, video):
    """Se o vídeo veio mudo (formato só de imagem), baixa o som à parte e junta."""
    if tem_faixa(video, "a"):
        return video
    try:
        som, _ = baixar_link(url, pasta, "ba/b", "som")
    except ErroAmigavel:
        raise ErroAmigavel("Esse vídeo veio sem som e não consegui baixar o áudio dele.")
    if not tem_faixa(som, "a"):
        raise ErroAmigavel("Esse vídeo não tem som.")
    junto = os.path.join(pasta, "final.mp4")
    for codec in (["-c", "copy"], ["-c:v", "copy", "-c:a", "aac", "-b:a", "192k"]):
        r = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", video, "-i", som,
                            "-map", "0:v:0", "-map", "1:a:0", "-shortest", *codec, junto],
                           capture_output=True, text=True, timeout=600)
        if r.returncode == 0:
            os.remove(video)
            os.remove(som)
            return junto
    os.remove(video)
    return som   # não deu para juntar: fica pelo menos o som


def nome_limpo(texto):
    texto = re.sub(r'[\\/:*?"<>|\r\n\t]+', " ", texto or "").strip(" .")
    return re.sub(r"\s+", " ", texto)[:80] or "midia"


def limpar_antigos():
    """Apaga o que passou de 30 min."""
    if not os.path.isdir(GUARDA):
        return
    agora = time.time()
    for d in os.listdir(GUARDA):
        caminho = os.path.join(GUARDA, d)
        try:
            if agora - os.path.getmtime(caminho) > VALIDADE_SEG:
                shutil.rmtree(caminho, ignore_errors=True)
        except OSError:
            pass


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
    if SENHA and request.headers.get("X-Senha", "") != SENHA:
        return jsonify(erro="Senha errada."), 401
    if not GROQ_KEY:
        return jsonify(erro="Falta configurar a chave do Groq (GROQ_API_KEY) no site."), 500

    limpar_antigos()
    idioma = request.form.get("idioma", "pt")
    link = (request.form.get("link") or "").strip()
    arquivo = request.files.get("arquivo")

    os.makedirs(GUARDA, exist_ok=True)
    pid = secrets.token_urlsafe(16)
    pasta = os.path.join(GUARDA, pid)
    os.makedirs(pasta)
    trechos = os.path.join(pasta, "trechos")
    os.makedirs(trechos)
    deu_certo = False
    try:
        if arquivo and arquivo.filename:
            entrada = os.path.join(pasta, "midia" + os.path.splitext(arquivo.filename)[1].lower())
            arquivo.save(entrada)
            nome = nome_limpo(os.path.splitext(arquivo.filename)[0])
            tem_video = False   # o vídeo enviado já é seu: só oferece o áudio
        elif link.startswith("http"):
            entrada, titulo = baixar_link(link, pasta)
            entrada = garantir_audio(link, pasta, entrada)
            nome = nome_limpo(titulo)
            tem_video = tem_faixa(entrada, "v")
        else:
            return jsonify(erro="Envie um arquivo ou cole um link."), 400

        partes = extrair_audio(entrada, trechos)
        # Daqui em diante o arquivo já está aqui: mesmo se a transcrição falhar,
        # ele fica disponível para baixar (ex.: Reels só com música).
        with open(os.path.join(pasta, "info.json"), "w", encoding="utf-8") as f:
            json.dump({"entrada": os.path.basename(entrada), "nome": nome}, f)
        deu_certo = True
        aviso = ""
        try:
            texto = "\n\n".join(t for t in (transcrever(p, idioma) for p in partes) if t)
        except ErroAmigavel as e:
            texto, aviso = "", str(e)
        except requests.RequestException:
            texto, aviso = "", "Não consegui falar com o Groq agora."
        if not texto and not aviso:
            aviso = "Não foi detectada fala (pode ser só música)."
        if aviso:
            aviso += " O vídeo e o áudio estão aqui para baixar, se quiser."
        return jsonify(texto=texto, aviso=aviso, id=pid, video=tem_video)
    except ErroAmigavel as e:
        return jsonify(erro=str(e)), 422
    except requests.RequestException:
        return jsonify(erro="Não consegui falar com o Groq agora. Tente de novo."), 502
    except subprocess.TimeoutExpired:
        return jsonify(erro="Demorou demais. Tente um vídeo menor ou envie o arquivo."), 504
    finally:
        shutil.rmtree(trechos, ignore_errors=True)
        if not deu_certo:
            shutil.rmtree(pasta, ignore_errors=True)


@app.get("/baixar/<pid>/<tipo>")
def rota_baixar(pid, tipo):
    limpar_antigos()
    if not re.fullmatch(r"[A-Za-z0-9_-]{10,40}", pid) or tipo not in ("video", "audio"):
        return "Link inválido.", 404
    pasta = os.path.join(GUARDA, pid)
    try:
        with open(os.path.join(pasta, "info.json"), encoding="utf-8") as f:
            info = json.load(f)
    except OSError:
        return "Esse arquivo já expirou (fica disponível por 30 minutos). Transcreva de novo.", 410
    entrada = os.path.join(pasta, info["entrada"])
    if tipo == "video":
        return send_file(entrada, as_attachment=True,
                         download_name=info["nome"] + os.path.splitext(entrada)[1])
    mp3 = os.path.join(pasta, "audio.mp3")
    if not os.path.exists(mp3):
        r = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", entrada,
                            "-vn", "-c:a", "libmp3lame", "-b:a", "192k", mp3 + ".tmp.mp3"],
                           capture_output=True, text=True, timeout=900)
        if r.returncode != 0:
            return "Não consegui gerar o áudio.", 500
        os.replace(mp3 + ".tmp.mp3", mp3)
    return send_file(mp3, as_attachment=True, download_name=info["nome"] + ".mp3")


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=7860)
