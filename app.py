# -*- coding: utf-8 -*-
"""
SISTEMA GOULARTH DE TORNEIOS — aplicação Flask
=================================================
"""

import os
import sys
import functools
import datetime
import threading
import time
import logging
import base64
import json
import re

# ================================================================
# BANCO DE DADOS
# A DATABASE_URL vem SEMPRE da variável de ambiente (configurada no
# painel do Render). Nunca deve ser escrita aqui no código-fonte —
# uma versão anterior deste arquivo tinha a senha do banco de
# produção em texto puro, o que é uma falha grave de segurança.
# ================================================================
if (os.environ.get("RENDER") or "onrender.com" in os.environ.get("RENDER_EXTERNAL_URL", "")) \
        and not os.environ.get("DATABASE_URL"):
    print("⚠️ ATENÇÃO: rodando no Render sem DATABASE_URL definida. "
          "Configure a variável de ambiente no painel do Render.")

from flask import (
    Flask, render_template, request, redirect, url_for, session, flash, jsonify, send_file, Response
)
import banco
import regras

from logging.handlers import RotatingFileHandler

_nivel_log = logging.DEBUG if os.environ.get("FLASK_DEBUG") else logging.INFO
logging.basicConfig(
    level=_nivel_log,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        # rotaciona em 5 MB, mantém 3 arquivos antigos - evita o log crescer sem limite
        RotatingFileHandler('app.log', encoding='utf-8', maxBytes=5 * 1024 * 1024, backupCount=3),
        logging.StreamHandler(sys.stdout)
    ]
)
logger = logging.getLogger(__name__)

app = Flask(__name__)
_secret_key = os.environ.get("SECRET_KEY")
if not _secret_key:
    logger.warning("SECRET_KEY não definida em variável de ambiente — usando valor de desenvolvimento. "
                    "Defina SECRET_KEY no ambiente antes de ir para produção.")
    _secret_key = "chave-desenvolvimento-trocar"
app.secret_key = _secret_key

db = banco.BancoClube()

NOMES_MODALIDADE = {"FIBRA": "Fibra", "CANTO_LIVRE": "Canto Livre"}
NOMES_CATEGORIA = {"FILHOTE": "Filhote", "ADULTO": "Adulto", "MISTO": "Misto"}


# ================================================================
# FUNÇÕES AUXILIARES PARA DATAS (CORRIGIDAS)
# ================================================================
def formatar_data_br(data):
    """Converte data ISO (YYYY-MM-DD ou YYYY-MM-DDTHH:MM:SS) para formato brasileiro (DD/MM/YYYY)"""
    if not data:
        return ""
    try:
        # Se for datetime object
        if isinstance(data, datetime.datetime) or isinstance(data, datetime.date):
            return data.strftime("%d/%m/%Y")
        
        # Se for string
        if isinstance(data, str):
            # Remove 'Z' do final
            data = data.replace('Z', '')
            
            # Se tiver 'T', pega só a parte da data
            if 'T' in data:
                data = data.split('T')[0]
            
            # Se tiver ponto (milissegundos), remove
            if '.' in data:
                data = data.split('.')[0]
            
            # Se tiver hífen, é ISO (YYYY-MM-DD)
            if '-' in data and len(data) >= 10:
                partes = data.split('-')
                if len(partes) >= 3:
                    ano = partes[0]
                    mes = partes[1]
                    dia = partes[2]
                    # Valida se são números
                    if ano.isdigit() and mes.isdigit() and dia.isdigit():
                        return f"{dia}/{mes}/{ano}"
            
            # Se já tiver barras, assume que já está formatado
            if '/' in data:
                partes = data.split('/')
                if len(partes) == 3:
                    # Verifica se já está no formato brasileiro (DD/MM/AAAA)
                    if len(partes[2]) == 4:
                        return data
                    # Se estiver no formato americano (MM/DD/AAAA), converte
                    if len(partes[0]) == 2 and len(partes[1]) == 2:
                        return f"{partes[1]}/{partes[0]}/{partes[2]}"
            
            return str(data)
    except Exception as e:
        print(f"Erro ao formatar data: {data} - {e}")
        return str(data)


def formatar_data_hora_br(data):
    """Converte data ISO (YYYY-MM-DDTHH:MM:SS) para formato brasileiro (DD/MM/YYYY HH:MM)"""
    if not data:
        return ""
    try:
        if isinstance(data, datetime.datetime):
            return data.strftime("%d/%m/%Y %H:%M")
        
        if isinstance(data, str):
            data = data.replace('Z', '')
            data_str = data
            hora_str = ""
            
            if 'T' in data:
                partes = data.split('T')
                data_str = partes[0]
                hora_str = partes[1][:5] if len(partes) > 1 else ""
            
            if '.' in data_str:
                data_str = data_str.split('.')[0]
            
            if '-' in data_str and len(data_str) >= 10:
                partes = data_str.split('-')
                if len(partes) >= 3:
                    ano = partes[0]
                    mes = partes[1]
                    dia = partes[2]
                    if ano.isdigit() and mes.isdigit() and dia.isdigit():
                        if hora_str:
                            return f"{dia}/{mes}/{ano} {hora_str}"
                        return f"{dia}/{mes}/{ano}"
            
            if '/' in data_str:
                return data_str
        
        return str(data)
    except Exception as e:
        print(f"Erro ao formatar data/hora: {data} - {e}")
        return str(data)


def converter_data_para_iso(data_str):
    """Converte DD/MM/YYYY para YYYY-MM-DD"""
    if not data_str:
        return ""
    if '/' in data_str:
        partes = data_str.split('/')
        if len(partes) == 3:
            return f"{partes[2]}-{partes[1]}-{partes[0]}"
    return data_str


# ================================================================
# CONTEXT PROCESSOR
# ================================================================
@app.context_processor
def injetar_globais():
    return {
        "nomes_modalidade": NOMES_MODALIDADE,
        "nomes_categoria": NOMES_CATEGORIA,
        "ano_atual": datetime.date.today().year,
        "nome_site": "BirdsArena",
        "subtitulo": "Onde os campeões se encontram",
        "db": db,
        "formatar_data_br": formatar_data_br,
        "formatar_data_hora_br": formatar_data_hora_br
    }


# ================================================================
# AUTENTICAÇÃO
# ================================================================
def login_obrigatorio(view):
    @functools.wraps(view)
    def wrapper(*args, **kwargs):
        if "socio_id" not in session:
            flash("Faça login para continuar.", "erro")
            return redirect(url_for("login"))
        return view(*args, **kwargs)
    return wrapper


def admin_obrigatorio(view):
    """Exige um admin de CLUBE logado (não serve para o admin geral, que tem painel próprio)."""
    @functools.wraps(view)
    def wrapper(*args, **kwargs):
        if "admin_id" not in session:
            flash("Acesso restrito à administração.", "erro")
            return redirect(url_for("admin_login"))
        if session.get("admin_nivel") == 0:
            flash("Esta área é do painel de cada clube. Use o painel do admin geral.", "erro")
            return redirect(url_for("admin_geral_dashboard"))
        return view(*args, **kwargs)
    return wrapper


def admin_geral_obrigatorio(view):
    """Exige o admin GERAL do sistema (nível 0, birdsarena2026@gmail.com)."""
    @functools.wraps(view)
    def wrapper(*args, **kwargs):
        if "admin_id" not in session or session.get("admin_nivel") != 0:
            flash("Acesso restrito ao admin geral do sistema.", "erro")
            return redirect(url_for("admin_login"))
        return view(*args, **kwargs)
    return wrapper


def admin_com_permissoes(permissoes_requeridas):
    def decorator(view):
        @functools.wraps(view)
        def wrapper(*args, **kwargs):
            if "admin_id" not in session:
                flash("Acesso restrito à administração.", "erro")
                return redirect(url_for("admin_login"))
            if session.get("admin_nivel") == 0:
                flash("Esta área é do painel de cada clube. Use o painel do admin geral.", "erro")
                return redirect(url_for("admin_geral_dashboard"))
            
            admin_id = session["admin_id"]
            admin = db.obter_admin(admin_id)
            if not admin:
                flash("Administrador não encontrado.", "erro")
                return redirect(url_for("admin_login"))
            
            nivel = admin["nivel"]
            
            if nivel == 1:
                return view(*args, **kwargs)
            
            for permissao in permissoes_requeridas:
                if permissao == "criar_admin" and nivel != 1:
                    flash("Apenas Super Administradores podem criar novos admins.", "erro")
                    return redirect(url_for("admin_dashboard"))
                if permissao == "gerenciar_admins" and nivel > 2:
                    flash("Você não tem permissão para gerenciar administradores.", "erro")
                    return redirect(url_for("admin_dashboard"))
                if permissao == "atualizar_sistema" and nivel != 1:
                    flash("Apenas Super Administradores podem atualizar o sistema.", "erro")
                    return redirect(url_for("admin_dashboard"))
            
            return view(*args, **kwargs)
        return wrapper
    return decorator


# ================================================================
# CONTEXTO DE CLUBE (multiclube)
# ================================================================
def clube_atual_id():
    """Clube em que o visitante está navegando: o do sócio logado (sempre) 
    ou o escolhido manualmente na tela de seleção de clube."""
    if "socio_id" in session and session.get("socio_clube_id"):
        return session["socio_clube_id"]
    return session.get("clube_publico_id")


# ================================================================
# HEALTH CHECK
# ================================================================
@app.route("/health")
def health_check():
    try:
        total_resultados = db.contar_resultados_importados()
        return jsonify({
            "status": "ok",
            "resultados_importados": total_resultados,
            "timestamp": datetime.datetime.now().isoformat()
        })
    except Exception as e:
        return jsonify({"status": "erro", "erro": str(e)}), 500


# ================================================================
# PÁGINAS PÚBLICAS
# ================================================================
@app.route("/selecionar-clube")
def selecionar_clube():
    clubes = db.listar_clubes(apenas_disponiveis=True)
    return render_template("selecionar_clube.html", clubes=clubes)


@app.route("/clube/<sigla>/entrar")
def entrar_no_clube(sigla):
    clube = db.obter_clube_por_sigla(sigla)
    if not clube or clube["status"] == "bloqueado":
        flash("Clube não encontrado ou indisponível.", "erro")
        return redirect(url_for("selecionar_clube"))
    session["clube_publico_id"] = clube["id"]
    return redirect(url_for("home"))


@app.route("/")
def home():
    clube_id = clube_atual_id()
    if not clube_id:
        return redirect(url_for("selecionar_clube"))
    clube = db.obter_clube(clube_id)
    torneios_ativos = db.listar_torneios_ativos(clube_id)
    torneios_finalizados = db.listar_torneios_finalizados(clube_id)
    festivos = db.listar_festivos(clube_id)
    return render_template("home.html", 
                          clube=clube,
                          torneios_ativos=torneios_ativos,
                          torneios_finalizados=torneios_finalizados,
                          festivos=festivos)


@app.route("/torneio/<int:torneio_id>")
def ver_torneio(torneio_id):
    torneio = db.obter_torneio_com_etapas(torneio_id)
    if torneio is None:
        flash("Torneio não encontrado.", "erro")
        return redirect(url_for("home"))
    return render_template("torneio_publico.html", torneio=torneio)


@app.route("/etapa/<int:etapa_id>")
def ver_etapa_publica(etapa_id):
    etapa = db.obter_etapa(etapa_id)
    if etapa is None:
        flash("Etapa não encontrada.", "erro")
        return redirect(url_for("home"))
    inscritos = db.listar_inscritos_na_etapa(etapa_id)
    return render_template("etapa_publica.html", etapa=etapa, inscritos=inscritos)


@app.route("/admin-geral/patrocinadores", methods=["GET", "POST"])
@admin_geral_obrigatorio
def admin_geral_patrocinadores():
    if request.method == "POST":
        nome = request.form.get("nome", "").strip()
        imagem_url = request.form.get("imagem_url", "").strip()
        link_url = request.form.get("link_url", "").strip()
        descricao = request.form.get("descricao", "").strip()
        ordem_raw = request.form.get("ordem", "0").strip()
        ordem = int(ordem_raw) if ordem_raw.isdigit() else 0
        try:
            db.criar_patrocinador(nome, imagem_url or None, link_url or None, descricao or None, ordem)
            flash(f"Patrocinador '{nome}' cadastrado!", "sucesso")
        except regras.ErroValidacao as e:
            flash(str(e), "erro")
        return redirect(url_for("admin_geral_patrocinadores"))
    patrocinadores = db.listar_patrocinadores()
    return render_template("admin_geral_patrocinadores.html", patrocinadores=patrocinadores)


@app.route("/admin-geral/patrocinadores/<int:patrocinador_id>/editar", methods=["GET", "POST"])
@admin_geral_obrigatorio
def admin_geral_editar_patrocinador(patrocinador_id):
    patrocinador = db.obter_patrocinador(patrocinador_id)
    if not patrocinador:
        flash("Patrocinador não encontrado.", "erro")
        return redirect(url_for("admin_geral_patrocinadores"))
    if request.method == "POST":
        nome = request.form.get("nome", "").strip()
        imagem_url = request.form.get("imagem_url", "").strip()
        link_url = request.form.get("link_url", "").strip()
        descricao = request.form.get("descricao", "").strip()
        ordem_raw = request.form.get("ordem", "0").strip()
        ordem = int(ordem_raw) if ordem_raw.isdigit() else 0
        try:
            db.atualizar_patrocinador(patrocinador_id, nome, imagem_url or None, link_url or None, descricao or None, ordem)
            flash("Patrocinador atualizado!", "sucesso")
            return redirect(url_for("admin_geral_patrocinadores"))
        except regras.ErroValidacao as e:
            flash(str(e), "erro")
    return render_template("admin_geral_editar_patrocinador.html", patrocinador=patrocinador)


@app.route("/admin-geral/patrocinadores/<int:patrocinador_id>/alternar", methods=["POST"])
@admin_geral_obrigatorio
def admin_geral_alternar_patrocinador(patrocinador_id):
    db.alternar_patrocinador(patrocinador_id)
    flash("Status do patrocinador alterado!", "sucesso")
    return redirect(url_for("admin_geral_patrocinadores"))


@app.route("/admin-geral/patrocinadores/<int:patrocinador_id>/excluir", methods=["POST"])
@admin_geral_obrigatorio
def admin_geral_excluir_patrocinador(patrocinador_id):
    db.excluir_patrocinador(patrocinador_id)
    flash("Patrocinador excluído!", "sucesso")
    return redirect(url_for("admin_geral_patrocinadores"))


