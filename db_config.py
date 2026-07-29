# -*- coding: utf-8 -*-
"""
CONFIGURACAO DO BANCO DE DADOS
================================
A DATABASE_URL deve vir SEMPRE de variavel de ambiente
(configurada no painel do Render, nunca escrita aqui no codigo).

Motivo: uma versao anterior deste arquivo tinha a senha do banco
de producao escrita em texto puro no codigo-fonte. Isso e uma falha
grave de seguranca (qualquer pessoa com acesso ao repositorio
consegue entrar no banco). Se esse arquivo antigo ja foi
publicado/commitado em algum lugar, TROQUE a senha do banco no
painel do Render assim que possivel.
"""

import os


def configurar_database():
    """
    Verifica se DATABASE_URL esta configurada via variavel de ambiente.
    Nao define nenhuma credencial no codigo -- isso e feito pelo Render
    (ver render.yaml, bloco `fromDatabase`) ou, localmente, por um
    arquivo .env que NAO deve ser commitado.
    """
    if os.environ.get("DATABASE_URL"):
        print("Usando DATABASE_URL definida no ambiente")
        return

    is_render = bool(os.environ.get("RENDER")) or "onrender.com" in os.environ.get("RENDER_EXTERNAL_URL", "")

    if is_render:
        print("ATENCAO: rodando no Render mas DATABASE_URL nao esta definida. "
              "Configure a variavel de ambiente no painel do Render "
              "(Settings -> Environment).")
    else:
        print("Executando localmente - usando SQLite")


configurar_database()