@app.route("/patrocinadores")
def patrocinadores():
    lista = db.listar_patrocinadores(apenas_ativos=True)
    return render_template("patrocinadores.html", patrocinadores=lista)


@app.route("/resultados-gerais")
def resultados_gerais():
    """Resultados de TODOS os clubes do sistema, com filtros — a única visão que cruza clubes."""
    clube_sigla = request.args.get("clube", "").strip()
    etapa_nome = request.args.get("etapa", "").strip()
    data_etapa = request.args.get("data", "").strip()
    resultados = db.listar_resultados_sistema(
        clube_sigla=clube_sigla or None,
        etapa_nome=etapa_nome or None,
        data_etapa=data_etapa or None
    )
    clubes = db.listar_clubes()
    return render_template("resultados_gerais.html", 
                          resultados=resultados, clubes=clubes,
                          filtro_clube=clube_sigla, filtro_etapa=etapa_nome, filtro_data=data_etapa)


@app.route("/resultados")
def listar_resultados():
    clube_id = clube_atual_id()
    if not clube_id:
        return redirect(url_for("selecionar_clube"))
    categorias = db.obter_categorias_disponiveis(clube_id)
    etapas = db.listar_etapas_importadas(clube_id)
    return render_template("resultados.html", etapas=etapas, categorias=categorias)


@app.route("/resultados/<categoria>")
def listar_resultados_categoria(categoria):
    clube_id = clube_atual_id()
    if not clube_id:
        return redirect(url_for("selecionar_clube"))
    etapas = db.listar_etapas_importadas(clube_id, categoria)
    return render_template("resultados_categoria.html", etapas=etapas, categoria=categoria)


@app.route("/resultados/etapa/<torneio_nome>/<data_etapa>/<categoria>")
def ver_resultado_etapa(torneio_nome, data_etapa, categoria):
    resultados = db.obter_resultado_etapa_importado(torneio_nome, data_etapa, categoria)
    
    # Tenta buscar a etapa por nome, data e categoria
    etapa = db.obter_etapa_por_dados(torneio_nome, data_etapa, categoria)
    
    # Se não encontrou, tenta buscar por nome exato (fallback)
    if etapa is None:
        with db._conexao() as conn:
            if db.usar_postgres:
                import psycopg2.extras
                cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
                cur.execute("SELECT * FROM etapas WHERE nome = %s", (torneio_nome,))
                etapa = cur.fetchone()
            else:
                row = conn.execute("SELECT * FROM etapas WHERE nome = ?", (torneio_nome,)).fetchone()
                etapa = dict(row) if row else None
    
    etapa_finalizada = etapa.get("finalizada", 0) if etapa else 0
    etapa_id = etapa["id"] if etapa else None
    
    return render_template("resultado_etapa.html", 
                          resultados=resultados, 
                          torneio_nome=torneio_nome,
                          data_etapa=data_etapa,
                          categoria=categoria,
                          etapa_finalizada=etapa_finalizada,
                          etapa_id=etapa_id)


@app.route("/ranking")
def ranking_geral():
    """Lista todos os campeonatos do clube atual para escolher o ranking."""
    clube_id = clube_atual_id()
    if not clube_id:
        return redirect(url_for("selecionar_clube"))
    torneios = db.listar_torneios_ativos(clube_id)
    torneios_finalizados = db.listar_torneios_finalizados(clube_id)
    return render_template("ranking_geral.html", 
                          torneios=torneios,
                          torneios_finalizados=torneios_finalizados)


@app.route("/ranking/campeonato/<int:torneio_id>")
def ranking_por_torneio(torneio_id):
    """Ranking de um campeonato específico."""
    torneio = db.obter_torneio(torneio_id)
    if torneio is None:
        flash("Campeonato não encontrado.", "erro")
        return redirect(url_for("ranking_geral"))
    
    try:
        ranking = db.obter_ranking_por_torneio(torneio_id)
        return render_template("ranking_torneio.html", 
                              ranking=ranking, 
                              torneio=torneio)
    except Exception as e:
        logger.error(f"Erro no ranking: {e}")
        return render_template("ranking_torneio.html", 
                              ranking=[], 
                              torneio=torneio)


@app.route("/criadores")
def listar_criadores():
    clube_id = clube_atual_id()
    if not clube_id:
        return redirect(url_for("selecionar_clube"))
    busca = request.args.get("busca", "").strip()
    criadores = db.listar_criadores(clube_id, busca if busca else None)
    return render_template("criadores.html", criadores=criadores, busca=busca)


@app.route("/criador/<int:socio_id>")
def ver_criador(socio_id):
    criador = db.obter_criador(socio_id, clube_atual_id())
    if criador is None:
        flash("Criador não encontrado.", "erro")
        return redirect(url_for("listar_criadores"))
    return render_template("criador_detalhe.html", criador=criador)


# ================================================================
# CADASTRO E LOGIN
# ================================================================
@app.route("/cadastro", methods=["GET", "POST"])
def cadastro():
    if request.method == "POST":
        nome = request.form.get("nome", "").strip()
        cpf = request.form.get("cpf", "").strip()
        nascimento = request.form.get("nascimento", "")
        sexo = request.form.get("sexo", "")
        criatorio = request.form.get("criatorio", "").strip()
        clube_id = request.form.get("clube_id", "").strip()
        numero_socio = request.form.get("numero_socio", "").strip()
        cep = request.form.get("cep", "").strip()
        endereco = request.form.get("endereco", "").strip()
        numero = request.form.get("numero", "").strip()
        complemento = request.form.get("complemento", "").strip()
        bairro = request.form.get("bairro", "").strip()
        cidade = request.form.get("cidade", "").strip()
        uf = request.form.get("uf", "").strip().upper()
        pais = request.form.get("pais", "").strip()
        ddi = request.form.get("ddi", "").strip()
        ddd = request.form.get("ddd", "").strip()
        celular = request.form.get("celular", "").strip()
        whatsapp = request.form.get("whatsapp", "").strip()
        email = request.form.get("email", "").strip()
        facebook = request.form.get("facebook", "").strip()
        instagram = request.form.get("instagram", "").strip()
        youtube = request.form.get("youtube", "").strip()
        exibir_dados = request.form.get("exibir_dados", "0") == "1"
        senha = request.form.get("senha", "")
        confirmar = request.form.get("confirmar_senha", "")
        clubes = db.listar_clubes(apenas_disponiveis=True)

        if senha != confirmar:
            flash("As senhas não coincidem.", "erro")
            return render_template("cadastro.html", clubes=clubes, **request.form)

        try:
            socio_id = db.criar_socio(
                nome=nome, cpf=cpf, nascimento=nascimento, sexo=sexo,
                criatorio=criatorio,
                clube_id=int(clube_id) if clube_id else None, numero_socio=numero_socio,
                cep=cep, endereco=endereco, numero=numero, complemento=complemento,
                bairro=bairro, cidade=cidade, uf=uf, pais=pais,
                ddi=ddi, ddd=ddd, celular=celular, whatsapp=whatsapp,
                email=email, facebook=facebook, instagram=instagram,
                youtube=youtube, exibir_dados=exibir_dados, senha=senha
            )
            session["socio_id"] = socio_id
            session["socio_nome"] = nome
            session["socio_clube_id"] = int(clube_id)
            flash("Cadastro realizado com sucesso! Aguarde a aprovação do administrador.", "sucesso")
            return redirect(url_for("login"))
        except (regras.ErroValidacao, ValueError) as e:
            flash(str(e), "erro")
            return render_template("cadastro.html", clubes=clubes, **request.form)

    clubes = db.listar_clubes(apenas_disponiveis=True)
    return render_template("cadastro.html", clubes=clubes)


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        cpf = request.form.get("cpf", "").strip()
        senha = request.form.get("senha", "")
        
        if not cpf:
            flash("Digite seu CPF.", "erro")
            return render_template("login.html", cpf=cpf)
        
        try:
            socio = db.autenticar_socio(cpf, senha)
            if socio is None:
                flash("CPF ou senha incorretos.", "erro")
                return render_template("login.html", cpf=cpf)
            
            session["socio_id"] = socio["id"]
            session["socio_nome"] = socio["nome"]
            session["socio_clube_id"] = socio["clube_id"]
            return redirect(url_for("area_socio"))
        except regras.ErroValidacao as e:
            flash(str(e), "aviso")
            return render_template("login.html", cpf=cpf)
        except Exception as e:
            flash("Erro ao fazer login.", "erro")
            return render_template("login.html", cpf=cpf)
    
    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("home"))


# ================================================================
# ADMIN
# ================================================================
@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    if request.method == "POST":
        email = request.form.get("email", "").strip()
        senha = request.form.get("senha", "")
        admin = db.autenticar_admin(email, senha)
        if admin is None:
            flash("Email ou senha incorretos.", "erro")
            return render_template("admin_login.html", email=email)
        session["admin_id"] = admin["id"]
        session["admin_nome"] = admin["nome"]
        session["admin_nivel"] = admin["nivel"]
        session["admin_clube_id"] = admin["clube_id"]
        if admin["nivel"] == 0:
            return redirect(url_for("admin_geral_dashboard"))
        return redirect(url_for("admin_dashboard"))
    return render_template("admin_login.html")


@app.route("/admin/logout")
def admin_logout():
    session.pop("admin_id", None)
    session.pop("admin_nome", None)
    session.pop("admin_nivel", None)
    session.pop("admin_clube_id", None)
    return redirect(url_for("home"))


@app.route("/admin/trocar-senha", methods=["GET", "POST"])
def admin_trocar_senha():
    if "admin_id" not in session:
        flash("Acesso restrito à administração.", "erro")
        return redirect(url_for("admin_login"))
    destino = "admin_geral_dashboard" if session.get("admin_nivel") == 0 else "admin_dashboard"
    if request.method == "POST":
        senha_atual = request.form.get("senha_atual", "")
        nova_senha = request.form.get("nova_senha", "")
        confirmar = request.form.get("confirmar_senha", "")
        
        if nova_senha != confirmar:
            flash("As senhas não coincidem.", "erro")
            return render_template("admin_trocar_senha.html")
        
        try:
            db.trocar_senha_admin(session["admin_id"], nova_senha)
            flash("Senha alterada com sucesso!", "sucesso")
            return redirect(url_for(destino))
        except regras.ErroValidacao as e:
            flash(str(e), "erro")
            return render_template("admin_trocar_senha.html")
    
    return render_template("admin_trocar_senha.html")


# ================================================================
# ADMIN GERAL (BirdsArena — gerencia todos os clubes)
# ================================================================
@app.route("/admin-geral")
@admin_geral_obrigatorio
def admin_geral_dashboard():
    clubes = db.listar_clubes()
    return render_template("admin_geral_dashboard.html", clubes=clubes)


@app.route("/admin-geral/clube/novo", methods=["GET", "POST"])
@admin_geral_obrigatorio
def admin_geral_novo_clube():
    if request.method == "POST":
        nome = request.form.get("nome", "").strip()
        sigla = request.form.get("sigla", "").strip()
        status = request.form.get("status", "teste")
        valor_raw = request.form.get("valor_mensal", "").strip()
        valor_mensal = float(valor_raw.replace(",", ".")) if valor_raw else None
        observacoes = request.form.get("observacoes", "").strip()
        try:
            db.criar_clube(nome, sigla, status, valor_mensal, observacoes)
            flash(f"Clube '{nome}' criado!", "sucesso")
            return redirect(url_for("admin_geral_dashboard"))
        except (regras.ErroValidacao, ValueError) as e:
            flash(str(e), "erro")
    return render_template("admin_geral_novo_clube.html")


@app.route("/admin-geral/clube/<int:clube_id>/editar", methods=["GET", "POST"])
@admin_geral_obrigatorio
def admin_geral_editar_clube(clube_id):
    clube = db.obter_clube(clube_id)
    if not clube:
        flash("Clube não encontrado.", "erro")
        return redirect(url_for("admin_geral_dashboard"))
    if request.method == "POST":
        nome = request.form.get("nome", "").strip()
        sigla = request.form.get("sigla", "").strip()
        valor_raw = request.form.get("valor_mensal", "").strip()
        valor_mensal = float(valor_raw.replace(",", ".")) if valor_raw else None
        observacoes = request.form.get("observacoes", "").strip()
        try:
            db.atualizar_clube(clube_id, nome, sigla, valor_mensal, observacoes)
            flash("Clube atualizado!", "sucesso")
            return redirect(url_for("admin_geral_dashboard"))
        except (regras.ErroValidacao, ValueError) as e:
            flash(str(e), "erro")
    return render_template("admin_geral_editar_clube.html", clube=clube)


@app.route("/admin-geral/clube/<int:clube_id>/status", methods=["POST"])
@admin_geral_obrigatorio
def admin_geral_status_clube(clube_id):
    novo_status = request.form.get("status", "")
    try:
        db.atualizar_status_clube(clube_id, novo_status)
        flash("Status do clube atualizado!", "sucesso")
    except regras.ErroValidacao as e:
        flash(str(e), "erro")
    return redirect(url_for("admin_geral_dashboard"))


@app.route("/admin-geral/clube/<int:clube_id>/criar-admin", methods=["GET", "POST"])
@admin_geral_obrigatorio
def admin_geral_criar_admin_clube(clube_id):
    clube = db.obter_clube(clube_id)
    if not clube:
        flash("Clube não encontrado.", "erro")
        return redirect(url_for("admin_geral_dashboard"))
    if request.method == "POST":
        nome = request.form.get("nome", "").strip()
        email = request.form.get("email", "").strip()
        senha = request.form.get("senha", "")
        confirmar = request.form.get("confirmar_senha", "")
        if senha != confirmar:
            flash("As senhas não coincidem.", "erro")
            return render_template("admin_geral_criar_admin_clube.html", clube=clube)
        try:
            db.criar_admin(nome, email, senha, nivel=1, clube_id=clube_id)
            flash(f"Administrador '{nome}' criado para o clube {clube['nome']}!", "sucesso")
            return redirect(url_for("admin_geral_dashboard"))
        except (regras.ErroValidacao, ValueError) as e:
            flash(str(e), "erro")
    return render_template("admin_geral_criar_admin_clube.html", clube=clube)


@app.route("/admin-geral/clube/<int:clube_id>/admins")
@admin_geral_obrigatorio
def admin_geral_ver_admins_clube(clube_id):
    clube = db.obter_clube(clube_id)
    if not clube:
        flash("Clube não encontrado.", "erro")
        return redirect(url_for("admin_geral_dashboard"))
    admins = db.listar_admins(clube_id)
    return render_template("admin_geral_admins_clube.html", clube=clube, admins=admins)


@app.route("/admin-geral/avisos", methods=["GET", "POST"])
@admin_geral_obrigatorio
def admin_geral_avisos():
    """Avisos globais do admin geral, visíveis para sócios de TODOS os clubes."""
    if request.method == "POST":
        titulo = request.form.get("titulo", "").strip()
        mensagem = request.form.get("mensagem", "").strip()
        imagem_url = request.form.get("imagem_url", "").strip()
        if not titulo or not mensagem:
            flash("Título e mensagem são obrigatórios.", "erro")
        else:
            try:
                db.criar_aviso(titulo, mensagem, session["admin_id"], imagem_url if imagem_url else None, clube_id=None)
                flash("Aviso global publicado!", "sucesso")
            except Exception as e:
                flash(f"Erro ao publicar: {str(e)}", "erro")
    avisos = db.listar_avisos_nao_lidos(admin_geral=True)
    return render_template("admin_avisos.html", avisos=avisos)


@app.route("/admin")
@admin_obrigatorio
def admin_dashboard():
    admin_id = session["admin_id"]
    admin = db.obter_admin(admin_id)
    clube_id = session["admin_clube_id"]
    
    torneios_ativos = db.listar_torneios_ativos(clube_id)
    torneios_finalizados = db.listar_torneios_finalizados(clube_id)
    festivos = db.listar_festivos(clube_id)
    edicoes = db.listar_edicoes_pendentes(clube_id)
    admins = db.listar_admins(clube_id) if admin["nivel"] <= 2 else []
    
    return render_template("admin_dashboard.html", 
                          torneios_ativos=torneios_ativos,
                          torneios_finalizados=torneios_finalizados,
                          festivos=festivos, 
                          edicoes=edicoes,
                          admins=admins,
                          admin_nivel=admin["nivel"])


@app.route("/admin/criar", methods=["GET", "POST"])
@admin_com_permissoes(["criar_admin"])
def admin_criar():
    if request.method == "POST":
        nome = request.form.get("nome", "").strip()
        email = request.form.get("email", "").strip()
        senha = request.form.get("senha", "")
        confirmar = request.form.get("confirmar_senha", "")
        nivel = int(request.form.get("nivel", 2))
        
        if senha != confirmar:
            flash("As senhas não coincidem.", "erro")
            return render_template("admin_criar.html", nome=nome, email=email)
        
        try:
            db.criar_admin(nome, email, senha, nivel, clube_id=session["admin_clube_id"])
            flash(f"Administrador '{nome}' criado com sucesso!", "sucesso")
            return redirect(url_for("admin_dashboard"))
        except (regras.ErroValidacao, ValueError) as e:
            flash(str(e), "erro")
            return render_template("admin_criar.html", nome=nome, email=email)
    
    return render_template("admin_criar.html")


@app.route("/admin/gerenciar")
@admin_com_permissoes(["gerenciar_admins"])
def admin_gerenciar():
    admins = db.listar_admins(session["admin_clube_id"])
    return render_template("admin_gerenciar.html", admins=admins)


@app.route("/admin/excluir/<int:admin_id>", methods=["POST"])
@admin_com_permissoes(["criar_admin"])
def admin_excluir(admin_id):
    alvo = db.obter_admin(admin_id)
    if not alvo or alvo["clube_id"] != session["admin_clube_id"]:
        flash("Administrador não encontrado neste clube.", "erro")
        return redirect(url_for("admin_gerenciar"))
    try:
        db.excluir_admin(admin_id)
        flash("Administrador excluído com sucesso.", "sucesso")
    except ValueError as e:
        flash(str(e), "erro")
    return redirect(url_for("admin_gerenciar"))


@app.route("/admin/alterar-nivel/<int:admin_id>", methods=["POST"])
@admin_com_permissoes(["criar_admin"])
def admin_alterar_nivel(admin_id):
    alvo = db.obter_admin(admin_id)
    if not alvo or alvo["clube_id"] != session["admin_clube_id"]:
        flash("Administrador não encontrado neste clube.", "erro")
        return redirect(url_for("admin_gerenciar"))
    try:
        novo_nivel = int(request.form.get("nivel", 2))
        db.alterar_nivel_admin(admin_id, novo_nivel, session["admin_id"])
        flash(f"Nível alterado para {novo_nivel}.", "sucesso")
    except ValueError as e:
        flash(str(e), "erro")
    return redirect(url_for("admin_gerenciar"))


@app.route("/admin/atualizar-sistema")
@admin_com_permissoes(["atualizar_sistema"])
def admin_atualizar_sistema():
    flash("Sistema atualizado com sucesso!", "sucesso")
    return redirect(url_for("admin_dashboard"))


# ================================================================
# ADMIN - APROVAÇÃO DE SÓCIOS
# ================================================================
@app.route("/admin/aprovar-socios")
@admin_obrigatorio
def admin_aprovar_socios():
    socios_pendentes = db.listar_socios_pendentes(session["admin_clube_id"])
    return render_template("admin_aprovar_socios.html", socios_pendentes=socios_pendentes)


@app.route("/admin/aprovar-socio/<int:socio_id>", methods=["POST"])
@admin_obrigatorio
def admin_aprovar_socio(socio_id):
    alvo = db.obter_socio(socio_id)
    if not alvo or alvo["clube_id"] != session["admin_clube_id"]:
        flash("Sócio não encontrado neste clube.", "erro")
        return redirect(url_for("admin_aprovar_socios"))
    try:
        db.aprovar_socio(socio_id)
        flash("Sócio aprovado com sucesso!", "sucesso")
    except Exception as e:
        flash(f"Erro ao aprovar: {str(e)}", "erro")
    return redirect(url_for("admin_aprovar_socios"))


@app.route("/admin/rejeitar-socio/<int:socio_id>", methods=["POST"])
@admin_obrigatorio
def admin_rejeitar_socio(socio_id):
    alvo = db.obter_socio(socio_id)
    if not alvo or alvo["clube_id"] != session["admin_clube_id"]:
        flash("Sócio não encontrado neste clube.", "erro")
        return redirect(url_for("admin_aprovar_socios"))
    try:
        db.rejeitar_socio(socio_id)
        flash("Sócio rejeitado.", "aviso")
    except Exception as e:
        flash(f"Erro ao rejeitar: {str(e)}", "erro")
    return redirect(url_for("admin_aprovar_socios"))


# ================================================================
# ADMIN - AVISOS
# ================================================================
@app.route("/admin/avisos", methods=["GET", "POST"])
@admin_obrigatorio
def admin_avisos():
    clube_id = session["admin_clube_id"]
    if request.method == "POST":
        titulo = request.form.get("titulo", "").strip()
        mensagem = request.form.get("mensagem", "").strip()
        imagem_url = request.form.get("imagem_url", "").strip()
        
        if not titulo or not mensagem:
            flash("Título e mensagem são obrigatórios.", "erro")
            avisos = db.listar_avisos_nao_lidos(clube_id=clube_id)
            return render_template("admin_avisos.html", avisos=avisos)
        
        try:
            db.criar_aviso(titulo, mensagem, session["admin_id"], imagem_url if imagem_url else None, clube_id=clube_id)
            flash("Aviso publicado com sucesso!", "sucesso")
        except Exception as e:
            flash(f"Erro ao publicar: {str(e)}", "erro")
    
    avisos = db.listar_avisos_nao_lidos(clube_id=clube_id)
    return render_template("admin_avisos.html", avisos=avisos)


@app.route("/admin/alternar-aviso/<int:aviso_id>", methods=["POST"])
@admin_obrigatorio
def admin_alternar_aviso(aviso_id):
    aviso = db.obter_aviso(aviso_id)
    if not aviso or aviso["clube_id"] != session["admin_clube_id"]:
        flash("Aviso não encontrado neste clube.", "erro")
        return redirect(url_for("admin_avisos"))
    try:
        with db._conexao() as conn:
            if db.usar_postgres:
                cur = conn.cursor()
                cur.execute("UPDATE avisos SET ativo = 1 - ativo WHERE id = %s", (aviso_id,))
            else:
                conn.execute("UPDATE avisos SET ativo = 1 - ativo WHERE id = ?", (aviso_id,))
        flash("Status do aviso alterado!", "sucesso")
    except Exception as e:
        flash(f"Erro: {str(e)}", "erro")
    return redirect(url_for("admin_avisos"))


@app.route("/admin/excluir-aviso/<int:aviso_id>", methods=["POST"])
@admin_obrigatorio
def admin_excluir_aviso(aviso_id):
    aviso = db.obter_aviso(aviso_id)
    if not aviso or aviso["clube_id"] != session["admin_clube_id"]:
        flash("Aviso não encontrado neste clube.", "erro")
        return redirect(url_for("admin_avisos"))
    try:
        with db._conexao() as conn:
            if db.usar_postgres:
                cur = conn.cursor()
                cur.execute("DELETE FROM avisos WHERE id = %s", (aviso_id,))
            else:
                conn.execute("DELETE FROM avisos WHERE id = ?", (aviso_id,))
        flash("Aviso excluído!", "sucesso")
    except Exception as e:
        flash(f"Erro: {str(e)}", "erro")
    return redirect(url_for("admin_avisos"))


# ================================================================
# ADMIN - TORNEIOS
# ================================================================
@app.route("/admin/torneios/novo", methods=["GET", "POST"])
@admin_obrigatorio
def admin_novo_torneio():
    if request.method == "POST":
        nome = request.form.get("nome", "").strip()
        endereco = request.form.get("endereco", "").strip()
        mapa_url = request.form.get("mapa_url", "").strip()
        try:
            torneio_id = db.criar_torneio(session["admin_clube_id"], nome, endereco, mapa_url)
            flash(f"Campeonato '{nome}' criado!", "sucesso")
            return redirect(url_for("admin_ver_torneio", torneio_id=torneio_id))
        except regras.ErroValidacao as e:
            flash(str(e), "erro")
    return render_template("admin_novo_torneio.html")


@app.route("/admin/torneios/<int:torneio_id>/editar", methods=["GET", "POST"])
@admin_obrigatorio
def admin_editar_torneio(torneio_id):
    torneio = db.obter_torneio(torneio_id)
    if torneio is None or torneio["clube_id"] != session["admin_clube_id"]:
        flash("Campeonato não encontrado.", "erro")
        return redirect(url_for("admin_dashboard"))
    
    if request.method == "POST":
        nome = request.form.get("nome", "").strip()
        endereco = request.form.get("endereco", "").strip()
        mapa_url = request.form.get("mapa_url", "").strip()
        try:
            db.editar_torneio(torneio_id, nome, endereco, mapa_url)
            flash("Campeonato atualizado!", "sucesso")
            return redirect(url_for("admin_ver_torneio", torneio_id=torneio_id))
        except regras.ErroValidacao as e:
            flash(str(e), "erro")
    
    return render_template("admin_editar_torneio.html", torneio=torneio)


@app.route("/admin/torneios/<int:torneio_id>")
@admin_obrigatorio
def admin_ver_torneio(torneio_id):
    torneio = db.obter_torneio(torneio_id)
    if torneio is None or torneio["clube_id"] != session["admin_clube_id"]:
        flash("Campeonato não encontrado.", "erro")
        return redirect(url_for("admin_dashboard"))
    etapas = db.listar_etapas_do_torneio(torneio_id, apenas_ativas=False)
    return render_template("admin_ver_torneio.html", torneio=torneio, etapas=etapas)


@app.route("/admin/torneios/<int:torneio_id>/etapa/nova", methods=["GET", "POST"])
@admin_obrigatorio
def admin_nova_etapa(torneio_id):
    torneio = db.obter_torneio(torneio_id)
    if torneio is None or torneio["clube_id"] != session["admin_clube_id"]:
        flash("Campeonato não encontrado.", "erro")
        return redirect(url_for("admin_dashboard"))

    if request.method == "POST":
        nome = request.form.get("nome", "").strip()
        modalidade = request.form.get("modalidade", "").strip().upper()
        categoria = request.form.get("categoria", "").strip().upper()
        data_etapa = request.form.get("data_etapa", "")
        prazo_inscricao = request.form.get("prazo_inscricao", "")
        limite_raw = request.form.get("limite_por_cpf", "").strip()
        limite_por_cpf = int(limite_raw) if limite_raw else None
        limite_inscricoes_raw = request.form.get("limite_inscricoes", "").strip()
        limite_inscricoes = int(limite_inscricoes_raw) if limite_inscricoes_raw else None
        info_pagamento = request.form.get("info_pagamento", "").strip()
        prazo_pagamento = request.form.get("prazo_pagamento", "")

        try:
            db.criar_etapa(
                torneio_id=torneio_id,
                nome=nome,
                modalidade=modalidade,
                categoria=categoria,
                data_etapa=data_etapa,
                prazo_inscricao=prazo_inscricao,
                limite_por_cpf=limite_por_cpf,
                limite_inscricoes=limite_inscricoes,
                info_pagamento=info_pagamento,
                prazo_pagamento=prazo_pagamento
            )
            flash(f"Etapa '{nome}' criada!", "sucesso")
            return redirect(url_for("admin_ver_torneio", torneio_id=torneio_id))
        except regras.ErroValidacao as e:
            flash(str(e), "erro")

    return render_template("admin_nova_etapa.html", torneio=torneio)


@app.route("/admin/etapa/<int:etapa_id>/editar", methods=["GET", "POST"])
@admin_obrigatorio
def admin_editar_etapa(etapa_id):
    etapa = db.obter_etapa(etapa_id)
    if etapa is None or etapa["clube_id"] != session["admin_clube_id"]:
        flash("Etapa não encontrada.", "erro")
        return redirect(url_for("admin_dashboard"))
    
    if request.method == "POST":
        nome = request.form.get("nome", "").strip()
        modalidade = request.form.get("modalidade", "").strip().upper()
        categoria = request.form.get("categoria", "").strip().upper()
        data_etapa = request.form.get("data_etapa", "")
        prazo_inscricao = request.form.get("prazo_inscricao", "")
        limite_raw = request.form.get("limite_por_cpf", "").strip()
        limite_por_cpf = int(limite_raw) if limite_raw else None
        limite_inscricoes_raw = request.form.get("limite_inscricoes", "").strip()
        limite_inscricoes = int(limite_inscricoes_raw) if limite_inscricoes_raw else None
        info_pagamento = request.form.get("info_pagamento", "").strip()
        prazo_pagamento = request.form.get("prazo_pagamento", "")
        
        try:
            db.editar_etapa(etapa_id, nome, modalidade, categoria, data_etapa, 
                           prazo_inscricao, limite_por_cpf, limite_inscricoes,
                           info_pagamento, prazo_pagamento)
            flash("Etapa atualizada!", "sucesso")
            return redirect(url_for("admin_ver_etapa", etapa_id=etapa_id))
        except regras.ErroValidacao as e:
            flash(str(e), "erro")
    
    return render_template("admin_editar_etapa.html", etapa=etapa)


@app.route("/admin/festivo/novo", methods=["GET", "POST"])
@admin_obrigatorio
def admin_novo_festivo():
    if request.method == "POST":
        nome = request.form.get("nome", "").strip()
        modalidade = request.form.get("modalidade", "").strip().upper()
        categoria = request.form.get("categoria", "").strip().upper()
        data_etapa = request.form.get("data_etapa", "")
        prazo_inscricao = request.form.get("prazo_inscricao", "")
        limite_raw = request.form.get("limite_por_cpf", "").strip()
        limite_por_cpf = int(limite_raw) if limite_raw else None
        limite_inscricoes_raw = request.form.get("limite_inscricoes", "").strip()
        limite_inscricoes = int(limite_inscricoes_raw) if limite_inscricoes_raw else None
        info_pagamento = request.form.get("info_pagamento", "").strip()
        prazo_pagamento = request.form.get("prazo_pagamento", "")

        try:
            db.criar_festivo(
                clube_id=session["admin_clube_id"],
                nome=nome,
                modalidade=modalidade,
                categoria=categoria,
                data_etapa=data_etapa,
                prazo_inscricao=prazo_inscricao,
                limite_por_cpf=limite_por_cpf,
                limite_inscricoes=limite_inscricoes,
                info_pagamento=info_pagamento,
                prazo_pagamento=prazo_pagamento
            )
            flash(f"Torneio Avulso '{nome}' criado!", "sucesso")
            return redirect(url_for("admin_dashboard"))
        except regras.ErroValidacao as e:
            flash(str(e), "erro")

    return render_template("admin_novo_festivo.html")


@app.route("/admin/etapa/<int:etapa_id>")
@admin_obrigatorio
def admin_ver_etapa(etapa_id):
    etapa = db.obter_etapa(etapa_id)
    if etapa is None or etapa["clube_id"] != session["admin_clube_id"]:
        flash("Etapa não encontrada.", "erro")
        return redirect(url_for("admin_dashboard"))
    
    inscritos = db.listar_inscritos_na_etapa(etapa_id)
    total_inscritos = db.contar_inscricoes_na_etapa(etapa_id)
    return render_template("admin_ver_etapa.html", etapa=etapa, inscritos=inscritos, total_inscritos=total_inscritos)


@app.route("/admin/etapa/<int:etapa_id>/limite", methods=["POST"])
@admin_obrigatorio
def admin_atualizar_limite(etapa_id):
    etapa = db.obter_etapa(etapa_id)
    if etapa is None or etapa["clube_id"] != session["admin_clube_id"]:
        flash("Etapa não encontrada.", "erro")
        return redirect(url_for("admin_dashboard"))
    
    try:
        novo_limite = request.form.get("limite_inscricoes", "").strip()
        if novo_limite == "":
            novo_limite = None
        else:
            novo_limite = int(novo_limite)
            if novo_limite < 0:
                raise ValueError("O limite deve ser maior ou igual a 0.")
        
        db.atualizar_limite_inscricoes_etapa(etapa_id, novo_limite)
        if novo_limite is None:
            flash("Limite removido (ilimitado).", "sucesso")
        else:
            flash(f"Limite atualizado para {novo_limite}.", "sucesso")
    except ValueError as e:
        flash(str(e), "erro")
    
    return redirect(url_for("admin_ver_etapa", etapa_id=etapa_id))


@app.route("/admin/etapa/<int:etapa_id>/toggle_inscricoes", methods=["POST"])
@admin_obrigatorio
def admin_toggle_inscricoes(etapa_id):
    etapa = db.obter_etapa(etapa_id)
    if etapa is None or etapa["clube_id"] != session["admin_clube_id"]:
        flash("Etapa não encontrada.", "erro")
        return redirect(url_for("admin_dashboard"))
    
    nova_abertura = not etapa["inscricoes_abertas"]
    db.atualizar_abertura_inscricoes(etapa_id, nova_abertura)
    status = "abertas" if nova_abertura else "fechadas"
    flash(f"Inscrições {status}.", "sucesso")
    return redirect(url_for("admin_ver_etapa", etapa_id=etapa_id))


# ================================================================
# ADMIN - DELETAR ETAPA
# ================================================================
@app.route("/admin/etapa/<int:etapa_id>/deletar", methods=["POST"])
@admin_obrigatorio
def admin_deletar_etapa(etapa_id):
    try:
        with db._conexao() as conn:
            if db.usar_postgres:
                cur = conn.cursor()
                cur.execute("DELETE FROM etapas WHERE id = %s", (etapa_id,))
            else:
                conn.execute("DELETE FROM etapas WHERE id = ?", (etapa_id,))
        flash("✅ Etapa deletada com sucesso!", "sucesso")
    except Exception as e:
        flash(f"❌ Erro ao deletar: {str(e)}", "erro")
    return redirect(url_for("admin_dashboard"))


# ================================================================
# ADMIN - FINALIZAR ETAPA (ATUALIZA RANKING AUTOMATICAMENTE)
# ================================================================
@app.route("/admin/etapa/<int:etapa_id>/finalizar", methods=["POST"])
@admin_obrigatorio
def admin_finalizar_etapa(etapa_id):
    try:
        # Busca a etapa para saber o torneio_id
        etapa = db.obter_etapa(etapa_id)
        if etapa is None or etapa["clube_id"] != session["admin_clube_id"]:
            flash("Etapa não encontrada.", "erro")
            return redirect(url_for("admin_dashboard"))
        
        # Finaliza a etapa
        with db._conexao() as conn:
            if db.usar_postgres:
                cur = conn.cursor()
                cur.execute("UPDATE etapas SET finalizada = 1 WHERE id = %s", (etapa_id,))
            else:
                conn.execute("UPDATE etapas SET finalizada = 1 WHERE id = ?", (etapa_id,))
        
        # Se a etapa tem um torneio, atualiza o ranking
        if etapa.get("torneio_id"):
            try:
                count = db.atualizar_ranking_geral_por_torneio(etapa["torneio_id"])
                flash(f"✅ Etapa finalizada com sucesso! Ranking do campeonato atualizado ({count} registros).", "sucesso")
            except Exception as e:
                flash(f"✅ Etapa finalizada, mas erro ao atualizar ranking: {str(e)}", "aviso")
        else:
            flash("✅ Etapa finalizada com sucesso! (Etapa avulsa, sem ranking)", "sucesso")
        
    except Exception as e:
        flash(f"❌ Erro ao finalizar: {str(e)}", "erro")
    
    return redirect(url_for("admin_ver_etapa", etapa_id=etapa_id))


# ================================================================
# ADMIN - FINALIZAR / REATIVAR / EXCLUIR CAMPEONATO
# ================================================================
@app.route("/admin/torneio/<int:torneio_id>/finalizar", methods=["POST"])
@admin_obrigatorio
def admin_finalizar_torneio(torneio_id):
    try:
        with db._conexao() as conn:
            if db.usar_postgres:
                cur = conn.cursor()
                cur.execute("UPDATE torneios SET finalizado = 1 WHERE id = %s", (torneio_id,))
            else:
                conn.execute("UPDATE torneios SET finalizado = 1 WHERE id = ?", (torneio_id,))
        flash("✅ Campeonato finalizado com sucesso!", "sucesso")
    except Exception as e:
        flash(f"❌ Erro ao finalizar: {str(e)}", "erro")
    return redirect(url_for("admin_ver_torneio", torneio_id=torneio_id))


@app.route("/admin/torneio/<int:torneio_id>/reativar", methods=["POST"])
@admin_obrigatorio
def admin_reativar_torneio(torneio_id):
    try:
        with db._conexao() as conn:
            if db.usar_postgres:
                cur = conn.cursor()
                cur.execute("UPDATE torneios SET finalizado = 0 WHERE id = %s", (torneio_id,))
            else:
                conn.execute("UPDATE torneios SET finalizado = 0 WHERE id = ?", (torneio_id,))
        flash("✅ Campeonato reativado com sucesso!", "sucesso")
    except Exception as e:
        flash(f"❌ Erro ao reativar: {str(e)}", "erro")
    return redirect(url_for("admin_torneios_finalizados"))


@app.route("/admin/torneio/<int:torneio_id>/excluir", methods=["POST"])
@admin_obrigatorio
def admin_excluir_torneio(torneio_id):
    try:
        with db._conexao() as conn:
            if db.usar_postgres:
                cur = conn.cursor()
                cur.execute("""
                    DELETE FROM inscricoes WHERE etapa_id IN (SELECT id FROM etapas WHERE torneio_id = %s)
                """, (torneio_id,))
                cur.execute("""
                    DELETE FROM resultados WHERE inscricao_id IN (
                        SELECT i.id FROM inscricoes i WHERE etapa_id IN (SELECT id FROM etapas WHERE torneio_id = %s)
                    )
                """, (torneio_id,))
                cur.execute("DELETE FROM etapas WHERE torneio_id = %s", (torneio_id,))
                cur.execute("DELETE FROM torneios WHERE id = %s", (torneio_id,))
            else:
                conn.execute("""
                    DELETE FROM inscricoes WHERE etapa_id IN (SELECT id FROM etapas WHERE torneio_id = ?)
                """, (torneio_id,))
                conn.execute("""
                    DELETE FROM resultados WHERE inscricao_id IN (
                        SELECT i.id FROM inscricoes i WHERE etapa_id IN (SELECT id FROM etapas WHERE torneio_id = ?)
                    )
                """, (torneio_id,))
                conn.execute("DELETE FROM etapas WHERE torneio_id = ?", (torneio_id,))
                conn.execute("DELETE FROM torneios WHERE id = ?", (torneio_id,))
        flash("✅ Campeonato excluído com sucesso!", "sucesso")
    except Exception as e:
        flash(f"❌ Erro ao excluir: {str(e)}", "erro")
    return redirect(url_for("admin_dashboard"))


@app.route("/admin/torneios/finalizados")
@admin_obrigatorio
def admin_torneios_finalizados():
    torneios = db.listar_torneios_finalizados(session["admin_clube_id"])
    return render_template("admin_torneios_finalizados.html", torneios=torneios)


@app.route("/admin/torneios/ativos")
@admin_obrigatorio
def admin_torneios_ativos():
    torneios = db.listar_torneios_ativos(session["admin_clube_id"])
    return render_template("admin_torneios_ativos.html", torneios=torneios)


# ================================================================
# ADMIN - ATUALIZAR TORNEIO_ID DOS RESULTADOS
# ================================================================
@app.route("/admin/atualizar-torneio-id-resultados")
@admin_obrigatorio
def admin_atualizar_torneio_id_resultados():
    """Atualiza o torneio_id dos resultados_importados baseado no nome do torneio."""
    try:
        with db._conexao() as conn:
            if db.usar_postgres:
                cur = conn.cursor()
                cur.execute("SELECT COUNT(*) FROM resultados_importados WHERE torneio_id IS NULL")
                pendentes = cur.fetchone()[0]
                
                cur.execute("""
                    UPDATE resultados_importados ri
                    SET torneio_id = t.id
                    FROM torneios t
                    WHERE ri.torneio_nome = t.nome AND ri.torneio_id IS NULL
                """)
                atualizados = cur.rowcount
                conn.commit()
                
                cur.execute("SELECT COUNT(*) FROM resultados_importados WHERE torneio_id IS NULL")
                restam = cur.fetchone()[0]
                
                flash(f"✅ {atualizados} resultados atualizados! Ainda restam {restam} pendentes.", "sucesso")
                if restam > 0:
                    flash(f"⚠️ {restam} resultados ainda não têm torneio_id. Verifique se os nomes dos torneios coincidem.", "aviso")
            else:
                cur = conn.execute("SELECT COUNT(*) FROM resultados_importados WHERE torneio_id IS NULL")
                pendentes = cur.fetchone()[0]
                
                conn.execute("""
                    UPDATE resultados_importados 
                    SET torneio_id = (SELECT id FROM torneios WHERE nome = resultados_importados.torneio_nome LIMIT 1)
                    WHERE torneio_id IS NULL
                """)
                
                cur = conn.execute("SELECT COUNT(*) FROM resultados_importados WHERE torneio_id IS NULL")
                restam = cur.fetchone()[0]
                
                flash(f"✅ Atualizados! Ainda restam {restam} pendentes.", "sucesso")
    except Exception as e:
        flash(f"❌ Erro ao atualizar: {str(e)}", "erro")
    
    return redirect(url_for("admin_dashboard"))


# ================================================================
# ADMIN - FORÇAR ATUALIZAR RANKING
# ================================================================
@app.route("/admin/forcar-atualizar-ranking")
@admin_obrigatorio
def admin_forcar_atualizar_ranking():
    """Força a atualização do ranking de todos os torneios."""
    try:
        torneios = db.listar_torneios(session["admin_clube_id"])
        total_atualizados = 0
        total_torneios = 0
        
        for t in torneios:
            count = db.atualizar_ranking_geral_por_torneio(t["id"])
            total_atualizados += count
            total_torneios += 1
        
        if total_torneios == 0:
            flash("ℹ️ Nenhum torneio encontrado para atualizar.", "aviso")
        else:
            flash(f"✅ Ranking atualizado para {total_torneios} torneios! Total de {total_atualizados} registros.", "sucesso")
    except Exception as e:
        flash(f"❌ Erro ao atualizar ranking: {str(e)}", "erro")
    
    return redirect(url_for("admin_dashboard"))


# ================================================================
# ADMIN - ATUALIZAR RANKING GERAL
# ================================================================
@app.route("/admin/atualizar-ranking")
@admin_obrigatorio
def admin_atualizar_ranking():
    """Força a atualização da tabela ranking_geral a partir dos resultados_importados."""
    try:
        count = db.atualizar_ranking_geral()
        if count > 0:
            flash(f"✅ {count} registros adicionados à ranking_geral!", "sucesso")
        else:
            flash("ℹ️ Nenhum novo registro para adicionar à ranking_geral.", "aviso")
    except Exception as e:
        flash(f"❌ Erro ao atualizar ranking: {str(e)}", "erro")
    return redirect(url_for("admin_dashboard"))


# ================================================================
# ADMIN - DIAGNOSTICAR RANKING
# ================================================================
@app.route("/admin/diagnosticar-ranking")
@admin_obrigatorio
def admin_diagnosticar_ranking():
    """Diagnóstico do ranking - mostra dados para debug."""
    try:
        html = "<html><body style='font-family: monospace; padding: 20px; background: #1a1a2e; color: #eee;'>"
        html += "<h1 style='color: #d4af37;'>📊 Diagnóstico do Ranking</h1>"
        
        with db._conexao() as conn:
            if db.usar_postgres:
                cur = conn.cursor(cursor_factory=banco.RealDictCursor)
                
                html += "<h2>🏆 Torneios</h2>"
                cur.execute("SELECT id, nome, finalizado FROM torneios")
                torneios = cur.fetchall()
                for t in torneios:
                    html += f"<p><strong>{t['nome']}</strong> (ID: {t['id']}) - {'Finalizado' if t['finalizado'] else 'Ativo'}</p>"
                    
                    cur.execute("SELECT COUNT(*) as total FROM etapas WHERE torneio_id = %s", (t["id"],))
                    etapas = cur.fetchone()
                    html += f"&nbsp;&nbsp;📋 Etapas: {etapas['total']}<br>"
                    
                    cur.execute("""
                        SELECT COUNT(*) as total 
                        FROM ranking_geral rg
                        JOIN etapas e ON e.id = rg.etapa_id
                        WHERE e.torneio_id = %s AND e.finalizada = 1
                    """, (t["id"],))
                    ranking = cur.fetchone()
                    html += f"&nbsp;&nbsp;📊 Ranking entries (finalizadas): {ranking['total']}<br>"
                    
                    cur.execute("""
                        SELECT COUNT(*) as total 
                        FROM resultados_importados ri
                        JOIN etapas e ON e.nome = ri.torneio_nome AND e.data_etapa = ri.data_etapa
                        WHERE e.torneio_id = %s AND e.finalizada = 1
                    """, (t["id"],))
                    importados = cur.fetchone()
                    html += f"&nbsp;&nbsp;📥 Resultados importados (finalizadas): {importados['total']}<br><br>"
                
                cur.execute("SELECT COUNT(*) as total FROM ranking_geral")
                total = cur.fetchone()
                html += f"<h2>📊 Total ranking_geral: {total['total']}</h2>"
                
                cur.execute("SELECT COUNT(*) as total FROM resultados_importados")
                total = cur.fetchone()
                html += f"<h2>📥 Total resultados_importados: {total['total']}</h2>"
                
                # Mostra alguns registros da ranking_geral
                html += "<h2>📋 Últimos 10 registros da ranking_geral</h2>"
                cur.execute("""
                    SELECT rg.*, p.nome as passaro, s.nome as socio, e.nome as etapa
                    FROM ranking_geral rg
                    JOIN passaros p ON p.id = rg.passaro_id
                    JOIN socios s ON s.id = rg.socio_id
                    JOIN etapas e ON e.id = rg.etapa_id
                    ORDER BY rg.id DESC LIMIT 10
                """)
                rows = cur.fetchall()
                html += "<table border='1' style='border-collapse: collapse; width: 100%;'>"
                html += "<tr style='background: #2B3328;'><th>ID</th><th>Pássaro</th><th>Sócio</th><th>Etapa</th><th>Pontos</th><th>Classificação</th></tr>"
                for r in rows:
                    html += f"<tr><td>{r['id']}</td><td>{r['passaro']}</td><td>{r['socio']}</td><td>{r['etapa']}</td><td>{r['pontos']}</td><td>{r['classificacao']}</td></tr>"
                html += "</table>"
                
            else:
                # SQLite
                html += "<h2>🏆 Torneios</h2>"
                rows = conn.execute("SELECT id, nome, finalizado FROM torneios").fetchall()
                for r in rows:
                    html += f"<p><strong>{r['nome']}</strong> (ID: {r['id']}) - {'Finalizado' if r['finalizado'] else 'Ativo'}</p>"
                    
                    etapas = conn.execute("SELECT COUNT(*) as total FROM etapas WHERE torneio_id = ?", (r["id"],)).fetchone()
                    html += f"&nbsp;&nbsp;📋 Etapas: {etapas['total']}<br>"
                    
                    ranking = conn.execute("""
                        SELECT COUNT(*) as total 
                        FROM ranking_geral rg
                        JOIN etapas e ON e.id = rg.etapa_id
                        WHERE e.torneio_id = ? AND e.finalizada = 1
                    """, (r["id"],)).fetchone()
                    html += f"&nbsp;&nbsp;📊 Ranking entries (finalizadas): {ranking['total']}<br>"
                    
                    importados = conn.execute("""
                        SELECT COUNT(*) as total 
                        FROM resultados_importados ri
                        JOIN etapas e ON e.nome = ri.torneio_nome AND e.data_etapa = ri.data_etapa
                        WHERE e.torneio_id = ? AND e.finalizada = 1
                    """, (r["id"],)).fetchone()
                    html += f"&nbsp;&nbsp;📥 Resultados importados (finalizadas): {importados['total']}<br><br>"
                
                total = conn.execute("SELECT COUNT(*) as total FROM ranking_geral").fetchone()
                html += f"<h2>📊 Total ranking_geral: {total['total']}</h2>"
                
                total = conn.execute("SELECT COUNT(*) as total FROM resultados_importados").fetchone()
                html += f"<h2>📥 Total resultados_importados: {total['total']}</h2>"
        
        html += "</body></html>"
        return Response(html, mimetype="text/html")
    except Exception as e:
        return f"Erro: {str(e)}"


# ================================================================
# ADMIN - IMPORTAR CSV PARA ETAPA
# ================================================================
@app.route("/admin/etapa/<int:etapa_id>/importar-csv", methods=["GET", "POST"])
@admin_obrigatorio
def admin_importar_csv_etapa(etapa_id):
    etapa = db.obter_etapa(etapa_id)
    if etapa is None or etapa["clube_id"] != session["admin_clube_id"]:
        flash("Etapa não encontrada.", "erro")
        return redirect(url_for("admin_dashboard"))
    
    if request.method == "POST":
        try:
            if 'arquivo' not in request.files:
                flash("Nenhum arquivo selecionado.", "erro")
                return redirect(url_for("admin_importar_csv_etapa", etapa_id=etapa_id))
            
            arquivo = request.files['arquivo']
            if arquivo.filename == '':
                flash("Nenhum arquivo selecionado.", "erro")
                return redirect(url_for("admin_importar_csv_etapa", etapa_id=etapa_id))
            
            if not arquivo.filename.lower().endswith('.csv'):
                flash("Formato não suportado. Use CSV.", "erro")
                return redirect(url_for("admin_importar_csv_etapa", etapa_id=etapa_id))
            
            import tempfile
            import os
            
            with tempfile.NamedTemporaryFile(delete=False, suffix='.csv') as tmp:
                arquivo.save(tmp.name)
                caminho_tmp = tmp.name
            
            try:
                encodings = ['utf-8-sig', 'utf-8', 'latin-1', 'cp1252', 'iso-8859-1', 'cp850']
                linhas = None
                encoding_usado = None
                
                for encoding in encodings:
                    try:
                        with open(caminho_tmp, 'r', encoding=encoding) as f:
                            linhas = f.readlines()
                            encoding_usado = encoding
                            break
                    except UnicodeDecodeError:
                        continue
                
                if linhas is None:
                    os.unlink(caminho_tmp)
                    flash("Não foi possível ler o arquivo. Verifique se é um CSV válido.", "erro")
                    return redirect(url_for("admin_importar_csv_etapa", etapa_id=etapa_id))
                
                print(f"✅ Arquivo lido com codificação: {encoding_usado}")
                
                resultados = []
                for linha in linhas:
                    linha = linha.strip()
                    if not linha:
                        continue
                    
                    if ';' in linha:
                        partes = [p.strip() for p in linha.split(';')]
                    else:
                        partes = [p.strip() for p in linha.split(',')]
                    
                    if len(partes) < 8:
                        continue
                    
                    if 'POSIÇÃO' in linha.upper() or 'POSICAO' in linha.upper() or 'PROPRIETÁRIO' in linha.upper():
                        continue
                    
                    pos_str = re.sub(r'[°º]', '', partes[0].strip())
                    try:
                        posicao = int(pos_str)
                    except:
                        continue
                    
                    passaro_nome = partes[3].strip() if len(partes) > 3 else ""
                    if not passaro_nome:
                        continue
                    
                    anilha = partes[4].strip() if len(partes) > 4 else "SEM ANILHA"
                    proprietario = partes[2].strip() if len(partes) > 2 else "SEM PROPRIETÁRIO"
                    tempo_eliminatoria = partes[5].strip() if len(partes) > 5 else "00:00:000"
                    tempo = partes[6].strip() if len(partes) > 6 else "00:00:000"
                    
                    pontos_str = partes[7].strip() if len(partes) > 7 else "0"
                    try:
                        pontos = int(pontos_str)
                    except:
                        pontos = 0
                    
                    resultados.append({
                        "posicao": posicao,
                        "passaro_nome": passaro_nome,
                        "anilha": anilha,
                        "proprietario": proprietario,
                        "tempo_eliminatoria": tempo_eliminatoria,
                        "tempo": tempo,
                        "pontos": pontos
                    })
                
                os.unlink(caminho_tmp)
                
                if not resultados:
                    flash("Nenhum dado válido encontrado no CSV.", "erro")
                    return redirect(url_for("admin_importar_csv_etapa", etapa_id=etapa_id))
                
                torneio_nome = etapa.get("nome", "Etapa")
                categoria = etapa.get("categoria", "GERAL")
                data_etapa = etapa.get("data_etapa", datetime.datetime.now().strftime("%Y-%m-%d"))
                
                db.importar_resultado_etapa(torneio_nome, categoria, data_etapa, resultados, clube_id=session["admin_clube_id"])
                flash(f"✅ Resultado importado! ({len(resultados)} pássaros)", "sucesso")
                
            except Exception as e:
                if os.path.exists(caminho_tmp):
                    os.unlink(caminho_tmp)
                flash(f"Erro ao importar: {str(e)}", "erro")
            
            return redirect(url_for("admin_ver_etapa", etapa_id=etapa_id))
            
        except Exception as e:
            flash(f"Erro: {str(e)}", "erro")
            return redirect(url_for("admin_importar_csv_etapa", etapa_id=etapa_id))
    
    return render_template("admin_importar_csv_etapa.html", etapa=etapa)


# ================================================================
# ADMIN - LISTA DE APRESENTAÇÃO
# ================================================================
@app.route("/admin/etapa/<int:etapa_id>/lista-apresentacao")
@admin_obrigatorio
def admin_lista_apresentacao(etapa_id):
    etapa = db.obter_etapa(etapa_id)
    if etapa is None or etapa["clube_id"] != session["admin_clube_id"]:
        flash("Etapa não encontrada.", "erro")
        return redirect(url_for("admin_dashboard"))
    
    inscritos = db.listar_inscritos_na_etapa(etapa_id)
    
    lista = []
    for i, ins in enumerate(inscritos, 1):
        lista.append({
            "ordem_sequencial": i,
            "ordem_sistema": ins["ordem"] if ins["ordem"] else "—",
            "passaro_nome": ins["passaro_nome"],
            "codigo_ave": ins["codigo_ave"],
            "socio_nome": ins["socio_nome"]
        })
    
    return render_template("admin_lista_apresentacao.html", 
                          etapa=etapa, 
                          lista=lista,
                          modalidade=etapa["modalidade"])


@app.route("/admin/etapa/<int:etapa_id>/exportar-lista")
@admin_obrigatorio
def admin_exportar_lista_apresentacao(etapa_id):
    try:
        import openpyxl
        from openpyxl.styles import Font, Alignment
        
        etapa = db.obter_etapa(etapa_id)
        if etapa is None or etapa["clube_id"] != session["admin_clube_id"]:
            flash("Etapa não encontrada.", "erro")
            return redirect(url_for("admin_dashboard"))
        
        inscritos = db.listar_inscritos_na_etapa(etapa_id)
        
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Lista Apresentacao"
        
        headers = ["#", "ORDEM/ESTACA", "PÁSSARO", "ANILHA", "PROPRIETÁRIO"]
        for col, header in enumerate(headers, 1):
            cell = ws.cell(row=1, column=col, value=header)
            cell.font = Font(bold=True)
            cell.alignment = Alignment(horizontal="center")
        
        for row, ins in enumerate(inscritos, 2):
            ws.cell(row=row, column=1, value=row-1)
            ws.cell(row=row, column=2, value=ins["ordem"] if ins["ordem"] else "")
            ws.cell(row=row, column=3, value=ins["passaro_nome"])
            ws.cell(row=row, column=4, value=ins["codigo_ave"])
            ws.cell(row=row, column=5, value=ins["socio_nome"])
        
        for col in range(1, 6):
            ws.column_dimensions[chr(64 + col)].width = 20
        
        from io import BytesIO
        output = BytesIO()
        wb.save(output)
        output.seek(0)
        
        nome_arquivo = f"lista_apresentacao_{etapa['nome']}_{etapa['data_etapa']}.xlsx"
        
        return send_file(
            output,
            as_attachment=True,
            download_name=nome_arquivo,
            mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
        
    except ImportError:
        flash("Biblioteca 'openpyxl' não instalada.", "erro")
        return redirect(url_for("admin_ver_etapa", etapa_id=etapa_id))
    except Exception as e:
        flash(f"Erro ao exportar: {str(e)}", "erro")
        return redirect(url_for("admin_ver_etapa", etapa_id=etapa_id))


@app.route("/admin/etapa/<int:etapa_id>/exportar-lista-livre")
@admin_obrigatorio
def admin_exportar_lista_livre(etapa_id):
    try:
        import openpyxl
        from openpyxl.styles import Font, Alignment
        
        etapa = db.obter_etapa(etapa_id)
        if etapa is None or etapa["clube_id"] != session["admin_clube_id"]:
            flash("Etapa não encontrada.", "erro")
            return redirect(url_for("admin_dashboard"))
        
        if etapa["modalidade"] != "CANTO_LIVRE":
            flash("Esta função é apenas para Canto Livre.", "erro")
            return redirect(url_for("admin_ver_etapa", etapa_id=etapa_id))
        
        inscritos = db.listar_inscritos_na_etapa(etapa_id)
        
        inscritos_ordenados = sorted(
            [ins for ins in inscritos if ins["ordem"] is not None],
            key=lambda x: x["ordem"]
        )
        sem_ordem = [ins for ins in inscritos if ins["ordem"] is None]
        inscritos_ordenados.extend(sem_ordem)
        
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Lista Apresentacao"
        
        headers = ["NOME", "ANILHA", "PROPRIETÁRIO"]
        for col, header in enumerate(headers, 1):
            cell = ws.cell(row=1, column=col, value=header)
            cell.font = Font(bold=True, size=12)
            cell.alignment = Alignment(horizontal="center")
        
        for row, ins in enumerate(inscritos_ordenados, 2):
            ws.cell(row=row, column=1, value=ins["passaro_nome"])
            ws.cell(row=row, column=2, value=ins["codigo_ave"])
            ws.cell(row=row, column=3, value=ins["socio_nome"])
        
        ws.column_dimensions['A'].width = 30
        ws.column_dimensions['B'].width = 25
        ws.column_dimensions['C'].width = 30
        
        from io import BytesIO
        output = BytesIO()
        wb.save(output)
        output.seek(0)
        
        nome_arquivo = f"lista_livre_{etapa['nome']}_{etapa['data_etapa']}.xlsx"
        
        return send_file(
            output,
            as_attachment=True,
            download_name=nome_arquivo,
            mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
        
    except ImportError:
        flash("Biblioteca 'openpyxl' não instalada.", "erro")
        return redirect(url_for("admin_ver_etapa", etapa_id=etapa_id))
    except Exception as e:
        flash(f"Erro ao exportar: {str(e)}", "erro")
        return redirect(url_for("admin_ver_etapa", etapa_id=etapa_id))


# ================================================================
# ADMIN - RESULTADO MANUAL (CORRIGIDO)
# ================================================================
@app.route("/admin/etapa/<int:etapa_id>/resultado-manual", methods=["GET", "POST"])
@admin_obrigatorio
def admin_resultado_manual(etapa_id):
    etapa = db.obter_etapa(etapa_id)
    if etapa is None or etapa["clube_id"] != session["admin_clube_id"]:
        flash("Etapa não encontrada.", "erro")
        return redirect(url_for("admin_dashboard"))
    
    inscritos = db.listar_inscritos_na_etapa(etapa_id)
    resultados = db.obter_resultados_etapa(etapa_id)
    
    # Cria um dicionário para fácil acesso
    resultados_dict = {}
    for r in resultados:
        resultados_dict[r["inscricao_id"]] = r
    
    dados = []
    for ins in inscritos:
        resultado = resultados_dict.get(ins["inscricao_id"])
        dados.append({
            "inscricao_id": ins["inscricao_id"],
            "ordem": ins["ordem"],
            "passaro_nome": ins["passaro_nome"],
            "codigo_ave": ins["codigo_ave"],
            "socio_nome": ins["socio_nome"],
            "resultado": resultado,
            "modalidade": etapa["modalidade"]
        })
    
    return render_template("admin_resultado_manual.html", 
                          etapa=etapa, 
                          dados=dados)


@app.route("/admin/resultado-manual/salvar", methods=["POST"])
@admin_obrigatorio
def admin_resultado_manual_salvar():
    try:
        inscricao_id = request.form.get("inscricao_id", type=int)
        posicao = request.form.get("posicao", type=int)
        tempo_parcial = request.form.get("tempo_parcial", "").strip()
        tempo_final = request.form.get("tempo_final", "").strip()
        
        if not inscricao_id:
            flash("Inscrição não identificada.", "erro")
            return redirect(request.referrer)
        
        # Busca a inscrição para saber a modalidade
        with db._conexao() as conn:
            if db.usar_postgres:
                cur = conn.cursor(cursor_factory=banco.RealDictCursor)
                cur.execute("""
                    SELECT i.*, e.modalidade 
                    FROM inscricoes i
                    JOIN etapas e ON e.id = i.etapa_id
                    WHERE i.id = %s
                """, (inscricao_id,))
                insc = cur.fetchone()
            else:
                row = conn.execute("""
                    SELECT i.*, e.modalidade 
                    FROM inscricoes i
                    JOIN etapas e ON e.id = i.etapa_id
                    WHERE i.id = ?
                """, (inscricao_id,)).fetchone()
                insc = dict(row) if row else None
            
            if not insc:
                flash("Inscrição não encontrada.", "erro")
                return redirect(request.referrer)
            
            if not posicao:
                flash("Posição é obrigatória.", "erro")
                return redirect(request.referrer)
            
            if insc["modalidade"] == "CANTO_LIVRE":
                if not tempo_final:
                    flash("Tempo Final é obrigatório para Canto Livre.", "erro")
                    return redirect(request.referrer)
                try:
                    notas = [float(tempo_final.replace(":", ".")), 0, 0, 0, 0]
                except:
                    notas = [0, 0, 0, 0, 0]
            else:
                if not tempo_parcial or not tempo_final:
                    flash("Tempo Parcial e Tempo Final são obrigatórios para Fibra.", "erro")
                    return redirect(request.referrer)
                try:
                    notas = [float(tempo_parcial.replace(":", ".")), float(tempo_final.replace(":", ".")), 0, 0, 0]
                except:
                    notas = [0, 0, 0, 0, 0]
        
        db.salvar_resultado_inscricao(inscricao_id, notas, posicao)
        flash("Resultado salvo com sucesso!", "sucesso")
        
    except Exception as e:
        flash(f"Erro ao salvar: {str(e)}", "erro")
    
    return redirect(request.referrer)


@app.route("/admin/resultado-manual/<int:resultado_id>/excluir", methods=["POST"])
@admin_obrigatorio
def admin_resultado_manual_excluir(resultado_id):
    try:
        with db._conexao() as conn:
            if db.usar_postgres:
                cur = conn.cursor()
                cur.execute("DELETE FROM resultados WHERE id = %s", (resultado_id,))
            else:
                conn.execute("DELETE FROM resultados WHERE id = ?", (resultado_id,))
        flash("Resultado excluído com sucesso!", "sucesso")
    except Exception as e:
        flash(f"Erro ao excluir: {str(e)}", "erro")
    return redirect(request.referrer)


# ================================================================
# ADMIN - RESULTADOS
# ================================================================
@app.route("/admin/etapa/<int:etapa_id>/resultados", methods=["GET", "POST"])
@admin_obrigatorio
def admin_resultados_etapa(etapa_id):
    etapa = db.obter_etapa(etapa_id)
    if etapa is None or etapa["clube_id"] != session["admin_clube_id"]:
        flash("Etapa não encontrada.", "erro")
        return redirect(url_for("admin_dashboard"))
    
    if request.method == "POST":
        for ins in db.listar_inscritos_na_etapa(etapa_id):
            inscricao_id = ins["inscricao_id"]
            classificacao = request.form.get(f"classificacao_{inscricao_id}", type=int)
            
            tempo_parcial = request.form.get(f"tempo_parcial_{inscricao_id}", "").strip()
            tempo_final = request.form.get(f"tempo_final_{inscricao_id}", "").strip()
            
            if classificacao:
                try:
                    if etapa["modalidade"] == "CANTO_LIVRE":
                        try:
                            notas = [float(tempo_final.replace(":", ".")) if tempo_final else 0, 0, 0, 0, 0]
                        except:
                            notas = [0, 0, 0, 0, 0]
                    else:
                        try:
                            notas = [
                                float(tempo_parcial.replace(":", ".")) if tempo_parcial else 0,
                                float(tempo_final.replace(":", ".")) if tempo_final else 0,
                                0, 0, 0
                            ]
                        except:
                            notas = [0, 0, 0, 0, 0]
                    db.salvar_resultado_inscricao(inscricao_id, notas, classificacao)
                except Exception as e:
                    flash(f"Erro ao salvar {ins['passaro_nome']}: {str(e)}", "erro")
        
        flash("Resultados salvos com sucesso!", "sucesso")
        return redirect(url_for("admin_resultados_etapa", etapa_id=etapa_id))
    
    inscritos = db.listar_inscritos_na_etapa(etapa_id)
    resultados = db.obter_resultados_etapa(etapa_id)
    
    return render_template("admin_resultados_etapa.html", 
                          etapa=etapa, 
                          inscritos=inscritos,
                          resultados=resultados)


@app.route("/admin/resultados")
@admin_obrigatorio
def admin_resultados():
    etapas = db.listar_etapas_importadas(session["admin_clube_id"])
    return render_template("admin_resultados.html", etapas=etapas)


@app.route("/admin/resultados/importar", methods=["GET", "POST"])
@admin_obrigatorio
def admin_importar_resultado():
    if request.method == "POST":
        try:
            torneio_nome = request.form.get("torneio_nome", "").strip()
            categoria = request.form.get("categoria", "").strip()
            data_etapa = request.form.get("data_etapa", "")
            dados = request.form.get("dados", "").strip()
            
            if not torneio_nome or not categoria or not data_etapa or not dados:
                flash("Todos os campos são obrigatórios.", "erro")
                return render_template("admin_importar_resultado.html")
            
            linhas = dados.strip().split('\n')
            resultados = []
            
            for linha in linhas:
                if not linha.strip():
                    continue
                partes = [p.strip() for p in linha.split('|')]
                if len(partes) < 6:
                    continue
                
                pos_str = re.sub(r'[°º]', '', partes[0].strip())
                try:
                    posicao = int(pos_str)
                except:
                    continue
                
                passaro_nome = partes[1].strip()
                anilha = partes[2].strip()
                proprietario = partes[3].strip()
                tempo = partes[4].strip()
                
                pontos_str = partes[5].strip()
                try:
                    pontos = int(pontos_str)
                except:
                    pontos = 0
                
                resultados.append({
                    "posicao": posicao,
                    "passaro_nome": passaro_nome,
                    "anilha": anilha,
                    "proprietario": proprietario,
                    "tempo": tempo,
                    "pontos": pontos
                })
            
            if not resultados:
                flash("Nenhum dado válido encontrado.", "erro")
                return render_template("admin_importar_resultado.html")
            
            db.importar_resultado_etapa(torneio_nome, categoria, data_etapa, resultados, clube_id=session["admin_clube_id"])
            flash(f"Resultado importado! ({len(resultados)} pássaros)", "sucesso")
            return redirect(url_for("admin_resultados"))
            
        except Exception as e:
            flash(f"Erro ao importar: {str(e)}", "erro")
            return render_template("admin_importar_resultado.html")
    
    return render_template("admin_importar_resultado.html")


@app.route("/admin/resultados/upload", methods=["GET", "POST"])
@admin_obrigatorio
def admin_upload_resultado():
    if request.method == "POST":
        try:
            if 'arquivo' not in request.files:
                flash("Nenhum arquivo selecionado.", "erro")
                return redirect(url_for("admin_upload_resultado"))
            
            arquivo = request.files['arquivo']
            if arquivo.filename == '':
                flash("Nenhum arquivo selecionado.", "erro")
                return redirect(url_for("admin_upload_resultado"))
            
            if not arquivo.filename.lower().endswith(('.csv', '.xlsx')):
                flash("Formato não suportado. Use CSV ou Excel.", "erro")
                return redirect(url_for("admin_upload_resultado"))
            
            import tempfile
            import os
            
            with tempfile.NamedTemporaryFile(delete=False, suffix='.csv' if arquivo.filename.lower().endswith('.csv') else '.xlsx') as tmp:
                arquivo.save(tmp.name)
                caminho_tmp = tmp.name
            
            torneio_nome = request.form.get("torneio_nome", "").strip()
            categoria = request.form.get("categoria", "").strip()
            data_etapa = request.form.get("data_etapa", "")
            
            if not torneio_nome or not categoria or not data_etapa:
                flash("Todos os campos são obrigatórios.", "erro")
                os.unlink(caminho_tmp)
                return render_template("admin_upload_resultado.html")
            
            try:
                if arquivo.filename.lower().endswith('.csv'):
                    db.importar_csv_resultado(caminho_tmp, torneio_nome, categoria, data_etapa, clube_id=session["admin_clube_id"])
                else:
                    from openpyxl import load_workbook
                    wb = load_workbook(caminho_tmp, data_only=True)
                    ws = wb.active
                    
                    resultados = []
                    for row in ws.iter_rows(min_row=2, values_only=True):
                        if row and row[0] is not None:
                            try:
                                resultados.append({
                                    "posicao": int(row[0]) if row[0] is not None else 0,
                                    "passaro_nome": str(row[2]) if row[2] is not None else "",
                                    "anilha": str(row[3]) if row[3] is not None else "",
                                    "proprietario": str(row[1]) if row[1] is not None else "",
                                    "tempo": str(row[4]) if row[4] is not None else "",
                                    "pontos": int(row[5]) if row[5] is not None else 0
                                })
                            except (ValueError, TypeError):
                                continue
                    
                    if not resultados:
                        raise ValueError("Nenhum dado válido encontrado no Excel.")
                    
                    db.importar_resultado_etapa(torneio_nome, categoria, data_etapa, resultados, clube_id=session["admin_clube_id"])
                
                os.unlink(caminho_tmp)
                flash("Resultado importado com sucesso!", "sucesso")
                return redirect(url_for("admin_resultados"))
                
            except Exception as e:
                os.unlink(caminho_tmp)
                flash(f"Erro ao importar: {str(e)}", "erro")
                return render_template("admin_upload_resultado.html")
            
        except Exception as e:
            flash(f"Erro: {str(e)}", "erro")
            return render_template("admin_upload_resultado.html")
    
    return render_template("admin_upload_resultado.html")


@app.route("/admin/resultados/editar/<torneio_nome>/<data_etapa>/<categoria>", methods=["GET", "POST"])
@admin_obrigatorio
def admin_editar_resultado(torneio_nome, data_etapa, categoria):
    if not db.resultado_pertence_ao_clube(torneio_nome, data_etapa, categoria, session["admin_clube_id"]):
        flash("Resultado não encontrado neste clube.", "erro")
        return redirect(url_for("admin_resultados"))
    if request.method == "POST":
        try:
            dados = request.form.get("dados", "").strip()
            
            if not dados:
                flash("Os dados são obrigatórios.", "erro")
                return render_template("admin_editar_resultado.html", 
                                      torneio_nome=torneio_nome, 
                                      data_etapa=data_etapa, 
                                      categoria=categoria)
            
            linhas = dados.strip().split('\n')
            resultados = []
            
            for linha in linhas:
                if not linha.strip():
                    continue
                partes = [p.strip() for p in linha.split('|')]
                if len(partes) < 6:
                    continue
                
                pos_str = re.sub(r'[°º]', '', partes[0].strip())
                try:
                    posicao = int(pos_str)
                except:
                    continue
                
                passaro_nome = partes[1].strip()
                anilha = partes[2].strip()
                proprietario = partes[3].strip()
                tempo = partes[4].strip()
                
                pontos_str = partes[5].strip()
                try:
                    pontos = int(pontos_str)
                except:
                    pontos = 0
                
                resultados.append({
                    "posicao": posicao,
                    "passaro_nome": passaro_nome,
                    "anilha": anilha,
                    "proprietario": proprietario,
                    "tempo": tempo,
                    "pontos": pontos
                })
            
            if not resultados:
                flash("Nenhum dado válido encontrado.", "erro")
                return render_template("admin_editar_resultado.html", 
                                      torneio_nome=torneio_nome, 
                                      data_etapa=data_etapa, 
                                      categoria=categoria)
            
            db.editar_resultado_etapa(torneio_nome, data_etapa, categoria, resultados, clube_id=session["admin_clube_id"])
            flash(f"Resultado atualizado com sucesso!", "sucesso")
            return redirect(url_for("admin_resultados"))
            
        except Exception as e:
            flash(f"Erro ao editar: {str(e)}", "erro")
            return render_template("admin_editar_resultado.html", 
                                  torneio_nome=torneio_nome, 
                                  data_etapa=data_etapa, 
                                  categoria=categoria)
    
    resultados = db.obter_resultado_etapa_importado(torneio_nome, data_etapa, categoria)
    return render_template("admin_editar_resultado.html", 
                          torneio_nome=torneio_nome, 
                          data_etapa=data_etapa, 
                          categoria=categoria,
                          resultados=resultados)


@app.route("/admin/resultados/excluir", methods=["POST"])
@admin_obrigatorio
def admin_excluir_etapa():
    torneio_nome = request.form.get("torneio_nome", "").strip()
    data_etapa = request.form.get("data_etapa", "")
    categoria = request.form.get("categoria", "").strip()

    if not db.resultado_pertence_ao_clube(torneio_nome, data_etapa, categoria, session["admin_clube_id"]):
        flash("Resultado não encontrado neste clube.", "erro")
        return redirect(url_for("admin_resultados"))
    
    try:
        db.excluir_etapa_importada(torneio_nome, data_etapa, categoria, clube_id=session["admin_clube_id"])
        flash(f"Etapa excluída com sucesso!", "sucesso")
    except Exception as e:
        flash(f"Erro ao excluir: {str(e)}", "erro")
    
    return redirect(url_for("admin_resultados"))


@app.route("/admin/resultados/exportar/<torneio_nome>/<data_etapa>/<categoria>")
@admin_obrigatorio
def admin_exportar_inscritos(torneio_nome, data_etapa, categoria):
    if not db.resultado_pertence_ao_clube(torneio_nome, data_etapa, categoria, session["admin_clube_id"]):
        flash("Resultado não encontrado neste clube.", "erro")
        return redirect(url_for("admin_resultados"))
    try:
        import openpyxl
        from openpyxl.styles import Font, Alignment
        
        inscritos = db.exportar_inscritos_para_excel(torneio_nome, data_etapa, categoria)
        
        if not inscritos:
            flash("Nenhum inscrito encontrado.", "erro")
            return redirect(url_for("admin_resultados"))
        
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Inscritos"
        
        headers = ["NOME", "ANILHA", "PROPRIETÁRIO"]
        for col, header in enumerate(headers, 1):
            cell = ws.cell(row=1, column=col, value=header)
            cell.font = Font(bold=True)
            cell.alignment = Alignment(horizontal="center")
        
        for row, ins in enumerate(inscritos, 2):
            ws.cell(row=row, column=1, value=ins["passaro_nome"])
            ws.cell(row=row, column=2, value=ins["anilha"])
            ws.cell(row=row, column=3, value=ins["proprietario"])
        
        for col in range(1, 4):
            ws.column_dimensions[chr(64 + col)].width = 30
        
        from io import BytesIO
        output = BytesIO()
        wb.save(output)
        output.seek(0)
        
        nome_arquivo = f"inscritos_{categoria}_{data_etapa}.xlsx"
        
        return send_file(
            output,
            as_attachment=True,
            download_name=nome_arquivo,
            mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
        
    except ImportError:
        flash("Biblioteca 'openpyxl' não instalada.", "erro")
        return redirect(url_for("admin_resultados"))
    except Exception as e:
        flash(f"Erro ao exportar: {str(e)}", "erro")
        return redirect(url_for("admin_resultados"))


# ================================================================
# ADMIN - TRANSFERÊNCIAS
# ================================================================
@app.route("/admin/transferencias")
@admin_obrigatorio
def admin_transferencias():
    transferencias = db.listar_transferencias_pendentes(clube_origem_id=session["admin_clube_id"])
    return render_template("admin_transferencias.html", transferencias=transferencias)


@app.route("/admin/transferencia/<int:transferencia_id>/aprovar", methods=["POST"])
@admin_obrigatorio
def admin_aprovar_transferencia(transferencia_id):
    if db.obter_clube_origem_transferencia(transferencia_id) != session["admin_clube_id"]:
        flash("Transferência não encontrada neste clube.", "erro")
        return redirect(url_for("admin_transferencias"))
    try:
        db.aprovar_transferencia_admin(transferencia_id)
        flash("Transferência aprovada!", "sucesso")
    except (regras.ErroValidacao, ValueError) as e:
        flash(str(e), "erro")
    return redirect(url_for("admin_transferencias"))


@app.route("/admin/transferencia/<int:transferencia_id>/recusar", methods=["POST"])
@admin_obrigatorio
def admin_recusar_transferencia(transferencia_id):
    if db.obter_clube_origem_transferencia(transferencia_id) != session["admin_clube_id"]:
        flash("Transferência não encontrada neste clube.", "erro")
        return redirect(url_for("admin_transferencias"))
    try:
        db.recusar_transferencia_admin(transferencia_id)
        flash("Transferência recusada.", "sucesso")
    except (regras.ErroValidacao, ValueError) as e:
        flash(str(e), "erro")
    return redirect(url_for("admin_transferencias"))


# ================================================================
# ADMIN - PAGAMENTOS
# ================================================================
@app.route("/admin/pagamento/<int:inscricao_id>/confirmar", methods=["POST"])
@admin_obrigatorio
def admin_confirmar_pagamento(inscricao_id):
    try:
        db.confirmar_pagamento(inscricao_id)
        flash("Pagamento confirmado!", "sucesso")
    except ValueError as e:
        flash(str(e), "erro")
    return redirect(request.referrer or url_for("admin_dashboard"))


@app.route("/admin/pagamento/<int:inscricao_id>/recusar", methods=["POST"])
@admin_obrigatorio
def admin_recusar_pagamento(inscricao_id):
    try:
        db.recusar_pagamento(inscricao_id)
        flash("Pagamento recusado.", "sucesso")
    except ValueError as e:
        flash(str(e), "erro")
    return redirect(request.referrer or url_for("admin_dashboard"))


# ================================================================
# ADMIN - APROVAÇÃO DE EDIÇÕES
# ================================================================
@app.route("/admin/edicoes/<int:edicao_id>/aprovar", methods=["POST"])
@admin_obrigatorio
def admin_aprovar_edicao(edicao_id):
    if db.obter_clube_da_edicao(edicao_id) != session["admin_clube_id"]:
        flash("Edição não encontrada neste clube.", "erro")
        return redirect(url_for("admin_dashboard"))
    try:
        db.aprovar_edicao_passaro(edicao_id)
        flash("Edição aprovada!", "sucesso")
    except ValueError as e:
        flash(str(e), "erro")
    return redirect(url_for("admin_dashboard"))


@app.route("/admin/edicoes/<int:edicao_id>/rejeitar", methods=["POST"])
@admin_obrigatorio
def admin_rejeitar_edicao(edicao_id):
    if db.obter_clube_da_edicao(edicao_id) != session["admin_clube_id"]:
        flash("Edição não encontrada neste clube.", "erro")
        return redirect(url_for("admin_dashboard"))
    try:
        db.rejeitar_edicao_passaro(edicao_id)
        flash("Edição rejeitada.", "sucesso")
    except ValueError as e:
        flash(str(e), "erro")
    return redirect(url_for("admin_dashboard"))


# ================================================================
# ADMIN - CANCELAR INSCRIÇÃO
# ================================================================
@app.route("/admin/inscricao/<int:inscricao_id>/cancelar", methods=["POST"])
@admin_obrigatorio
def admin_cancelar_inscricao(inscricao_id):
    try:
        with db._conexao() as conn:
            if db.usar_postgres:
                cur = conn.cursor(cursor_factory=banco.RealDictCursor)
                cur.execute("SELECT passaro_id FROM inscricoes WHERE id = %s", (inscricao_id,))
                insc = cur.fetchone()
            else:
                row = conn.execute("SELECT passaro_id FROM inscricoes WHERE id = ?", (inscricao_id,)).fetchone()
                insc = dict(row) if row else None
            
            if not insc:
                flash("Inscrição não encontrada.", "erro")
                return redirect(request.referrer or url_for("area_socio"))
            
            if db.usar_postgres:
                cur.execute("SELECT socio_id FROM passaros WHERE id = %s", (insc["passaro_id"],))
                passaro = cur.fetchone()
            else:
                row = conn.execute("SELECT socio_id FROM passaros WHERE id = ?", (insc["passaro_id"],)).fetchone()
                passaro = dict(row) if row else None
            
            if not passaro:
                flash("Pássaro não encontrado.", "erro")
                return redirect(request.referrer or url_for("area_socio"))
        
        db.cancelar_inscricao(inscricao_id, passaro["socio_id"])
        flash("Inscrição cancelada pelo administrador!", "sucesso")
    except (regras.ErroValidacao, ValueError) as e:
        flash(str(e), "erro")
    return redirect(request.referrer or url_for("area_socio"))


# ================================================================
# ADMIN - BACKUP (COM DOWNLOAD E SALVAR NA PASTA)
# ================================================================
@app.route("/admin/backup", methods=["GET", "POST"])
@admin_obrigatorio
def admin_backup():
    if request.method == "POST":
        acao = request.form.get("acao", "")
        
        if acao == "criar":
            try:
                backup_file = db.fazer_backup()
                if backup_file:
                    flash(f"✅ Backup criado com sucesso! Arquivo: {backup_file}", "sucesso")
                else:
                    flash("❌ Erro ao criar backup.", "erro")
            except Exception as e:
                flash(f"❌ Erro ao criar backup: {str(e)}", "erro")
        
        elif acao == "restaurar":
            try:
                backup_file = request.form.get("backup_file", "")
                if backup_file:
                    db.restaurar_backup(backup_file)
                    flash(f"✅ Backup {backup_file} restaurado com sucesso!", "sucesso")
                else:
                    flash("❌ Selecione um arquivo de backup.", "erro")
            except Exception as e:
                flash(f"❌ Erro ao restaurar: {str(e)}", "erro")
        
        return redirect(url_for("admin_backup"))
    
    # Lista arquivos de backup na pasta
    backup_files = db.listar_backups()
    
    total_resultados = db.contar_resultados_importados()
    db_exists = True
    
    return render_template("admin_backup.html", 
                          db_exists=db_exists,
                          db_size="N/A (PostgreSQL)",
                          total_resultados=total_resultados,
                          backups=backup_files)


@app.route("/admin/backup/download/<filename>")
@admin_obrigatorio
def admin_backup_download(filename):
    try:
        if not filename.startswith("backup_"):
            flash("Arquivo inválido.", "erro")
            return redirect(url_for("admin_backup"))
        
        if not os.path.exists(filename):
            flash("Arquivo não encontrado.", "erro")
            return redirect(url_for("admin_backup"))
        
        return send_file(
            filename,
            as_attachment=True,
            download_name=filename
        )
    except Exception as e:
        flash(f"Erro ao baixar: {str(e)}", "erro")
        return redirect(url_for("admin_backup"))


# ================================================================
# SÓCIO - AVISOS
# ================================================================
@app.route("/area-socio/marcar-aviso-lido/<int:aviso_id>", methods=["POST"])
@login_obrigatorio
def marcar_aviso_lido(aviso_id):
    try:
        db.marcar_aviso_lido(aviso_id, session["socio_id"])
        flash("Aviso marcado como lido!", "sucesso")
    except Exception as e:
        flash(f"Erro: {str(e)}", "erro")
    return redirect(url_for("area_socio"))


# ================================================================
# ÁREA DO SÓCIO
# ================================================================
@app.route("/area-socio")
@login_obrigatorio
def area_socio():
    socio_id = session["socio_id"]
    socio = db.obter_socio(socio_id)
    passaros = db.listar_passaros_do_socio(socio_id)
    
    avisos = db.listar_avisos_nao_lidos(socio_id)
    transferencias = db.listar_transferencias_do_socio(socio_id)
    
    for p in passaros:
        try:
            p["categoria"] = regras.calcular_categoria(p["codigo_ave"])
        except regras.ErroValidacao:
            p["categoria"] = None
    
    inscricoes_agrupadas = db.listar_inscricoes_do_socio_por_categoria(socio_id)
    torneios = db.listar_torneios(socio["clube_id"])
    festivos = db.listar_festivos(socio["clube_id"])
    
    return render_template("area_socio.html", 
                          socio=socio,
                          passaros=passaros, 
                          inscricoes_agrupadas=inscricoes_agrupadas,
                          torneios=torneios, 
                          festivos=festivos,
                          avisos=avisos,
                          transferencias=transferencias)


@app.route("/area-socio/passaros/novo", methods=["GET", "POST"])
@login_obrigatorio
def novo_passaro():
    if request.method == "POST":
        nome = request.form.get("nome", "").strip()
        sigla_criador = request.form.get("sigla_criador", "").strip().upper()
        numero_criador = request.form.get("numero_criador", "").strip()
        numero_anilha = request.form.get("numero_anilha", "").strip()
        ano_anilha = request.form.get("ano_anilha", "").strip()

        try:
            db.cadastrar_passaro(
                socio_id=session["socio_id"],
                nome=nome,
                sigla_criador=sigla_criador,
                numero_criador=numero_criador,
                numero_anilha=numero_anilha,
                ano_anilha=ano_anilha
            )
            return render_template("novo_passaro.html", 
                                 passaro_cadastrado=nome,
                                 nome="",
                                 sigla_criador="",
                                 numero_criador="",
                                 numero_anilha="",
                                 ano_anilha="")
        except (regras.ErroValidacao, ValueError) as e:
            flash(str(e), "erro")
            return render_template("novo_passaro.html", 
                                 nome=nome,
                                 sigla_criador=sigla_criador,
                                 numero_criador=numero_criador,
                                 numero_anilha=numero_anilha,
                                 ano_anilha=ano_anilha)

    socio = db.obter_socio(session["socio_id"])
    return render_template("novo_passaro.html", socio=socio)


@app.route("/area-socio/passaros/<int:passaro_id>/editar", methods=["GET", "POST"])
@login_obrigatorio
def editar_passaro(passaro_id):
    socio_id = session["socio_id"]
    passaro = db.obter_passaro(passaro_id)
    
    if passaro is None or passaro["socio_id"] != socio_id:
        flash("Pássaro não encontrado.", "erro")
        return redirect(url_for("area_socio"))
    
    with db._conexao() as conn:
        if db.usar_postgres:
            cur = conn.cursor(cursor_factory=banco.RealDictCursor)
            cur.execute("SELECT id FROM inscricoes WHERE passaro_id = %s LIMIT 1", (passaro_id,))
            participou = cur.fetchone()
        else:
            row = conn.execute("SELECT id FROM inscricoes WHERE passaro_id = ? LIMIT 1", (passaro_id,)).fetchone()
            participou = dict(row) if row else None
    
    if participou:
        if request.method == "POST":
            nome = request.form.get("nome", "").strip()
            sigla_criador = request.form.get("sigla_criador", "").strip().upper()
            numero_criador = request.form.get("numero_criador", "").strip()
            numero_anilha = request.form.get("numero_anilha", "").strip()
            ano_anilha = request.form.get("ano_anilha", "").strip()
            
            try:
                db.editar_passaro(socio_id, passaro_id, nome, sigla_criador, 
                                 numero_criador, numero_anilha, ano_anilha)
                flash("Solicitação de edição enviada para aprovação.", "sucesso")
                return redirect(url_for("area_socio"))
            except (regras.ErroValidacao, ValueError) as e:
                flash(str(e), "erro")
                return render_template("editar_passaro.html", passaro=passaro, 
                                      nome=nome, sigla_criador=sigla_criador,
                                      numero_criador=numero_criador,
                                      numero_anilha=numero_anilha, ano_anilha=ano_anilha)
        
        return render_template("editar_passaro.html", passaro=passaro, precisa_aprovacao=True)
    
    else:
        if request.method == "POST":
            nome = request.form.get("nome", "").strip()
            sigla_criador = request.form.get("sigla_criador", "").strip().upper()
            numero_criador = request.form.get("numero_criador", "").strip()
            numero_anilha = request.form.get("numero_anilha", "").strip()
            ano_anilha = request.form.get("ano_anilha", "").strip()
            
            try:
                with db._conexao() as conn:
                    if db.usar_postgres:
                        cur = conn.cursor()
                        cur.execute("""
                            UPDATE passaros SET 
                                nome = %s, sigla_criador = %s, numero_criador = %s,
                                numero_anilha = %s, ano_anilha = %s
                            WHERE id = %s AND socio_id = %s
                        """, (nome, sigla_criador, numero_criador, numero_anilha, ano_anilha, 
                              passaro_id, socio_id))
                    else:
                        conn.execute("""
                            UPDATE passaros SET 
                                nome = ?, sigla_criador = ?, numero_criador = ?,
                                numero_anilha = ?, ano_anilha = ?
                            WHERE id = ? AND socio_id = ?
                        """, (nome, sigla_criador, numero_criador, numero_anilha, ano_anilha, 
                              passaro_id, socio_id))
                flash("Pássaro atualizado com sucesso!", "sucesso")
                return redirect(url_for("area_socio"))
            except (regras.ErroValidacao, ValueError) as e:
                flash(str(e), "erro")
                return render_template("editar_passaro.html", passaro=passaro,
                                      nome=nome, sigla_criador=sigla_criador,
                                      numero_criador=numero_criador,
                                      numero_anilha=numero_anilha, ano_anilha=ano_anilha)
        
        return render_template("editar_passaro.html", passaro=passaro, precisa_aprovacao=False)


@app.route("/area-socio/editar-perfil", methods=["GET", "POST"])
@login_obrigatorio
def editar_perfil():
    socio_id = session["socio_id"]
    socio = db.obter_socio(socio_id)
    
    if request.method == "POST":
        nome = request.form.get("nome", "").strip()
        nascimento = request.form.get("nascimento", "")
        sexo = request.form.get("sexo", "")
        criatorio = request.form.get("criatorio", "").strip()
        cep = request.form.get("cep", "").strip()
        endereco = request.form.get("endereco", "").strip()
        numero = request.form.get("numero", "").strip()
        complemento = request.form.get("complemento", "").strip()
        bairro = request.form.get("bairro", "").strip()
        cidade = request.form.get("cidade", "").strip()
        uf = request.form.get("uf", "").strip().upper()
        pais = request.form.get("pais", "").strip()
        ddi = request.form.get("ddi", "").strip()
        ddd = request.form.get("ddd", "").strip()
        celular = request.form.get("celular", "").strip()
        whatsapp = request.form.get("whatsapp", "").strip()
        email = request.form.get("email", "").strip()
        facebook = request.form.get("facebook", "").strip()
        instagram = request.form.get("instagram", "").strip()
        youtube = request.form.get("youtube", "").strip()
        exibir_dados = request.form.get("exibir_dados", "0") == "1"
        
        try:
            with db._conexao() as conn:
                if db.usar_postgres:
                    cur = conn.cursor()
                    cur.execute("""
                        UPDATE socios SET 
                            nome = %s, nascimento = %s, sexo = %s, criatorio = %s,
                            cep = %s, endereco = %s, numero = %s, complemento = %s,
                            bairro = %s, cidade = %s, uf = %s, pais = %s,
                            ddi = %s, ddd = %s, celular = %s, whatsapp = %s,
                            email = %s, facebook = %s, instagram = %s, youtube = %s,
                            exibir_dados = %s
                        WHERE id = %s
                    """, (
                        nome, nascimento, sexo, criatorio,
                        cep, endereco, numero, complemento,
                        bairro, cidade, uf, pais,
                        ddi, ddd, celular, whatsapp,
                        email, facebook, instagram, youtube,
                        1 if exibir_dados else 0,
                        socio_id
                    ))
                else:
                    conn.execute("""
                        UPDATE socios SET 
                            nome = ?, nascimento = ?, sexo = ?, criatorio = ?,
                            cep = ?, endereco = ?, numero = ?, complemento = ?,
                            bairro = ?, cidade = ?, uf = ?, pais = ?,
                            ddi = ?, ddd = ?, celular = ?, whatsapp = ?,
                            email = ?, facebook = ?, instagram = ?, youtube = ?,
                            exibir_dados = ?
                        WHERE id = ?
                    """, (
                        nome, nascimento, sexo, criatorio,
                        cep, endereco, numero, complemento,
                        bairro, cidade, uf, pais,
                        ddi, ddd, celular, whatsapp,
                        email, facebook, instagram, youtube,
                        1 if exibir_dados else 0,
                        socio_id
                    ))
            
            session["socio_nome"] = nome
            flash("Perfil atualizado com sucesso!", "sucesso")
            return redirect(url_for("area_socio"))
        except Exception as e:
            flash(f"Erro ao atualizar: {str(e)}", "erro")
    
    return render_template("editar_perfil.html", socio=socio)


@app.route("/area-socio/transferir", methods=["GET", "POST"])
@login_obrigatorio
def transferir_passaro():
    socio_id = session["socio_id"]
    
    if request.method == "POST":
        passaro_id = request.form.get("passaro_id", type=int)
        cpf_destino = request.form.get("cpf_destino", "").strip()
        
        try:
            db.solicitar_transferencia(passaro_id, socio_id, cpf_destino)
            flash("Solicitação de transferência enviada!", "sucesso")
            return redirect(url_for("transferir_passaro"))
        except (regras.ErroValidacao, ValueError) as e:
            flash(str(e), "erro")
    
    passaros = db.listar_passaros_do_socio(socio_id)
    transferencias_pendentes = db.listar_transferencias_pendentes(socio_id)
    transferencias_enviadas = db.listar_transferencias_enviadas(socio_id)
    
    return render_template("transferir_passaro.html", 
                          passaros=passaros,
                          transferencias_pendentes=transferencias_pendentes,
                          transferencias_enviadas=transferencias_enviadas)


@app.route("/area-socio/transferencia/<int:transferencia_id>/aceitar", methods=["POST"])
@login_obrigatorio
def aceitar_transferencia(transferencia_id):
    socio_id = session["socio_id"]
    try:
        db.aceitar_transferencia(transferencia_id, socio_id)
        flash("Transferência aceita! O pássaro agora é seu.", "sucesso")
    except (regras.ErroValidacao, ValueError) as e:
        flash(str(e), "erro")
    return redirect(url_for("transferir_passaro"))


@app.route("/area-socio/transferencia/<int:transferencia_id>/recusar", methods=["POST"])
@login_obrigatorio
def recusar_transferencia(transferencia_id):
    socio_id = session["socio_id"]
    try:
        db.recusar_transferencia(transferencia_id, socio_id)
        flash("Transferência recusada.", "sucesso")
    except (regras.ErroValidacao, ValueError) as e:
        flash(str(e), "erro")
    return redirect(url_for("transferir_passaro"))


@app.route("/area-socio/etapa/<int:etapa_id>", methods=["GET", "POST"])
@login_obrigatorio
def inscrever_na_etapa(etapa_id):
    socio_id = session["socio_id"]
    etapa = db.obter_etapa(etapa_id)
    if etapa is None:
        flash("Etapa não encontrada.", "erro")
        return redirect(url_for("area_socio"))

    socio = db.obter_socio(socio_id)
    if etapa["clube_id"] != socio["clube_id"]:
        flash("Esta etapa não pertence ao seu clube.", "erro")
        return redirect(url_for("area_socio"))

    torneio = db.obter_torneio(etapa["torneio_id"]) if etapa["torneio_id"] else None

    if not etapa["inscricoes_abertas"] and not session.get("admin_id"):
        flash("Inscrições encerradas.", "erro")
        return redirect(url_for("area_socio"))

    total_inscritos = db.contar_inscricoes_na_etapa(etapa_id)
    if etapa.get("limite_inscricoes") is not None:
        if total_inscritos >= etapa["limite_inscricoes"]:
            flash(f"Limite de {etapa['limite_inscricoes']} inscrições atingido.", "erro")
            return redirect(url_for("area_socio"))

    if request.method == "POST":
        passaros_ids = request.form.getlist("passaros_ids")
        if not passaros_ids:
            flash("Selecione pelo menos um pássaro.", "erro")
            return redirect(url_for("inscrever_na_etapa", etapa_id=etapa_id))
        
        try:
            passaros_ids = [int(pid) for pid in passaros_ids]
            inscritos, erros = db.inscrever_multiplos_passaros(etapa_id, passaros_ids, socio_id)
            
            if inscritos:
                flash(f"{len(inscritos)} pássaro(s) inscrito(s)!", "sucesso")
            if erros:
                for erro in erros:
                    flash(erro, "erro")
        except (regras.ErroValidacao, ValueError) as e:
            flash(str(e), "erro")
        return redirect(url_for("area_socio"))

    passaros = db.listar_passaros_do_socio(socio_id)
    compativeis = []
    for p in passaros:
        try:
            categoria_passaro = regras.calcular_categoria(p["codigo_ave"])
            categoria_etapa = etapa["categoria"]
            
            if categoria_etapa == "MISTO":
                compativeis.append(p)
            elif categoria_passaro == categoria_etapa:
                compativeis.append(p)
        except regras.ErroValidacao:
            pass

    inscritos = db.listar_inscritos_na_etapa(etapa_id)
    ja_inscritos_ids = {insc["passaro_id"] for insc in inscritos}
    ja_inscritos_cpf = db.contar_inscricoes_do_cpf_na_etapa(etapa_id, socio["cpf"])

    return render_template(
        "inscrever_etapa.html",
        etapa=etapa,
        torneio=torneio,
        passaros=compativeis,
        inscritos=inscritos,
        ja_inscritos_ids=ja_inscritos_ids,
        ja_inscritos_cpf=ja_inscritos_cpf,
        limite_por_cpf=etapa["limite_por_cpf"],
        total_inscritos=total_inscritos
    )


@app.route("/area-socio/inscricao/<int:inscricao_id>/cancelar", methods=["POST"])
@login_obrigatorio
def cancelar_inscricao(inscricao_id):
    socio_id = session["socio_id"]
    try:
        db.cancelar_inscricao(inscricao_id, socio_id)
        flash("Inscrição cancelada com sucesso!", "sucesso")
    except (regras.ErroValidacao, ValueError) as e:
        flash(str(e), "erro")
    return redirect(url_for("area_socio"))


@app.route("/area-socio/pagamento/<int:inscricao_id>", methods=["GET", "POST"])
@login_obrigatorio
def enviar_comprovante(inscricao_id):
    socio_id = session["socio_id"]
    
    inscricoes = db.listar_inscricoes_do_socio(socio_id)
    inscricao = None
    for ins in inscricoes:
        if ins["inscricao_id"] == inscricao_id:
            inscricao = ins
            break
    
    if not inscricao:
        flash("Inscrição não encontrada.", "erro")
        return redirect(url_for("area_socio"))
    
    if request.method == "POST":
        comprovante = request.form.get("comprovante", "").strip()
        if not comprovante:
            flash("Por favor, informe o comprovante.", "erro")
            return render_template("enviar_comprovante.html", inscricao=inscricao)
        
        try:
            db.registrar_pagamento(inscricao_id, comprovante)
            flash("Comprovante enviado! Aguarde a confirmação do administrador.", "sucesso")
            return redirect(url_for("area_socio"))
        except ValueError as e:
            flash(str(e), "erro")
    
    return render_template("enviar_comprovante.html", inscricao=inscricao)


# ================================================================
# API - BUSCA CEP
# ================================================================
@app.route("/api/cep/<cep>")
def buscar_cep(cep):
    try:
        import requests
        response = requests.get(f"https://viacep.com.br/ws/{cep}/json/")
        if response.status_code == 200:
            return jsonify(response.json())
        return jsonify({"erro": "CEP não encontrado"}), 404
    except:
        return jsonify({"erro": "Erro ao buscar CEP"}), 500


# ================================================================
# VERIFICAR PAGAMENTOS PENDENTES
# ================================================================
def verificar_pagamentos():
    try:
        cancelados = db.verificar_pagamentos_pendentes()
        if cancelados > 0:
            logger.info(f"✅ {cancelados} inscrições canceladas por falta de pagamento.")
    except Exception as e:
        logger.error(f"❌ Erro ao verificar pagamentos: {e}")


# ================================================================
# INICIALIZAÇÃO
# ================================================================
if __name__ == "__main__":
    logger.info("🚀 Iniciando servidor Flask...")
    
    def verificar_periodicamente():
        while True:
            try:
                verificar_pagamentos()
            except Exception as e:
                logger.error(f"❌ Erro na thread: {e}")
            time.sleep(3600)
    
    thread = threading.Thread(target=verificar_periodicamente, daemon=True)
    thread.start()
    logger.info("✅ Thread de verificação iniciada")
    
    app.run(host="0.0.0.0", port=5000, debug=False)
