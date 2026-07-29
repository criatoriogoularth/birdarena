# -*- coding: utf-8 -*-
"""
BANCO DE DADOS — Sistema Goularth de Torneios
=================================================
"""

import os
import sqlite3
import hashlib
import secrets
import datetime
import random
import base64
import re
from contextlib import contextmanager

import regras

CAMINHO_BANCO_PADRAO = "clube.db"

# Tenta importar psycopg2 para PostgreSQL
try:
    import psycopg2
    from psycopg2.extras import RealDictCursor
    PSYCOPG2_AVAILABLE = True
except ImportError:
    PSYCOPG2_AVAILABLE = False


def _hash_senha(senha, sal=None):
    if sal is None:
        sal = secrets.token_hex(16)
    hash_resultado = hashlib.pbkdf2_hmac(
        "sha256", senha.encode("utf-8"), sal.encode("utf-8"), 200_000
    )
    return f"{sal}${hash_resultado.hex()}"


def _verificar_senha(senha, hash_armazenado):
    try:
        sal, _ = hash_armazenado.split("$")
    except ValueError:
        return False
    return _hash_senha(senha, sal) == hash_armazenado


def formatar_data_br(data):
    """Converte data ISO (YYYY-MM-DD) para formato brasileiro (DD/MM/YYYY)"""
    if not data:
        return ""
    try:
        if isinstance(data, str) and len(data) >= 10:
            if data[4] == '-' and data[7] == '-':
                partes = data.split("-")
                if len(partes) == 3:
                    return f"{partes[2]}/{partes[1]}/{partes[0]}"
            if data[2] == '/' and data[5] == '/':
                return data
        if isinstance(data, datetime.datetime) or isinstance(data, datetime.date):
            return data.strftime("%d/%m/%Y")
        return data
    except:
        return data


class BancoClube:
    def __init__(self, caminho_banco=CAMINHO_BANCO_PADRAO):
        self.caminho_banco = caminho_banco
        
        # Verifica se deve usar PostgreSQL
        self.db_url = os.environ.get("DATABASE_URL")
        self.usar_postgres = self.db_url is not None and PSYCOPG2_AVAILABLE
        
        print(f"🔍 DATABASE_URL: {self.db_url[:50] if self.db_url else 'NÃO ENCONTRADA'}...")
        print(f"🔍 PSYCOPG2_AVAILABLE: {PSYCOPG2_AVAILABLE}")
        print(f"🔍 usar_postgres: {self.usar_postgres}")
        
        if self.usar_postgres:
            print("🐘 Tentando conectar ao PostgreSQL...")
            try:
                test_conn = psycopg2.connect(self.db_url, sslmode='require')
                test_conn.close()
                print("✅ Conexão PostgreSQL OK!")
            except Exception as e:
                print(f"❌ Erro ao conectar ao PostgreSQL: {e}")
                self.usar_postgres = False
                print("💾 Fallback para SQLite...")
            
            if self.usar_postgres:
                self._criar_tabelas_postgres()
                self._criar_admin_inicial_postgres()
                self._adicionar_colunas_faltantes_postgres()
            else:
                print("💾 Usando SQLite...")
                self._criar_tabelas_sqlite()
                self._criar_admin_inicial_sqlite()
                self._migrar_banco_sqlite()
        else:
            print("💾 Usando SQLite...")
            self._criar_tabelas_sqlite()
            self._criar_admin_inicial_sqlite()
            self._migrar_banco_sqlite()

    @contextmanager
    def _conexao(self):
        if self.usar_postgres:
            try:
                conn = psycopg2.connect(self.db_url, sslmode='require')
                try:
                    yield conn
                    conn.commit()
                finally:
                    conn.close()
            except Exception as e:
                print(f"❌ Erro PostgreSQL com SSL: {e}")
                try:
                    conn = psycopg2.connect(self.db_url)
                    try:
                        yield conn
                        conn.commit()
                    finally:
                        conn.close()
                except Exception as e2:
                    print(f"❌ Erro PostgreSQL sem SSL: {e2}")
                    print("💾 Fallback para SQLite...")
                    conn = sqlite3.connect(self.caminho_banco)
                    conn.row_factory = sqlite3.Row
                    conn.execute("PRAGMA foreign_keys = ON")
                    try:
                        yield conn
                        conn.commit()
                    finally:
                        conn.close()
        else:
            conn = sqlite3.connect(self.caminho_banco)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys = ON")
            try:
                yield conn
                conn.commit()
            finally:
                conn.close()

    def _criar_tabelas_postgres(self):
        """Cria tabelas no PostgreSQL."""
        with self._conexao() as conn:
            cur = conn.cursor()

            # Tabela clubes
            cur.execute("""
                CREATE TABLE IF NOT EXISTS clubes (
                    id SERIAL PRIMARY KEY,
                    nome TEXT NOT NULL,
                    sigla TEXT NOT NULL UNIQUE,
                    status TEXT NOT NULL DEFAULT 'teste',
                    valor_mensal REAL,
                    observacoes TEXT,
                    criado_em TEXT NOT NULL
                )
            """)

            # Tabela socios
            cur.execute("""
                CREATE TABLE IF NOT EXISTS socios (
                    id SERIAL PRIMARY KEY,
                    nome TEXT NOT NULL,
                    cpf TEXT NOT NULL UNIQUE,
                    nascimento TEXT,
                    sexo TEXT,
                    criatorio TEXT,
                    sigla_clube TEXT NOT NULL,
                    numero_socio TEXT NOT NULL,
                    codigo_socio TEXT NOT NULL UNIQUE,
                    cep TEXT,
                    endereco TEXT,
                    numero TEXT,
                    complemento TEXT,
                    bairro TEXT,
                    cidade TEXT,
                    uf TEXT,
                    pais TEXT,
                    ddi TEXT,
                    ddd TEXT,
                    celular TEXT,
                    whatsapp TEXT,
                    email TEXT,
                    facebook TEXT,
                    instagram TEXT,
                    youtube TEXT,
                    exibir_dados INTEGER DEFAULT 0,
                    aprovado INTEGER DEFAULT 0,
                    senha_hash TEXT NOT NULL,
                    criado_em TEXT NOT NULL
                )
            """)
            
            # Tabela passaros
            cur.execute("""
                CREATE TABLE IF NOT EXISTS passaros (
                    id SERIAL PRIMARY KEY,
                    socio_id INTEGER NOT NULL REFERENCES socios(id) ON DELETE CASCADE,
                    nome TEXT NOT NULL,
                    sigla_criador TEXT NOT NULL,
                    numero_criador TEXT NOT NULL,
                    numero_anilha TEXT NOT NULL,
                    ano_anilha TEXT NOT NULL,
                    codigo_ave TEXT NOT NULL UNIQUE,
                    criado_em TEXT NOT NULL
                )
            """)
            
            # Tabela passaros_edicoes
            cur.execute("""
                CREATE TABLE IF NOT EXISTS passaros_edicoes (
                    id SERIAL PRIMARY KEY,
                    passaro_id INTEGER NOT NULL REFERENCES passaros(id) ON DELETE CASCADE,
                    socio_id INTEGER NOT NULL REFERENCES socios(id) ON DELETE CASCADE,
                    nome TEXT NOT NULL,
                    sigla_criador TEXT NOT NULL,
                    numero_criador TEXT NOT NULL,
                    numero_anilha TEXT NOT NULL,
                    ano_anilha TEXT NOT NULL,
                    status TEXT DEFAULT 'pendente',
                    criado_em TEXT NOT NULL
                )
            """)
            
            # Tabela torneios
            cur.execute("""
                CREATE TABLE IF NOT EXISTS torneios (
                    id SERIAL PRIMARY KEY,
                    nome TEXT NOT NULL,
                    endereco TEXT,
                    mapa_url TEXT,
                    finalizado INTEGER DEFAULT 0,
                    criado_em TEXT NOT NULL
                )
            """)
            
            # Tabela etapas
            cur.execute("""
                CREATE TABLE IF NOT EXISTS etapas (
                    id SERIAL PRIMARY KEY,
                    torneio_id INTEGER REFERENCES torneios(id) ON DELETE CASCADE,
                    nome TEXT NOT NULL,
                    modalidade TEXT NOT NULL,
                    categoria TEXT NOT NULL,
                    data_etapa TEXT NOT NULL,
                    prazo_inscricao TEXT,
                    limite_por_cpf INTEGER,
                    limite_inscricoes INTEGER,
                    inscricoes_abertas INTEGER DEFAULT 1,
                    ordem_sorteada INTEGER DEFAULT 0,
                    info_pagamento TEXT,
                    prazo_pagamento TEXT,
                    finalizada INTEGER DEFAULT 0,
                    criado_em TEXT NOT NULL
                )
            """)
            
            # Tabela inscricoes
            cur.execute("""
                CREATE TABLE IF NOT EXISTS inscricoes (
                    id SERIAL PRIMARY KEY,
                    etapa_id INTEGER NOT NULL REFERENCES etapas(id) ON DELETE CASCADE,
                    passaro_id INTEGER NOT NULL REFERENCES passaros(id) ON DELETE CASCADE,
                    ordem INTEGER,
                    liberada_manual INTEGER DEFAULT 0,
                    pagamento_confirmado INTEGER DEFAULT 0,
                    criado_em TEXT NOT NULL,
                    UNIQUE (etapa_id, passaro_id)
                )
            """)
            
            # Tabela resultados
            cur.execute("""
                CREATE TABLE IF NOT EXISTS resultados (
                    id SERIAL PRIMARY KEY,
                    inscricao_id INTEGER NOT NULL REFERENCES inscricoes(id) ON DELETE CASCADE,
                    nota1 REAL,
                    nota2 REAL,
                    nota3 REAL,
                    nota4 REAL,
                    nota5 REAL,
                    media REAL,
                    classificacao INTEGER,
                    criado_em TEXT NOT NULL,
                    UNIQUE (inscricao_id)
                )
            """)
            
            # Tabela ranking_geral
            cur.execute("""
                CREATE TABLE IF NOT EXISTS ranking_geral (
                    id SERIAL PRIMARY KEY,
                    socio_id INTEGER NOT NULL REFERENCES socios(id) ON DELETE CASCADE,
                    passaro_id INTEGER NOT NULL REFERENCES passaros(id) ON DELETE CASCADE,
                    etapa_id INTEGER NOT NULL REFERENCES etapas(id) ON DELETE CASCADE,
                    pontos INTEGER DEFAULT 0,
                    classificacao INTEGER,
                    criado_em TEXT NOT NULL,
                    UNIQUE (socio_id, passaro_id, etapa_id)
                )
            """)
            
            # Tabela pagamentos
            cur.execute("""
                CREATE TABLE IF NOT EXISTS pagamentos (
                    id SERIAL PRIMARY KEY,
                    inscricao_id INTEGER NOT NULL REFERENCES inscricoes(id) ON DELETE CASCADE,
                    comprovante TEXT,
                    status TEXT DEFAULT 'pendente',
                    data_pagamento TEXT,
                    criado_em TEXT NOT NULL
                )
            """)
            
            # Tabela admin
            cur.execute("""
                CREATE TABLE IF NOT EXISTS admin (
                    id SERIAL PRIMARY KEY,
                    nome TEXT NOT NULL,
                    email TEXT NOT NULL UNIQUE,
                    senha_hash TEXT NOT NULL,
                    nivel INTEGER DEFAULT 2,
                    criado_em TEXT NOT NULL
                )
            """)
            
            # Tabela resultados_importados
            cur.execute("""
                CREATE TABLE IF NOT EXISTS resultados_importados (
                    id SERIAL PRIMARY KEY,
                    torneio_id INTEGER REFERENCES torneios(id) ON DELETE CASCADE,
                    torneio_nome TEXT NOT NULL,
                    categoria TEXT NOT NULL,
                    data_etapa TEXT NOT NULL,
                    posicao INTEGER NOT NULL,
                    passaro_nome TEXT NOT NULL,
                    anilha TEXT NOT NULL,
                    proprietario TEXT NOT NULL,
                    tempo_eliminatoria TEXT,
                    tempo TEXT,
                    pontos INTEGER DEFAULT 0,
                    criado_em TEXT NOT NULL
                )
            """)
            
            # Tabela transferencias
            cur.execute("""
                CREATE TABLE IF NOT EXISTS transferencias (
                    id SERIAL PRIMARY KEY,
                    passaro_id INTEGER NOT NULL REFERENCES passaros(id) ON DELETE CASCADE,
                    socio_origem_id INTEGER NOT NULL REFERENCES socios(id) ON DELETE CASCADE,
                    socio_destino_id INTEGER NOT NULL REFERENCES socios(id) ON DELETE CASCADE,
                    cpf_destino TEXT NOT NULL,
                    status TEXT DEFAULT 'pendente',
                    criado_em TEXT NOT NULL
                )
            """)
            
            # Tabela avisos
            cur.execute("""
                CREATE TABLE IF NOT EXISTS avisos (
                    id SERIAL PRIMARY KEY,
                    titulo TEXT NOT NULL,
                    mensagem TEXT NOT NULL,
                    imagem_url TEXT,
                    criado_em TEXT NOT NULL,
                    criado_por INTEGER REFERENCES admin(id),
                    ativo INTEGER DEFAULT 1
                )
            """)
            
            # Tabela avisos_lidos
            cur.execute("""
                CREATE TABLE IF NOT EXISTS avisos_lidos (
                    id SERIAL PRIMARY KEY,
                    aviso_id INTEGER REFERENCES avisos(id) ON DELETE CASCADE,
                    socio_id INTEGER REFERENCES socios(id) ON DELETE CASCADE,
                    lido_em TEXT NOT NULL,
                    UNIQUE (aviso_id, socio_id)
                )
            """)

            # Tabela patrocinadores (gerenciada pelo admin geral, exibida no site todo)
            cur.execute("""
                CREATE TABLE IF NOT EXISTS patrocinadores (
                    id SERIAL PRIMARY KEY,
                    nome TEXT NOT NULL,
                    imagem_url TEXT,
                    link_url TEXT,
                    descricao TEXT,
                    ativo INTEGER DEFAULT 1,
                    ordem INTEGER DEFAULT 0,
                    criado_em TEXT NOT NULL
                )
            """)
            
            print("✅ Tabelas PostgreSQL verificadas/criadas")

    def _criar_admin_inicial_postgres(self):
        """Cria admin inicial no PostgreSQL."""
        with self._conexao() as conn:
            cur = conn.cursor(cursor_factory=RealDictCursor)
            cur.execute("SELECT id FROM admin LIMIT 1")
            existe = cur.fetchone()
            if not existe:
                senha_hash = _hash_senha("admin123")
                cur.execute("""
                    INSERT INTO admin (nome, email, senha_hash, nivel, criado_em) 
                    VALUES (%s, %s, %s, %s, %s)
                """, ("Administrador", "admin@clube.com", senha_hash, 1, datetime.datetime.now().isoformat()))
                print("✅ Admin inicial criado no PostgreSQL")

    def _adicionar_colunas_faltantes_postgres(self):
        """Adiciona colunas faltantes no PostgreSQL."""
        with self._conexao() as conn:
            cur = conn.cursor()
            
            # Verifica colunas da tabela socios
            cur.execute("""
                SELECT column_name 
                FROM information_schema.columns 
                WHERE table_name = 'socios' AND column_name = 'aprovado'
            """)
            if not cur.fetchone():
                cur.execute("ALTER TABLE socios ADD COLUMN aprovado INTEGER DEFAULT 0")
                print("✅ Coluna 'aprovado' adicionada no PostgreSQL")
            
            cur.execute("""
                SELECT column_name 
                FROM information_schema.columns 
                WHERE table_name = 'socios' AND column_name = 'criatorio'
            """)
            if not cur.fetchone():
                cur.execute("ALTER TABLE socios ADD COLUMN criatorio TEXT")
                print("✅ Coluna 'criatorio' adicionada no PostgreSQL")
            
            cur.execute("""
                SELECT column_name 
                FROM information_schema.columns 
                WHERE table_name = 'socios' AND column_name = 'youtube'
            """)
            if not cur.fetchone():
                cur.execute("ALTER TABLE socios ADD COLUMN youtube TEXT")
                print("✅ Coluna 'youtube' adicionada no PostgreSQL")
            
            cur.execute("""
                SELECT column_name 
                FROM information_schema.columns 
                WHERE table_name = 'socios' AND column_name = 'facebook'
            """)
            if not cur.fetchone():
                cur.execute("ALTER TABLE socios ADD COLUMN facebook TEXT")
                print("✅ Coluna 'facebook' adicionada no PostgreSQL")
            
            cur.execute("""
                SELECT column_name 
                FROM information_schema.columns 
                WHERE table_name = 'socios' AND column_name = 'instagram'
            """)
            if not cur.fetchone():
                cur.execute("ALTER TABLE socios ADD COLUMN instagram TEXT")
                print("✅ Coluna 'instagram' adicionada no PostgreSQL")

            # Verifica colunas da tabela passaros
            cur.execute("""
                SELECT column_name 
                FROM information_schema.columns 
                WHERE table_name = 'passaros' AND column_name = 'numero_criador'
            """)
            if not cur.fetchone():
                cur.execute("ALTER TABLE passaros ADD COLUMN numero_criador TEXT")
                print("✅ Coluna 'numero_criador' adicionada em passaros no PostgreSQL")
            
            # Verifica colunas da tabela passaros_edicoes
            cur.execute("""
                SELECT column_name 
                FROM information_schema.columns 
                WHERE table_name = 'passaros_edicoes' AND column_name = 'numero_criador'
            """)
            if not cur.fetchone():
                cur.execute("ALTER TABLE passaros_edicoes ADD COLUMN numero_criador TEXT")
                print("✅ Coluna 'numero_criador' adicionada em passaros_edicoes no PostgreSQL")
            
            # Verifica colunas da tabela etapas
            cur.execute("""
                SELECT column_name 
                FROM information_schema.columns 
                WHERE table_name = 'etapas' AND column_name = 'finalizada'
            """)
            if not cur.fetchone():
                cur.execute("ALTER TABLE etapas ADD COLUMN finalizada INTEGER DEFAULT 0")
                print("✅ Coluna 'finalizada' adicionada em etapas no PostgreSQL")
            
            # Verifica colunas da tabela resultados_importados
            cur.execute("""
                SELECT column_name 
                FROM information_schema.columns 
                WHERE table_name = 'resultados_importados' AND column_name = 'tempo_eliminatoria'
            """)
            if not cur.fetchone():
                cur.execute("ALTER TABLE resultados_importados ADD COLUMN tempo_eliminatoria TEXT")
                print("✅ Coluna 'tempo_eliminatoria' adicionada em resultados_importados no PostgreSQL")
            
            cur.execute("""
                SELECT column_name 
                FROM information_schema.columns 
                WHERE table_name = 'resultados_importados' AND column_name = 'torneio_id'
            """)
            if not cur.fetchone():
                cur.execute("ALTER TABLE resultados_importados ADD COLUMN torneio_id INTEGER REFERENCES torneios(id)")
                print("✅ Coluna 'torneio_id' adicionada em resultados_importados no PostgreSQL")
                
                # Tenta preencher torneio_id baseado no nome
                cur.execute("""
                    UPDATE resultados_importados ri
                    SET torneio_id = t.id
                    FROM torneios t
                    WHERE ri.torneio_nome = t.nome AND ri.torneio_id IS NULL
                """)
                print("✅ Torneio_id preenchido baseado no nome")
            
            # Verifica coluna finalizado na tabela torneios
            cur.execute("""
                SELECT column_name 
                FROM information_schema.columns 
                WHERE table_name = 'torneios' AND column_name = 'finalizado'
            """)
            if not cur.fetchone():
                cur.execute("ALTER TABLE torneios ADD COLUMN finalizado INTEGER DEFAULT 0")
                print("✅ Coluna 'finalizado' adicionada em torneios no PostgreSQL")

            # ============================================================
            # MULTICLUBE — adiciona clube_id nas tabelas relevantes
            # ============================================================
            def _add_col_pg(tabela, coluna, tipo):
                cur.execute("""
                    SELECT column_name FROM information_schema.columns
                    WHERE table_name = %s AND column_name = %s
                """, (tabela, coluna))
                if not cur.fetchone():
                    cur.execute(f"ALTER TABLE {tabela} ADD COLUMN {coluna} {tipo}")
                    print(f"✅ Coluna '{coluna}' adicionada em {tabela} no PostgreSQL")
                    return True
                return False

            _add_col_pg("socios", "clube_id", "INTEGER REFERENCES clubes(id)")
            _add_col_pg("torneios", "clube_id", "INTEGER REFERENCES clubes(id)")
            _add_col_pg("etapas", "clube_id", "INTEGER REFERENCES clubes(id)")
            _add_col_pg("admin", "clube_id", "INTEGER REFERENCES clubes(id)")
            _add_col_pg("avisos", "clube_id", "INTEGER REFERENCES clubes(id)")
            _add_col_pg("resultados_importados", "clube_id", "INTEGER REFERENCES clubes(id)")

            self._migrar_dados_legado_para_clube(cur, postgres=True)

    def _migrar_dados_legado_para_clube(self, cur, postgres):
        """
        Migração ÚNICA: se o sistema já tinha dados de um clube único
        (versão anterior ao BirdsArena multiclube), cria o registro desse
        clube em `clubes` e vincula todos os dados antigos (sócios,
        torneios, etapas, avisos, resultados, admin) a ele. Também garante
        que a conta de admin geral do sistema (birdsarena2026@gmail.com)
        exista. Roda toda vez, mas só faz algo se ainda houver dados
        órfãos (clube_id NULL) — é seguro rodar em todo boot.
        """
        p = "%s" if postgres else "?"

        cur.execute(f"SELECT COUNT(*) AS c FROM socios WHERE clube_id IS NULL")
        socios_orfaos = cur.fetchone()["c"]
        cur.execute(f"SELECT COUNT(*) AS c FROM admin WHERE clube_id IS NULL AND email != {p}", ("birdsarena2026@gmail.com",))
        admins_orfaos = cur.fetchone()["c"]

        if socios_orfaos == 0 and admins_orfaos == 0:
            self._garantir_admin_geral(cur, postgres)
            return

        cur.execute(
            f"SELECT sigla_clube FROM socios WHERE sigla_clube IS NOT NULL AND sigla_clube != '' LIMIT 1"
        )
        row = cur.fetchone()
        sigla_legado = (row["sigla_clube"] if row else None) or "CLUBE1"
        sigla_legado = sigla_legado[:20]

        cur.execute(f"SELECT id FROM clubes WHERE sigla = {p}", (sigla_legado,))
        row = cur.fetchone()
        if row:
            clube_id = row["id"]
        else:
            agora = datetime.datetime.now().isoformat()
            cur.execute(
                f"INSERT INTO clubes (nome, sigla, status, criado_em) VALUES ({p}, {p}, {p}, {p})",
                (f"Clube {sigla_legado}", sigla_legado, "ativo", agora)
            )
            cur.execute(f"SELECT id FROM clubes WHERE sigla = {p}", (sigla_legado,))
            clube_id = cur.fetchone()["id"]
            print(f"✅ Clube legado criado: {sigla_legado} (id={clube_id})")

        cur.execute(f"UPDATE socios SET clube_id = {p} WHERE clube_id IS NULL", (clube_id,))
        cur.execute(f"UPDATE torneios SET clube_id = {p} WHERE clube_id IS NULL", (clube_id,))
        cur.execute(f"UPDATE etapas SET clube_id = {p} WHERE clube_id IS NULL", (clube_id,))
        cur.execute(f"UPDATE avisos SET clube_id = {p} WHERE clube_id IS NULL", (clube_id,))
        cur.execute(f"UPDATE resultados_importados SET clube_id = {p} WHERE clube_id IS NULL", (clube_id,))
        cur.execute(
            f"UPDATE admin SET clube_id = {p} WHERE clube_id IS NULL AND email != {p}",
            (clube_id, "birdsarena2026@gmail.com")
        )
        print(f"✅ Dados legados vinculados ao clube id={clube_id}")

        self._garantir_admin_geral(cur, postgres)

    def _garantir_admin_geral(self, cur, postgres):
        """Cria a conta de admin geral do sistema (nível 0, clube_id NULL) se ainda não existir."""
        p = "%s" if postgres else "?"
        cur.execute(f"SELECT id FROM admin WHERE email = {p}", ("birdsarena2026@gmail.com",))
        if cur.fetchone():
            return
        agora = datetime.datetime.now().isoformat()
        senha_hash = _hash_senha("trocaresta123")
        cur.execute(
            f"INSERT INTO admin (nome, email, senha_hash, nivel, clube_id, criado_em) "
            f"VALUES ({p}, {p}, {p}, {p}, NULL, {p})",
            ("Admin Geral BirdsArena", "birdsarena2026@gmail.com", senha_hash, 0, agora)
        )
        print("✅ Admin geral criado: birdsarena2026@gmail.com / trocaresta123 (TROQUE a senha no primeiro acesso)")

    def _criar_tabelas_sqlite(self):
        """Cria tabelas no SQLite."""
        with self._conexao() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS clubes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    nome TEXT NOT NULL,
                    sigla TEXT NOT NULL UNIQUE,
                    status TEXT NOT NULL DEFAULT 'teste',
                    valor_mensal REAL,
                    observacoes TEXT,
                    criado_em TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS socios (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    nome TEXT NOT NULL,
                    cpf TEXT NOT NULL UNIQUE,
                    nascimento TEXT,
                    sexo TEXT,
                    criatorio TEXT,
                    sigla_clube TEXT NOT NULL,
                    numero_socio TEXT NOT NULL,
                    codigo_socio TEXT NOT NULL UNIQUE,
                    cep TEXT,
                    endereco TEXT,
                    numero TEXT,
                    complemento TEXT,
                    bairro TEXT,
                    cidade TEXT,
                    uf TEXT,
                    pais TEXT,
                    ddi TEXT,
                    ddd TEXT,
                    celular TEXT,
                    whatsapp TEXT,
                    email TEXT,
                    facebook TEXT,
                    instagram TEXT,
                    youtube TEXT,
                    exibir_dados INTEGER DEFAULT 0,
                    aprovado INTEGER DEFAULT 0,
                    senha_hash TEXT NOT NULL,
                    criado_em TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS passaros (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    socio_id INTEGER NOT NULL,
                    nome TEXT NOT NULL,
                    sigla_criador TEXT NOT NULL,
                    numero_criador TEXT NOT NULL,
                    numero_anilha TEXT NOT NULL,
                    ano_anilha TEXT NOT NULL,
                    codigo_ave TEXT NOT NULL UNIQUE,
                    criado_em TEXT NOT NULL,
                    FOREIGN KEY (socio_id) REFERENCES socios(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS passaros_edicoes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    passaro_id INTEGER NOT NULL,
                    socio_id INTEGER NOT NULL,
                    nome TEXT NOT NULL,
                    sigla_criador TEXT NOT NULL,
                    numero_criador TEXT NOT NULL,
                    numero_anilha TEXT NOT NULL,
                    ano_anilha TEXT NOT NULL,
                    status TEXT DEFAULT 'pendente',
                    criado_em TEXT NOT NULL,
                    FOREIGN KEY (passaro_id) REFERENCES passaros(id) ON DELETE CASCADE,
                    FOREIGN KEY (socio_id) REFERENCES socios(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS torneios (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    nome TEXT NOT NULL,
                    endereco TEXT,
                    mapa_url TEXT,
                    finalizado INTEGER DEFAULT 0,
                    criado_em TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS etapas (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    torneio_id INTEGER,
                    nome TEXT NOT NULL,
                    modalidade TEXT NOT NULL,
                    categoria TEXT NOT NULL,
                    data_etapa TEXT NOT NULL,
                    prazo_inscricao TEXT,
                    limite_por_cpf INTEGER,
                    limite_inscricoes INTEGER,
                    inscricoes_abertas INTEGER DEFAULT 1,
                    ordem_sorteada INTEGER DEFAULT 0,
                    info_pagamento TEXT,
                    prazo_pagamento TEXT,
                    finalizada INTEGER DEFAULT 0,
                    criado_em TEXT NOT NULL,
                    FOREIGN KEY (torneio_id) REFERENCES torneios(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS inscricoes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    etapa_id INTEGER NOT NULL,
                    passaro_id INTEGER NOT NULL,
                    ordem INTEGER,
                    liberada_manual INTEGER DEFAULT 0,
                    pagamento_confirmado INTEGER DEFAULT 0,
                    criado_em TEXT NOT NULL,
                    FOREIGN KEY (etapa_id) REFERENCES etapas(id) ON DELETE CASCADE,
                    FOREIGN KEY (passaro_id) REFERENCES passaros(id) ON DELETE CASCADE,
                    UNIQUE (etapa_id, passaro_id)
                );

                CREATE TABLE IF NOT EXISTS resultados (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    inscricao_id INTEGER NOT NULL,
                    nota1 REAL,
                    nota2 REAL,
                    nota3 REAL,
                    nota4 REAL,
                    nota5 REAL,
                    media REAL,
                    classificacao INTEGER,
                    criado_em TEXT NOT NULL,
                    FOREIGN KEY (inscricao_id) REFERENCES inscricoes(id) ON DELETE CASCADE,
                    UNIQUE (inscricao_id)
                );

                CREATE TABLE IF NOT EXISTS ranking_geral (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    socio_id INTEGER NOT NULL,
                    passaro_id INTEGER NOT NULL,
                    etapa_id INTEGER NOT NULL,
                    pontos INTEGER DEFAULT 0,
                    classificacao INTEGER,
                    criado_em TEXT NOT NULL,
                    FOREIGN KEY (socio_id) REFERENCES socios(id) ON DELETE CASCADE,
                    FOREIGN KEY (passaro_id) REFERENCES passaros(id) ON DELETE CASCADE,
                    FOREIGN KEY (etapa_id) REFERENCES etapas(id) ON DELETE CASCADE,
                    UNIQUE (socio_id, passaro_id, etapa_id)
                );

                CREATE TABLE IF NOT EXISTS pagamentos (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    inscricao_id INTEGER NOT NULL,
                    comprovante TEXT,
                    status TEXT DEFAULT 'pendente',
                    data_pagamento TEXT,
                    criado_em TEXT NOT NULL,
                    FOREIGN KEY (inscricao_id) REFERENCES inscricoes(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS admin (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    nome TEXT NOT NULL,
                    email TEXT NOT NULL UNIQUE,
                    senha_hash TEXT NOT NULL,
                    nivel INTEGER DEFAULT 2,
                    criado_em TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS resultados_importados (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    torneio_id INTEGER,
                    torneio_nome TEXT NOT NULL,
                    categoria TEXT NOT NULL,
                    data_etapa TEXT NOT NULL,
                    posicao INTEGER NOT NULL,
                    passaro_nome TEXT NOT NULL,
                    anilha TEXT NOT NULL,
                    proprietario TEXT NOT NULL,
                    tempo_eliminatoria TEXT,
                    tempo TEXT,
                    pontos INTEGER DEFAULT 0,
                    criado_em TEXT NOT NULL,
                    FOREIGN KEY (torneio_id) REFERENCES torneios(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS transferencias (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    passaro_id INTEGER NOT NULL,
                    socio_origem_id INTEGER NOT NULL,
                    socio_destino_id INTEGER NOT NULL,
                    cpf_destino TEXT NOT NULL,
                    status TEXT DEFAULT 'pendente',
                    criado_em TEXT NOT NULL,
                    FOREIGN KEY (passaro_id) REFERENCES passaros(id) ON DELETE CASCADE,
                    FOREIGN KEY (socio_origem_id) REFERENCES socios(id) ON DELETE CASCADE,
                    FOREIGN KEY (socio_destino_id) REFERENCES socios(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS avisos (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    titulo TEXT NOT NULL,
                    mensagem TEXT NOT NULL,
                    imagem_url TEXT,
                    criado_em TEXT NOT NULL,
                    criado_por INTEGER,
                    ativo INTEGER DEFAULT 1,
                    FOREIGN KEY (criado_por) REFERENCES admin(id)
                );

                CREATE TABLE IF NOT EXISTS avisos_lidos (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    aviso_id INTEGER NOT NULL,
                    socio_id INTEGER NOT NULL,
                    lido_em TEXT NOT NULL,
                    FOREIGN KEY (aviso_id) REFERENCES avisos(id) ON DELETE CASCADE,
                    FOREIGN KEY (socio_id) REFERENCES socios(id) ON DELETE CASCADE,
                    UNIQUE (aviso_id, socio_id)
                );

                CREATE TABLE IF NOT EXISTS patrocinadores (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    nome TEXT NOT NULL,
                    imagem_url TEXT,
                    link_url TEXT,
                    descricao TEXT,
                    ativo INTEGER DEFAULT 1,
                    ordem INTEGER DEFAULT 0,
                    criado_em TEXT NOT NULL
                );
            """)
            
            # Adiciona colunas faltantes no SQLite
            try:
                colunas = conn.execute("PRAGMA table_info(passaros)").fetchall()
                colunas_existentes = [c["name"] for c in colunas]
                if "numero_criador" not in colunas_existentes:
                    conn.execute("ALTER TABLE passaros ADD COLUMN numero_criador TEXT")
                    print("✅ Coluna 'numero_criador' adicionada no SQLite")
                
                colunas_edicoes = conn.execute("PRAGMA table_info(passaros_edicoes)").fetchall()
                colunas_edicoes_existentes = [c["name"] for c in colunas_edicoes]
                if "numero_criador" not in colunas_edicoes_existentes:
                    conn.execute("ALTER TABLE passaros_edicoes ADD COLUMN numero_criador TEXT")
                    print("✅ Coluna 'numero_criador' adicionada em passaros_edicoes no SQLite")
                
                colunas_etapas = conn.execute("PRAGMA table_info(etapas)").fetchall()
                colunas_etapas_existentes = [c["name"] for c in colunas_etapas]
                if "finalizada" not in colunas_etapas_existentes:
                    conn.execute("ALTER TABLE etapas ADD COLUMN finalizada INTEGER DEFAULT 0")
                    print("✅ Coluna 'finalizada' adicionada em etapas no SQLite")
                
                colunas_resultados = conn.execute("PRAGMA table_info(resultados_importados)").fetchall()
                colunas_resultados_existentes = [c["name"] for c in colunas_resultados]
                if "tempo_eliminatoria" not in colunas_resultados_existentes:
                    conn.execute("ALTER TABLE resultados_importados ADD COLUMN tempo_eliminatoria TEXT")
                    print("✅ Coluna 'tempo_eliminatoria' adicionada em resultados_importados no SQLite")
                
                if "torneio_id" not in colunas_resultados_existentes:
                    conn.execute("ALTER TABLE resultados_importados ADD COLUMN torneio_id INTEGER REFERENCES torneios(id)")
                    print("✅ Coluna 'torneio_id' adicionada em resultados_importados no SQLite")
                    
                    # Tenta preencher torneio_id baseado no nome
                    conn.execute("""
                        UPDATE resultados_importados 
                        SET torneio_id = (SELECT id FROM torneios WHERE nome = resultados_importados.torneio_nome LIMIT 1)
                    """)
                    print("✅ Torneio_id preenchido baseado no nome")
                
                colunas_torneios = conn.execute("PRAGMA table_info(torneios)").fetchall()
                colunas_torneios_existentes = [c["name"] for c in colunas_torneios]
                if "finalizado" not in colunas_torneios_existentes:
                    conn.execute("ALTER TABLE torneios ADD COLUMN finalizado INTEGER DEFAULT 0")
                    print("✅ Coluna 'finalizado' adicionada em torneios no SQLite")
                    
            except Exception as e:
                print(f"⚠️ Erro ao adicionar colunas no SQLite: {e}")
            
            print("✅ Tabelas SQLite verificadas/criadas")

    def _criar_admin_inicial_sqlite(self):
        """Cria admin inicial no SQLite."""
        with self._conexao() as conn:
            existe = conn.execute("SELECT id FROM admin LIMIT 1").fetchone()
            if not existe:
                senha_hash = _hash_senha("admin123")
                conn.execute(
                    "INSERT INTO admin (nome, email, senha_hash, nivel, criado_em) VALUES (?, ?, ?, ?, ?)",
                    ("Administrador", "admin@clube.com", senha_hash, 1, datetime.datetime.now().isoformat())
                )
                print("✅ Admin inicial criado no SQLite")

    def _migrar_banco_sqlite(self):
        """Migração para SQLite - adiciona colunas faltantes."""
        try:
            with self._conexao() as conn:
                # Colunas da tabela socios
                colunas = conn.execute("PRAGMA table_info(socios)").fetchall()
                colunas_existentes = [c["name"] for c in colunas]
                
                if "criatorio" not in colunas_existentes:
                    conn.execute("ALTER TABLE socios ADD COLUMN criatorio TEXT")
                    print("✅ Coluna 'criatorio' adicionada")
                if "youtube" not in colunas_existentes:
                    conn.execute("ALTER TABLE socios ADD COLUMN youtube TEXT")
                    print("✅ Coluna 'youtube' adicionada")
                if "facebook" not in colunas_existentes:
                    conn.execute("ALTER TABLE socios ADD COLUMN facebook TEXT")
                    print("✅ Coluna 'facebook' adicionada")
                if "instagram" not in colunas_existentes:
                    conn.execute("ALTER TABLE socios ADD COLUMN instagram TEXT")
                    print("✅ Coluna 'instagram' adicionada")
                if "aprovado" not in colunas_existentes:
                    conn.execute("ALTER TABLE socios ADD COLUMN aprovado INTEGER DEFAULT 0")
                    print("✅ Coluna 'aprovado' adicionada")
                
                # Colunas da tabela passaros
                colunas_passaros = conn.execute("PRAGMA table_info(passaros)").fetchall()
                colunas_passaros_existentes = [c["name"] for c in colunas_passaros]
                if "numero_criador" not in colunas_passaros_existentes:
                    conn.execute("ALTER TABLE passaros ADD COLUMN numero_criador TEXT")
                    print("✅ Coluna 'numero_criador' adicionada no SQLite")
                
                # Colunas da tabela passaros_edicoes
                colunas_edicoes = conn.execute("PRAGMA table_info(passaros_edicoes)").fetchall()
                colunas_edicoes_existentes = [c["name"] for c in colunas_edicoes]
                if "numero_criador" not in colunas_edicoes_existentes:
                    conn.execute("ALTER TABLE passaros_edicoes ADD COLUMN numero_criador TEXT")
                    print("✅ Coluna 'numero_criador' adicionada em passaros_edicoes no SQLite")
                
                # Colunas da tabela etapas
                colunas_etapas = conn.execute("PRAGMA table_info(etapas)").fetchall()
                colunas_etapas_existentes = [c["name"] for c in colunas_etapas]
                if "finalizada" not in colunas_etapas_existentes:
                    conn.execute("ALTER TABLE etapas ADD COLUMN finalizada INTEGER DEFAULT 0")
                    print("✅ Coluna 'finalizada' adicionada em etapas no SQLite")
                
                # Colunas da tabela resultados_importados
                colunas_resultados = conn.execute("PRAGMA table_info(resultados_importados)").fetchall()
                colunas_resultados_existentes = [c["name"] for c in colunas_resultados]
                if "tempo_eliminatoria" not in colunas_resultados_existentes:
                    conn.execute("ALTER TABLE resultados_importados ADD COLUMN tempo_eliminatoria TEXT")
                    print("✅ Coluna 'tempo_eliminatoria' adicionada em resultados_importados no SQLite")
                if "torneio_id" not in colunas_resultados_existentes:
                    conn.execute("ALTER TABLE resultados_importados ADD COLUMN torneio_id INTEGER REFERENCES torneios(id)")
                    print("✅ Coluna 'torneio_id' adicionada em resultados_importados no SQLite")
                    conn.execute("""
                        UPDATE resultados_importados 
                        SET torneio_id = (SELECT id FROM torneios WHERE nome = resultados_importados.torneio_nome LIMIT 1)
                    """)
                    print("✅ Torneio_id preenchido baseado no nome")
                
                # Verifica coluna finalizado na tabela torneios
                colunas_torneios2 = conn.execute("PRAGMA table_info(torneios)").fetchall()
                if "finalizado" not in [c["name"] for c in colunas_torneios2]:
                    conn.execute("ALTER TABLE torneios ADD COLUMN finalizado INTEGER DEFAULT 0")
                    print("✅ Coluna 'finalizado' adicionada em torneios no SQLite")

                # ============================================================
                # MULTICLUBE — adiciona clube_id nas tabelas relevantes
                # ============================================================
                def _add_col_sqlite(tabela, coluna, tipo):
                    cols = [c["name"] for c in conn.execute(f"PRAGMA table_info({tabela})").fetchall()]
                    if coluna not in cols:
                        conn.execute(f"ALTER TABLE {tabela} ADD COLUMN {coluna} {tipo}")
                        print(f"✅ Coluna '{coluna}' adicionada em {tabela} no SQLite")

                _add_col_sqlite("socios", "clube_id", "INTEGER REFERENCES clubes(id)")
                _add_col_sqlite("torneios", "clube_id", "INTEGER REFERENCES clubes(id)")
                _add_col_sqlite("etapas", "clube_id", "INTEGER REFERENCES clubes(id)")
                _add_col_sqlite("admin", "clube_id", "INTEGER REFERENCES clubes(id)")
                _add_col_sqlite("avisos", "clube_id", "INTEGER REFERENCES clubes(id)")
                _add_col_sqlite("resultados_importados", "clube_id", "INTEGER REFERENCES clubes(id)")

                cur = conn.cursor()
                self._migrar_dados_legado_para_clube(cur, postgres=False)

        except Exception as e:
            print(f"⚠️ Erro na migração: {e}")

    # ================================================================
    # BACKUP
    # ================================================================
    def fazer_backup(self):
        """Cria um backup do banco de dados na pasta do projeto."""
        try:
            if not os.path.exists(self.caminho_banco):
                print("❌ Banco de dados não encontrado.")
                return None
            
            # Nome do backup com data/hora
            timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
            backup_file = f"backup_{timestamp}.txt"
            
            with open(self.caminho_banco, 'rb') as f:
                dados = f.read()
            
            dados_codificados = base64.b64encode(dados).decode('utf-8')
            
            with open(backup_file, 'w', encoding='utf-8') as f:
                f.write(dados_codificados)
            
            print(f"✅ Backup criado: {backup_file}")
            return backup_file
        except Exception as e:
            print(f"❌ Erro no backup: {e}")
            return None

    def restaurar_backup(self, backup_file=None):
        """Restaura um backup do banco de dados."""
        try:
            # Se não especificado, busca o backup mais recente
            if backup_file is None:
                backups = []
                for file in os.listdir("."):
                    if file.startswith("backup_") and file.endswith(".txt"):
                        backups.append(file)
                if not backups:
                    raise Exception("Nenhum backup encontrado.")
                backups.sort(reverse=True)
                backup_file = backups[0]
            
            if not os.path.exists(backup_file):
                raise Exception(f"Arquivo de backup não encontrado: {backup_file}")
            
            with open(backup_file, 'r', encoding='utf-8') as f:
                dados_codificados = f.read()
            
            dados = base64.b64decode(dados_codificados)
            
            # Faz um backup do banco atual antes de restaurar
            if os.path.exists(self.caminho_banco):
                timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
                backup_atual = f"backup_antes_restaurar_{timestamp}.txt"
                with open(self.caminho_banco, 'rb') as f:
                    dados_atual = f.read()
                dados_codificados_atual = base64.b64encode(dados_atual).decode('utf-8')
                with open(backup_atual, 'w', encoding='utf-8') as f:
                    f.write(dados_codificados_atual)
                print(f"✅ Backup do banco atual salvo como: {backup_atual}")
            
            with open(self.caminho_banco, 'wb') as f:
                f.write(dados)
            
            print(f"✅ Backup restaurado: {backup_file}")
            return True
        except Exception as e:
            print(f"❌ Erro ao restaurar: {e}")
            return False

    def listar_backups(self):
        """Lista todos os backups disponíveis na pasta."""
        backups = []
        for file in os.listdir("."):
            if file.startswith("backup_") and (file.endswith(".txt") or file.endswith(".sql")):
                size = os.path.getsize(file)
                backups.append({
                    "nome": file,
                    "tamanho": f"{size / 1024:.2f} KB",
                    "data": datetime.datetime.fromtimestamp(os.path.getmtime(file)).strftime("%Y-%m-%d %H:%M:%S")
                })
        backups.sort(key=lambda x: x["data"], reverse=True)
        return backups

    # ================================================================
    # CLUBES (multiclube — usado pelo admin geral)
    # ================================================================
    def criar_clube(self, nome, sigla, status="teste", valor_mensal=None, observacoes=None):
        if not nome or not sigla:
            raise regras.ErroValidacao("Nome e sigla do clube são obrigatórios.")
        sigla = sigla.strip().upper()[:20]
        if status not in ("teste", "ativo", "bloqueado"):
            raise regras.ErroValidacao("Status inválido.")
        with self._conexao() as conn:
            if self.usar_postgres:
                cur = conn.cursor(cursor_factory=RealDictCursor)
                cur.execute("SELECT id FROM clubes WHERE sigla = %s", (sigla,))
                if cur.fetchone():
                    raise ValueError("Já existe um clube com essa sigla.")
                cur.execute(
                    "INSERT INTO clubes (nome, sigla, status, valor_mensal, observacoes, criado_em) "
                    "VALUES (%s, %s, %s, %s, %s, %s) RETURNING id",
                    (nome.strip(), sigla, status, valor_mensal, observacoes, datetime.datetime.now().isoformat())
                )
                return cur.fetchone()["id"]
            else:
                existe = conn.execute("SELECT id FROM clubes WHERE sigla = ?", (sigla,)).fetchone()
                if existe:
                    raise ValueError("Já existe um clube com essa sigla.")
                cursor = conn.execute(
                    "INSERT INTO clubes (nome, sigla, status, valor_mensal, observacoes, criado_em) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (nome.strip(), sigla, status, valor_mensal, observacoes, datetime.datetime.now().isoformat())
                )
                return cursor.lastrowid

    def listar_clubes(self, apenas_disponiveis=False):
        """apenas_disponiveis=True retorna só clubes com status ativo/teste (para tela de cadastro público)."""
        with self._conexao() as conn:
            filtro = "WHERE status IN ('ativo', 'teste')" if apenas_disponiveis else ""
            if self.usar_postgres:
                cur = conn.cursor(cursor_factory=RealDictCursor)
                cur.execute(f"SELECT * FROM clubes {filtro} ORDER BY nome")
                return cur.fetchall()
            else:
                rows = conn.execute(f"SELECT * FROM clubes {filtro} ORDER BY nome").fetchall()
                return [dict(r) for r in rows]

    def obter_clube(self, clube_id):
        with self._conexao() as conn:
            if self.usar_postgres:
                cur = conn.cursor(cursor_factory=RealDictCursor)
                cur.execute("SELECT * FROM clubes WHERE id = %s", (clube_id,))
                return cur.fetchone()
            else:
                row = conn.execute("SELECT * FROM clubes WHERE id = ?", (clube_id,)).fetchone()
                return dict(row) if row else None

    def obter_clube_por_sigla(self, sigla):
        with self._conexao() as conn:
            if self.usar_postgres:
                cur = conn.cursor(cursor_factory=RealDictCursor)
                cur.execute("SELECT * FROM clubes WHERE sigla = %s", (sigla.strip().upper(),))
                return cur.fetchone()
            else:
                row = conn.execute("SELECT * FROM clubes WHERE sigla = ?", (sigla.strip().upper(),)).fetchone()
                return dict(row) if row else None

    def atualizar_clube(self, clube_id, nome, sigla, valor_mensal=None, observacoes=None):
        if not nome or not sigla:
            raise regras.ErroValidacao("Nome e sigla do clube são obrigatórios.")
        sigla = sigla.strip().upper()[:20]
        with self._conexao() as conn:
            if self.usar_postgres:
                cur = conn.cursor(cursor_factory=RealDictCursor)
                cur.execute("SELECT id FROM clubes WHERE sigla = %s AND id != %s", (sigla, clube_id))
                if cur.fetchone():
                    raise ValueError("Já existe outro clube com essa sigla.")
                cur.execute(
                    "UPDATE clubes SET nome = %s, sigla = %s, valor_mensal = %s, observacoes = %s WHERE id = %s",
                    (nome.strip(), sigla, valor_mensal, observacoes, clube_id)
                )
            else:
                existe = conn.execute("SELECT id FROM clubes WHERE sigla = ? AND id != ?", (sigla, clube_id)).fetchone()
                if existe:
                    raise ValueError("Já existe outro clube com essa sigla.")
                conn.execute(
                    "UPDATE clubes SET nome = ?, sigla = ?, valor_mensal = ?, observacoes = ? WHERE id = ?",
                    (nome.strip(), sigla, valor_mensal, observacoes, clube_id)
                )
        # mantém sigla_clube dos sócios em sincronia (campo legado usado nos templates)
        with self._conexao() as conn:
            if self.usar_postgres:
                cur = conn.cursor()
                cur.execute("UPDATE socios SET sigla_clube = %s WHERE clube_id = %s", (sigla, clube_id))
            else:
                conn.execute("UPDATE socios SET sigla_clube = ? WHERE clube_id = ?", (sigla, clube_id))

    def atualizar_status_clube(self, clube_id, status):
        if status not in ("teste", "ativo", "bloqueado"):
            raise regras.ErroValidacao("Status inválido.")
        with self._conexao() as conn:
            if self.usar_postgres:
                cur = conn.cursor()
                cur.execute("UPDATE clubes SET status = %s WHERE id = %s", (status, clube_id))
            else:
                conn.execute("UPDATE clubes SET status = ? WHERE id = ?", (status, clube_id))

    # ================================================================
    # PATROCINADORES (gerenciado pelo admin geral, exibido em todo o site)
    # ================================================================
    def criar_patrocinador(self, nome, imagem_url=None, link_url=None, descricao=None, ordem=0):
        if not nome:
            raise regras.ErroValidacao("Nome do patrocinador é obrigatório.")
        with self._conexao() as conn:
            if self.usar_postgres:
                cur = conn.cursor(cursor_factory=RealDictCursor)
                cur.execute("""
                    INSERT INTO patrocinadores (nome, imagem_url, link_url, descricao, ativo, ordem, criado_em)
                    VALUES (%s, %s, %s, %s, 1, %s, %s) RETURNING id
                """, (nome.strip(), imagem_url, link_url, descricao, ordem, datetime.datetime.now().isoformat()))
                return cur.fetchone()["id"]
            else:
                cursor = conn.execute("""
                    INSERT INTO patrocinadores (nome, imagem_url, link_url, descricao, ativo, ordem, criado_em)
                    VALUES (?, ?, ?, ?, 1, ?, ?)
                """, (nome.strip(), imagem_url, link_url, descricao, ordem, datetime.datetime.now().isoformat()))
                return cursor.lastrowid

    def listar_patrocinadores(self, apenas_ativos=False):
        with self._conexao() as conn:
            filtro = "WHERE ativo = 1" if apenas_ativos else ""
            if self.usar_postgres:
                cur = conn.cursor(cursor_factory=RealDictCursor)
                cur.execute(f"SELECT * FROM patrocinadores {filtro} ORDER BY ordem ASC, criado_em DESC")
                return cur.fetchall()
            else:
                rows = conn.execute(f"SELECT * FROM patrocinadores {filtro} ORDER BY ordem ASC, criado_em DESC").fetchall()
                return [dict(r) for r in rows]

    def obter_patrocinador(self, patrocinador_id):
        with self._conexao() as conn:
            if self.usar_postgres:
                cur = conn.cursor(cursor_factory=RealDictCursor)
                cur.execute("SELECT * FROM patrocinadores WHERE id = %s", (patrocinador_id,))
                return cur.fetchone()
            else:
                row = conn.execute("SELECT * FROM patrocinadores WHERE id = ?", (patrocinador_id,)).fetchone()
                return dict(row) if row else None

    def atualizar_patrocinador(self, patrocinador_id, nome, imagem_url=None, link_url=None, descricao=None, ordem=0):
        if not nome:
            raise regras.ErroValidacao("Nome do patrocinador é obrigatório.")
        with self._conexao() as conn:
            if self.usar_postgres:
                cur = conn.cursor()
                cur.execute("""
                    UPDATE patrocinadores SET nome = %s, imagem_url = %s, link_url = %s, descricao = %s, ordem = %s
                    WHERE id = %s
                """, (nome.strip(), imagem_url, link_url, descricao, ordem, patrocinador_id))
            else:
                conn.execute("""
                    UPDATE patrocinadores SET nome = ?, imagem_url = ?, link_url = ?, descricao = ?, ordem = ?
                    WHERE id = ?
                """, (nome.strip(), imagem_url, link_url, descricao, ordem, patrocinador_id))

    def alternar_patrocinador(self, patrocinador_id):
        with self._conexao() as conn:
            if self.usar_postgres:
                cur = conn.cursor()
                cur.execute("UPDATE patrocinadores SET ativo = 1 - ativo WHERE id = %s", (patrocinador_id,))
            else:
                conn.execute("UPDATE patrocinadores SET ativo = 1 - ativo WHERE id = ?", (patrocinador_id,))

    def excluir_patrocinador(self, patrocinador_id):
        with self._conexao() as conn:
            if self.usar_postgres:
                cur = conn.cursor()
                cur.execute("DELETE FROM patrocinadores WHERE id = %s", (patrocinador_id,))
            else:
                conn.execute("DELETE FROM patrocinadores WHERE id = ?", (patrocinador_id,))

    # ================================================================
    # ADMIN
    # ================================================================
    def obter_admin(self, admin_id):
        with self._conexao() as conn:
            if self.usar_postgres:
                cur = conn.cursor(cursor_factory=RealDictCursor)
                cur.execute("SELECT * FROM admin WHERE id = %s", (admin_id,))
                return cur.fetchone()
            else:
                row = conn.execute("SELECT * FROM admin WHERE id = ?", (admin_id,)).fetchone()
                return dict(row) if row else None

    def autenticar_admin(self, email, senha):
        with self._conexao() as conn:
            if self.usar_postgres:
                cur = conn.cursor(cursor_factory=RealDictCursor)
                cur.execute("SELECT * FROM admin WHERE email = %s", (email,))
                admin = cur.fetchone()
            else:
                row = conn.execute("SELECT * FROM admin WHERE email = ?", (email,)).fetchone()
                admin = dict(row) if row else None
            
            if admin is None:
                return None
            if not _verificar_senha(senha, admin["senha_hash"]):
                return None
            return admin

    def trocar_senha_admin(self, admin_id, nova_senha):
        if len(nova_senha) < 6:
            raise regras.ErroValidacao("Senha deve ter pelo menos 6 caracteres.")
        with self._conexao() as conn:
            if self.usar_postgres:
                cur = conn.cursor()
                cur.execute("UPDATE admin SET senha_hash = %s WHERE id = %s", (_hash_senha(nova_senha), admin_id))
            else:
                conn.execute("UPDATE admin SET senha_hash = ? WHERE id = ?", (_hash_senha(nova_senha), admin_id))

    def criar_admin(self, nome, email, senha, nivel=2, clube_id=None):
        if not nome or not email or not senha:
            raise regras.ErroValidacao("Todos os campos são obrigatórios.")
        if len(senha) < 6:
            raise regras.ErroValidacao("Senha deve ter pelo menos 6 caracteres.")
        if nivel != 0 and clube_id is None:
            raise regras.ErroValidacao("Administrador de clube precisa estar vinculado a um clube.")
        with self._conexao() as conn:
            if self.usar_postgres:
                cur = conn.cursor(cursor_factory=RealDictCursor)
                cur.execute("SELECT id FROM admin WHERE email = %s", (email,))
                if cur.fetchone():
                    raise ValueError("Já existe um administrador com este email.")
                cur.execute("""
                    INSERT INTO admin (nome, email, senha_hash, nivel, clube_id, criado_em) 
                    VALUES (%s, %s, %s, %s, %s, %s)
                """, (nome, email, _hash_senha(senha), nivel, clube_id, datetime.datetime.now().isoformat()))
            else:
                existe = conn.execute("SELECT id FROM admin WHERE email = ?", (email,)).fetchone()
                if existe:
                    raise ValueError("Já existe um administrador com este email.")
                conn.execute(
                    "INSERT INTO admin (nome, email, senha_hash, nivel, clube_id, criado_em) VALUES (?, ?, ?, ?, ?, ?)",
                    (nome, email, _hash_senha(senha), nivel, clube_id, datetime.datetime.now().isoformat())
                )

    def listar_admins(self, clube_id=None, todos=False):
        """Se `todos=True` (uso do admin geral), lista todos os admins do sistema.
        Caso contrário, lista só os admins do `clube_id` informado."""
        with self._conexao() as conn:
            base = """SELECT a.id, a.nome, a.email, a.nivel, a.clube_id, a.criado_em,
                             c.nome as clube_nome, c.sigla as clube_sigla
                      FROM admin a LEFT JOIN clubes c ON c.id = a.clube_id"""
            if self.usar_postgres:
                cur = conn.cursor(cursor_factory=RealDictCursor)
                if todos:
                    cur.execute(base + " ORDER BY a.clube_id NULLS FIRST, a.nivel")
                else:
                    cur.execute(base + " WHERE a.clube_id = %s ORDER BY a.nivel", (clube_id,))
                return cur.fetchall()
            else:
                if todos:
                    rows = conn.execute(base + " ORDER BY (a.clube_id IS NOT NULL), a.clube_id, a.nivel").fetchall()
                else:
                    rows = conn.execute(base + " WHERE a.clube_id = ? ORDER BY a.nivel", (clube_id,)).fetchall()
                return [dict(r) for r in rows]

    def excluir_admin(self, admin_id):
        with self._conexao() as conn:
            if self.usar_postgres:
                cur = conn.cursor(cursor_factory=RealDictCursor)
                cur.execute("SELECT nivel FROM admin WHERE id = %s", (admin_id,))
                admin = cur.fetchone()
                if admin and admin["nivel"] in (0, 1):
                    raise ValueError("Não é possível excluir o Super Administrador.")
                cur.execute("DELETE FROM admin WHERE id = %s", (admin_id,))
            else:
                admin = conn.execute("SELECT nivel FROM admin WHERE id = ?", (admin_id,)).fetchone()
                if admin and admin["nivel"] in (0, 1):
                    raise ValueError("Não é possível excluir o Super Administrador.")
                conn.execute("DELETE FROM admin WHERE id = ?", (admin_id,))

    def alterar_nivel_admin(self, admin_id, novo_nivel, admin_requisitante_id):
        with self._conexao() as conn:
            if self.usar_postgres:
                cur = conn.cursor(cursor_factory=RealDictCursor)
                cur.execute("SELECT nivel FROM admin WHERE id = %s", (admin_requisitante_id,))
                requisitante = cur.fetchone()
                if not requisitante or requisitante["nivel"] != 1:
                    raise ValueError("Apenas Super Administradores podem alterar níveis.")
                if admin_id == admin_requisitante_id:
                    raise ValueError("Não é possível alterar seu próprio nível.")
                cur.execute("SELECT nivel FROM admin WHERE id = %s", (admin_id,))
                admin = cur.fetchone()
                if not admin:
                    raise ValueError("Administrador não encontrado.")
                if admin["nivel"] == 1:
                    raise ValueError("Não é possível alterar o nível do Super Administrador.")
                cur.execute("UPDATE admin SET nivel = %s WHERE id = %s", (novo_nivel, admin_id))
            else:
                requisitante = conn.execute("SELECT nivel FROM admin WHERE id = ?", (admin_requisitante_id,)).fetchone()
                if not requisitante or requisitante["nivel"] != 1:
                    raise ValueError("Apenas Super Administradores podem alterar níveis.")
                if admin_id == admin_requisitante_id:
                    raise ValueError("Não é possível alterar seu próprio nível.")
                admin = conn.execute("SELECT nivel FROM admin WHERE id = ?", (admin_id,)).fetchone()
                if not admin:
                    raise ValueError("Administrador não encontrado.")
                if admin["nivel"] == 1:
                    raise ValueError("Não é possível alterar o nível do Super Administrador.")
                conn.execute("UPDATE admin SET nivel = ? WHERE id = ?", (novo_nivel, admin_id))

    # ================================================================
    # TORNEIOS - COM FINALIZADO
    # ================================================================
    def criar_torneio(self, clube_id, nome, endereco=None, mapa_url=None):
        if not nome:
            raise regras.ErroValidacao("Nome do torneio é obrigatório.")
        if not clube_id:
            raise regras.ErroValidacao("Torneio precisa estar vinculado a um clube.")
        with self._conexao() as conn:
            if self.usar_postgres:
                cur = conn.cursor(cursor_factory=RealDictCursor)
                cur.execute(
                    "INSERT INTO torneios (nome, endereco, mapa_url, finalizado, clube_id, criado_em) VALUES (%s, %s, %s, 0, %s, %s) RETURNING id",
                    (nome.strip(), endereco, mapa_url, clube_id, datetime.datetime.now().isoformat())
                )
                resultado = cur.fetchone()
                return resultado["id"]
            else:
                cursor = conn.execute(
                    "INSERT INTO torneios (nome, endereco, mapa_url, finalizado, clube_id, criado_em) VALUES (?, ?, ?, 0, ?, ?)",
                    (nome.strip(), endereco, mapa_url, clube_id, datetime.datetime.now().isoformat())
                )
                return cursor.lastrowid

    def editar_torneio(self, torneio_id, nome, endereco=None, mapa_url=None):
        if not nome:
            raise regras.ErroValidacao("Nome do torneio é obrigatório.")
        with self._conexao() as conn:
            if self.usar_postgres:
                cur = conn.cursor()
                cur.execute(
                    "UPDATE torneios SET nome = %s, endereco = %s, mapa_url = %s WHERE id = %s",
                    (nome.strip(), endereco, mapa_url, torneio_id)
                )
            else:
                conn.execute(
                    "UPDATE torneios SET nome = ?, endereco = ?, mapa_url = ? WHERE id = ?",
                    (nome.strip(), endereco, mapa_url, torneio_id)
                )

    def listar_torneios(self, clube_id=None):
        """Lista todos os torneios (ativos e finalizados). clube_id=None (admin geral) lista de todos os clubes."""
        with self._conexao() as conn:
            if self.usar_postgres:
                cur = conn.cursor(cursor_factory=RealDictCursor)
                if clube_id is None:
                    cur.execute("SELECT * FROM torneios ORDER BY finalizado ASC, criado_em DESC")
                else:
                    cur.execute("SELECT * FROM torneios WHERE clube_id = %s ORDER BY finalizado ASC, criado_em DESC", (clube_id,))
                return cur.fetchall()
            else:
                if clube_id is None:
                    rows = conn.execute("SELECT * FROM torneios ORDER BY finalizado ASC, criado_em DESC").fetchall()
                else:
                    rows = conn.execute("SELECT * FROM torneios WHERE clube_id = ? ORDER BY finalizado ASC, criado_em DESC", (clube_id,)).fetchall()
                return [dict(r) for r in rows]

    def listar_torneios_ativos(self, clube_id):
        """Lista apenas torneios não finalizados de um clube."""
        with self._conexao() as conn:
            if self.usar_postgres:
                cur = conn.cursor(cursor_factory=RealDictCursor)
                cur.execute(
                    "SELECT * FROM torneios WHERE (finalizado IS NULL OR finalizado = 0) AND clube_id = %s ORDER BY criado_em DESC",
                    (clube_id,))
                return cur.fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM torneios WHERE (finalizado IS NULL OR finalizado = 0) AND clube_id = ? ORDER BY criado_em DESC",
                    (clube_id,)).fetchall()
                return [dict(r) for r in rows]

    def listar_torneios_finalizados(self, clube_id):
        """Lista apenas torneios finalizados de um clube."""
        with self._conexao() as conn:
            if self.usar_postgres:
                cur = conn.cursor(cursor_factory=RealDictCursor)
                cur.execute("SELECT * FROM torneios WHERE finalizado = 1 AND clube_id = %s ORDER BY criado_em DESC", (clube_id,))
                return cur.fetchall()
            else:
                rows = conn.execute("SELECT * FROM torneios WHERE finalizado = 1 AND clube_id = ? ORDER BY criado_em DESC", (clube_id,)).fetchall()
                return [dict(r) for r in rows]

    def obter_torneio(self, torneio_id):
        with self._conexao() as conn:
            if self.usar_postgres:
                cur = conn.cursor(cursor_factory=RealDictCursor)
                cur.execute("SELECT * FROM torneios WHERE id = %s", (torneio_id,))
                return cur.fetchone()
            else:
                row = conn.execute("SELECT * FROM torneios WHERE id = ?", (torneio_id,)).fetchone()
                return dict(row) if row else None

    def obter_torneio_com_etapas(self, torneio_id):
        """Retorna torneio com suas etapas separadas por finalizadas."""
        torneio = self.obter_torneio(torneio_id)
        if torneio is None:
            return None
        
        with self._conexao() as conn:
            if self.usar_postgres:
                cur = conn.cursor(cursor_factory=RealDictCursor)
                cur.execute("""
                    SELECT e.*, 
                           (SELECT COUNT(*) FROM inscricoes WHERE etapa_id = e.id) AS inscricoes_count
                    FROM etapas e 
                    WHERE e.torneio_id = %s AND (e.finalizada IS NULL OR e.finalizada = 0)
                    ORDER BY e.data_etapa
                """, (torneio_id,))
                etapas_ativas = cur.fetchall()
                
                cur.execute("""
                    SELECT e.*, 
                           (SELECT COUNT(*) FROM inscricoes WHERE etapa_id = e.id) AS inscricoes_count
                    FROM etapas e 
                    WHERE e.torneio_id = %s AND e.finalizada = 1
                    ORDER BY e.data_etapa DESC
                """, (torneio_id,))
                etapas_finalizadas = cur.fetchall()
            else:
                rows = conn.execute("""
                    SELECT e.*, 
                           (SELECT COUNT(*) FROM inscricoes WHERE etapa_id = e.id) AS inscricoes_count
                    FROM etapas e 
                    WHERE e.torneio_id = ? AND (e.finalizada IS NULL OR e.finalizada = 0)
                    ORDER BY e.data_etapa
                """, (torneio_id,)).fetchall()
                etapas_ativas = [dict(r) for r in rows]
                
                rows = conn.execute("""
                    SELECT e.*, 
                           (SELECT COUNT(*) FROM inscricoes WHERE etapa_id = e.id) AS inscricoes_count
                    FROM etapas e 
                    WHERE e.torneio_id = ? AND e.finalizada = 1
                    ORDER BY e.data_etapa DESC
                """, (torneio_id,)).fetchall()
                etapas_finalizadas = [dict(r) for r in rows]
        
        torneio["etapas_ativas"] = etapas_ativas
        torneio["etapas_finalizadas"] = etapas_finalizadas
        return torneio

    # ================================================================
    # ETAPAS
    # ================================================================
    def criar_etapa(self, torneio_id, nome, modalidade, categoria, data_etapa,
                     prazo_inscricao=None, limite_por_cpf=None, limite_inscricoes=None,
                     info_pagamento=None, prazo_pagamento=None, clube_id=None):
        if not nome:
            raise regras.ErroValidacao("Nome da etapa é obrigatório.")
        
        modalidade_norm = regras.normalizar_modalidade(modalidade)
        categoria_norm = regras.normalizar_categoria(categoria)

        with self._conexao() as conn:
            # Etapa de um torneio herda o clube do próprio torneio.
            # Festivo avulso (torneio_id None) exige clube_id explícito.
            if torneio_id is not None:
                if self.usar_postgres:
                    cur0 = conn.cursor(cursor_factory=RealDictCursor)
                    cur0.execute("SELECT clube_id FROM torneios WHERE id = %s", (torneio_id,))
                    t = cur0.fetchone()
                else:
                    t = conn.execute("SELECT clube_id FROM torneios WHERE id = ?", (torneio_id,)).fetchone()
                if not t:
                    raise regras.ErroValidacao("Torneio não encontrado.")
                clube_id = t["clube_id"]
            elif not clube_id:
                raise regras.ErroValidacao("Etapa avulsa precisa estar vinculada a um clube.")

            if self.usar_postgres:
                cur = conn.cursor(cursor_factory=RealDictCursor)
                cur.execute("""
                    INSERT INTO etapas (
                        torneio_id, nome, modalidade, categoria, data_etapa,
                        prazo_inscricao, limite_por_cpf, limite_inscricoes,
                        info_pagamento, prazo_pagamento, clube_id,
                        inscricoes_abertas, finalizada, criado_em
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 1, 0, %s) RETURNING id
                """, (
                    torneio_id, nome.strip(), modalidade_norm, categoria_norm,
                    data_etapa, prazo_inscricao, limite_por_cpf, limite_inscricoes,
                    info_pagamento, prazo_pagamento, clube_id,
                    datetime.datetime.now().isoformat()
                ))
                resultado = cur.fetchone()
                return resultado["id"]
            else:
                cursor = conn.execute("""
                    INSERT INTO etapas (
                        torneio_id, nome, modalidade, categoria, data_etapa,
                        prazo_inscricao, limite_por_cpf, limite_inscricoes,
                        info_pagamento, prazo_pagamento, clube_id,
                        inscricoes_abertas, finalizada, criado_em
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, 0, ?)
                """, (
                    torneio_id, nome.strip(), modalidade_norm, categoria_norm,
                    data_etapa, prazo_inscricao, limite_por_cpf, limite_inscricoes,
                    info_pagamento, prazo_pagamento, clube_id,
                    datetime.datetime.now().isoformat()
                ))
                return cursor.lastrowid

    def criar_festivo(self, clube_id, nome, modalidade, categoria, data_etapa,
                        prazo_inscricao=None, limite_por_cpf=None, limite_inscricoes=None,
                        info_pagamento=None, prazo_pagamento=None):
        return self.criar_etapa(None, nome, modalidade, categoria, data_etapa,
                                prazo_inscricao, limite_por_cpf, limite_inscricoes,
                                info_pagamento, prazo_pagamento, clube_id=clube_id)

    def editar_etapa(self, etapa_id, nome, modalidade, categoria, data_etapa, 
                     prazo_inscricao, limite_por_cpf, limite_inscricoes,
                     info_pagamento=None, prazo_pagamento=None):
        with self._conexao() as conn:
            if self.usar_postgres:
                cur = conn.cursor()
                cur.execute("""
                    UPDATE etapas SET 
                        nome = %s, modalidade = %s, categoria = %s, 
                        data_etapa = %s, prazo_inscricao = %s, 
                        limite_por_cpf = %s, limite_inscricoes = %s,
                        info_pagamento = %s, prazo_pagamento = %s
                    WHERE id = %s
                """, (nome, modalidade, categoria, data_etapa, prazo_inscricao, 
                      limite_por_cpf, limite_inscricoes, info_pagamento, prazo_pagamento, etapa_id))
            else:
                conn.execute("""
                    UPDATE etapas SET 
                        nome = ?, modalidade = ?, categoria = ?, 
                        data_etapa = ?, prazo_inscricao = ?, 
                        limite_por_cpf = ?, limite_inscricoes = ?,
                        info_pagamento = ?, prazo_pagamento = ?
                    WHERE id = ?
                """, (nome, modalidade, categoria, data_etapa, prazo_inscricao, 
                      limite_por_cpf, limite_inscricoes, info_pagamento, prazo_pagamento, etapa_id))

    def listar_etapas_do_torneio(self, torneio_id, apenas_ativas=True):
        """Lista etapas de um torneio. Se apenas_ativas=True, não mostra finalizadas."""
        with self._conexao() as conn:
            if self.usar_postgres:
                cur = conn.cursor(cursor_factory=RealDictCursor)
                if apenas_ativas:
                    cur.execute("""
                        SELECT e.*, 
                               (SELECT COUNT(*) FROM inscricoes WHERE etapa_id = e.id) AS inscricoes_count
                        FROM etapas e 
                        WHERE e.torneio_id = %s AND (e.finalizada IS NULL OR e.finalizada = 0)
                        ORDER BY e.data_etapa
                    """, (torneio_id,))
                else:
                    cur.execute("""
                        SELECT e.*, 
                               (SELECT COUNT(*) FROM inscricoes WHERE etapa_id = e.id) AS inscricoes_count
                        FROM etapas e 
                        WHERE e.torneio_id = %s
                        ORDER BY e.data_etapa
                    """, (torneio_id,))
                return cur.fetchall()
            else:
                if apenas_ativas:
                    rows = conn.execute("""
                        SELECT e.*, 
                               (SELECT COUNT(*) FROM inscricoes WHERE etapa_id = e.id) AS inscricoes_count
                        FROM etapas e 
                        WHERE e.torneio_id = ? AND (e.finalizada IS NULL OR e.finalizada = 0)
                        ORDER BY e.data_etapa
                    """, (torneio_id,)).fetchall()
                else:
                    rows = conn.execute("""
                        SELECT e.*, 
                               (SELECT COUNT(*) FROM inscricoes WHERE etapa_id = e.id) AS inscricoes_count
                        FROM etapas e 
                        WHERE e.torneio_id = ?
                        ORDER BY e.data_etapa
                    """, (torneio_id,)).fetchall()
                return [dict(r) for r in rows]

    def listar_festivos(self, clube_id):
        with self._conexao() as conn:
            if self.usar_postgres:
                cur = conn.cursor(cursor_factory=RealDictCursor)
                cur.execute("""
                    SELECT e.*, 
                           (SELECT COUNT(*) FROM inscricoes WHERE etapa_id = e.id) AS inscricoes_count
                    FROM etapas e 
                    WHERE e.torneio_id IS NULL AND e.clube_id = %s AND (e.finalizada IS NULL OR e.finalizada = 0)
                    ORDER BY e.data_etapa
                """, (clube_id,))
                return cur.fetchall()
            else:
                rows = conn.execute("""
                    SELECT e.*, 
                           (SELECT COUNT(*) FROM inscricoes WHERE etapa_id = e.id) AS inscricoes_count
                    FROM etapas e 
                    WHERE e.torneio_id IS NULL AND e.clube_id = ? AND (e.finalizada IS NULL OR e.finalizada = 0)
                    ORDER BY e.data_etapa
                """, (clube_id,)).fetchall()
                return [dict(r) for r in rows]

    def obter_etapa(self, etapa_id):
        with self._conexao() as conn:
            if self.usar_postgres:
                cur = conn.cursor(cursor_factory=RealDictCursor)
                cur.execute("SELECT * FROM etapas WHERE id = %s", (etapa_id,))
                return cur.fetchone()
            else:
                row = conn.execute("SELECT * FROM etapas WHERE id = ?", (etapa_id,)).fetchone()
                return dict(row) if row else None

    def obter_etapa_por_dados(self, torneio_nome, data_etapa, categoria):
        """Busca uma etapa por nome, data e categoria (para saber se está finalizada)."""
        with self._conexao() as conn:
            if self.usar_postgres:
                cur = conn.cursor(cursor_factory=RealDictCursor)
                cur.execute("""
                    SELECT e.* FROM etapas e
                    WHERE e.nome = %s AND e.data_etapa = %s AND e.categoria = %s
                    LIMIT 1
                """, (torneio_nome, data_etapa, categoria))
                return cur.fetchone()
            else:
                row = conn.execute("""
                    SELECT e.* FROM etapas e
                    WHERE e.nome = ? AND e.data_etapa = ? AND e.categoria = ?
                    LIMIT 1
                """, (torneio_nome, data_etapa, categoria)).fetchone()
                return dict(row) if row else None

    def atualizar_abertura_inscricoes(self, etapa_id, aberta):
        with self._conexao() as conn:
            if self.usar_postgres:
                cur = conn.cursor()
                cur.execute("UPDATE etapas SET inscricoes_abertas = %s WHERE id = %s", (1 if aberta else 0, etapa_id))
            else:
                conn.execute("UPDATE etapas SET inscricoes_abertas = ? WHERE id = ?", (1 if aberta else 0, etapa_id))

    def atualizar_limite_inscricoes_etapa(self, etapa_id, novo_limite):
        with self._conexao() as conn:
            if self.usar_postgres:
                cur = conn.cursor()
                cur.execute("UPDATE etapas SET limite_inscricoes = %s WHERE id = %s", (novo_limite, etapa_id))
            else:
                conn.execute("UPDATE etapas SET limite_inscricoes = ? WHERE id = ?", (novo_limite, etapa_id))

    def contar_inscricoes_na_etapa(self, etapa_id):
        with self._conexao() as conn:
            if self.usar_postgres:
                cur = conn.cursor(cursor_factory=RealDictCursor)
                cur.execute("SELECT COUNT(*) AS total FROM inscricoes WHERE etapa_id = %s", (etapa_id,))
                linha = cur.fetchone()
                return linha["total"] if linha else 0
            else:
                linha = conn.execute("SELECT COUNT(*) AS total FROM inscricoes WHERE etapa_id = ?", (etapa_id,)).fetchone()
                return linha["total"] if linha else 0

    def contar_inscricoes_do_cpf_na_etapa(self, etapa_id, cpf):
        cpf = regras.validar_cpf_formato(cpf)
        with self._conexao() as conn:
            if self.usar_postgres:
                cur = conn.cursor(cursor_factory=RealDictCursor)
                cur.execute("""
                    SELECT COUNT(*) AS total
                    FROM inscricoes i
                    JOIN passaros p ON p.id = i.passaro_id
                    JOIN socios s ON s.id = p.socio_id
                    WHERE i.etapa_id = %s AND s.cpf = %s
                """, (etapa_id, cpf))
                linha = cur.fetchone()
                return linha["total"] if linha else 0
            else:
                linha = conn.execute("""
                    SELECT COUNT(*) AS total
                    FROM inscricoes i
                    JOIN passaros p ON p.id = i.passaro_id
                    JOIN socios s ON s.id = p.socio_id
                    WHERE i.etapa_id = ? AND s.cpf = ?
                """, (etapa_id, cpf)).fetchone()
                return linha["total"] if linha else 0

    # ================================================================
    # SÓCIOS - COM APROVAÇÃO
    # ================================================================
    def criar_socio(self, **dados):
        nome = dados.get("nome", "").strip()
        cpf = regras.validar_cpf_formato(dados.get("cpf", ""))
        senha = dados.get("senha", "")
        
        if not nome:
            raise regras.ErroValidacao("Nome é obrigatório.")
        if not senha or len(senha) < 6:
            raise regras.ErroValidacao("Senha deve ter pelo menos 6 caracteres.")

        clube_id = dados.get("clube_id")
        if not clube_id:
            raise regras.ErroValidacao("Selecione o clube ao qual você é filiado.")
        clube = self.obter_clube(clube_id)
        if not clube:
            raise regras.ErroValidacao("Clube selecionado não existe.")
        if clube["status"] == "bloqueado":
            raise regras.ErroValidacao("Este clube está temporariamente indisponível para novos cadastros.")
        sigla_clube = clube["sigla"]

        numero_socio = dados.get("numero_socio", "").strip()
        if not numero_socio:
            raise regras.ErroValidacao("Número de sócio é obrigatório.")
        
        codigo_socio = f"FOB-{sigla_clube}-{numero_socio}"

        with self._conexao() as conn:
            if self.usar_postgres:
                cur = conn.cursor(cursor_factory=RealDictCursor)
                cur.execute("SELECT id FROM socios WHERE cpf = %s OR codigo_socio = %s", (cpf, codigo_socio))
                if cur.fetchone():
                    raise ValueError("Já existe um sócio com este CPF ou código de sócio.")
                
                cur.execute("""
                    INSERT INTO socios (
                        nome, cpf, nascimento, sexo, criatorio,
                        sigla_clube, numero_socio, codigo_socio, clube_id,
                        cep, endereco, numero, complemento, bairro, cidade, uf, pais,
                        ddi, ddd, celular, whatsapp, email,
                        facebook, instagram, youtube, exibir_dados,
                        aprovado, senha_hash, criado_em
                    ) VALUES (
                        %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 
                        %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s
                    ) RETURNING id
                """, (
                    nome, cpf, dados.get("nascimento"), dados.get("sexo"), dados.get("criatorio"),
                    sigla_clube, numero_socio, codigo_socio, clube_id,
                    dados.get("cep"), dados.get("endereco"), dados.get("numero"),
                    dados.get("complemento"), dados.get("bairro"), dados.get("cidade"),
                    dados.get("uf"), dados.get("pais"),
                    dados.get("ddi"), dados.get("ddd"), dados.get("celular"), dados.get("whatsapp"),
                    dados.get("email"), dados.get("facebook"), dados.get("instagram"),
                    dados.get("youtube"), 1 if dados.get("exibir_dados") else 0,
                    0,
                    _hash_senha(senha), datetime.datetime.now().isoformat()
                ))
                resultado = cur.fetchone()
                return resultado["id"]
            else:
                existente = conn.execute(
                    "SELECT id FROM socios WHERE cpf = ? OR codigo_socio = ?",
                    (cpf, codigo_socio)
                ).fetchone()
                if existente:
                    raise ValueError("Já existe um sócio com este CPF ou código de sócio.")

                cursor = conn.execute("""
                    INSERT INTO socios (
                        nome, cpf, nascimento, sexo, criatorio,
                        sigla_clube, numero_socio, codigo_socio, clube_id,
                        cep, endereco, numero, complemento, bairro, cidade, uf, pais,
                        ddi, ddd, celular, whatsapp, email,
                        facebook, instagram, youtube, exibir_dados,
                        aprovado, senha_hash, criado_em
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    nome, cpf, dados.get("nascimento"), dados.get("sexo"), dados.get("criatorio"),
                    sigla_clube, numero_socio, codigo_socio, clube_id,
                    dados.get("cep"), dados.get("endereco"), dados.get("numero"),
                    dados.get("complemento"), dados.get("bairro"), dados.get("cidade"),
                    dados.get("uf"), dados.get("pais"),
                    dados.get("ddi"), dados.get("ddd"), dados.get("celular"), dados.get("whatsapp"),
                    dados.get("email"), dados.get("facebook"), dados.get("instagram"),
                    dados.get("youtube"), 1 if dados.get("exibir_dados") else 0,
                    0,
                    _hash_senha(senha), datetime.datetime.now().isoformat()
                ))
                return cursor.lastrowid

    def autenticar_socio(self, cpf, senha):
        cpf = regras.validar_cpf_formato(cpf)
        with self._conexao() as conn:
            if self.usar_postgres:
                cur = conn.cursor(cursor_factory=RealDictCursor)
                cur.execute("SELECT * FROM socios WHERE cpf = %s", (cpf,))
                socio = cur.fetchone()
            else:
                row = conn.execute("SELECT * FROM socios WHERE cpf = ?", (cpf,)).fetchone()
                socio = dict(row) if row else None
            
            if socio is None:
                return None
            if not _verificar_senha(senha, socio["senha_hash"]):
                return None
            if socio.get("aprovado", 0) == 0:
                raise regras.ErroValidacao("Seu cadastro aguarda aprovação do administrador.")
            return socio

    def obter_socio(self, socio_id):
        with self._conexao() as conn:
            if self.usar_postgres:
                cur = conn.cursor(cursor_factory=RealDictCursor)
                cur.execute("SELECT * FROM socios WHERE id = %s", (socio_id,))
                return cur.fetchone()
            else:
                row = conn.execute("SELECT * FROM socios WHERE id = ?", (socio_id,)).fetchone()
                return dict(row) if row else None

    def listar_socios_pendentes(self, clube_id):
        with self._conexao() as conn:
            if self.usar_postgres:
                cur = conn.cursor(cursor_factory=RealDictCursor)
                cur.execute("SELECT * FROM socios WHERE aprovado = 0 AND clube_id = %s ORDER BY criado_em DESC", (clube_id,))
                return cur.fetchall()
            else:
                rows = conn.execute("SELECT * FROM socios WHERE aprovado = 0 AND clube_id = ? ORDER BY criado_em DESC", (clube_id,)).fetchall()
                return [dict(r) for r in rows]

    def aprovar_socio(self, socio_id):
        with self._conexao() as conn:
            if self.usar_postgres:
                cur = conn.cursor()
                cur.execute("UPDATE socios SET aprovado = 1 WHERE id = %s", (socio_id,))
            else:
                conn.execute("UPDATE socios SET aprovado = 1 WHERE id = ?", (socio_id,))

    def rejeitar_socio(self, socio_id):
        with self._conexao() as conn:
            if self.usar_postgres:
                cur = conn.cursor()
                cur.execute("DELETE FROM socios WHERE id = %s AND aprovado = 0", (socio_id,))
            else:
                conn.execute("DELETE FROM socios WHERE id = ? AND aprovado = 0", (socio_id,))

    # ================================================================
    # PÁSSAROS
    # ================================================================
    def cadastrar_passaro(self, socio_id, nome, sigla_criador, numero_criador, numero_anilha, ano_anilha):
        if not nome:
            raise regras.ErroValidacao("Nome do pássaro é obrigatório.")
        if not sigla_criador:
            raise regras.ErroValidacao("Sigla do criador é obrigatória.")
        if not numero_criador:
            raise regras.ErroValidacao("Número do criador é obrigatório.")
        if not numero_anilha:
            raise regras.ErroValidacao("Número da anilha é obrigatório.")
        if not ano_anilha:
            raise regras.ErroValidacao("Ano da anilha é obrigatório.")

        socio = self.obter_socio(socio_id)
        if not socio:
            raise ValueError("Sócio não encontrado.")
        
        codigo_ave = f"FOB-{sigla_criador}-{numero_criador}-{numero_anilha}-{ano_anilha}"
        regras.validar_codigo_ave(codigo_ave)

        with self._conexao() as conn:
            if self.usar_postgres:
                cur = conn.cursor(cursor_factory=RealDictCursor)
                cur.execute("SELECT id FROM passaros WHERE codigo_ave = %s", (codigo_ave,))
                if cur.fetchone():
                    raise ValueError(f"Este código de ave já está cadastrado: {codigo_ave}")
                
                cur.execute("""
                    INSERT INTO passaros (
                        socio_id, nome, sigla_criador, numero_criador, numero_anilha, ano_anilha,
                        codigo_ave, criado_em
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING id
                """, (
                    socio_id, nome, sigla_criador, numero_criador, numero_anilha, ano_anilha,
                    codigo_ave, datetime.datetime.now().isoformat()
                ))
                resultado = cur.fetchone()
                return resultado["id"]
            else:
                existente = conn.execute("SELECT id FROM passaros WHERE codigo_ave = ?", (codigo_ave,)).fetchone()
                if existente:
                    raise ValueError(f"Este código de ave já está cadastrado: {codigo_ave}")

                cursor = conn.execute("""
                    INSERT INTO passaros (
                        socio_id, nome, sigla_criador, numero_criador, numero_anilha, ano_anilha,
                        codigo_ave, criado_em
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    socio_id, nome, sigla_criador, numero_criador, numero_anilha, ano_anilha,
                    codigo_ave, datetime.datetime.now().isoformat()
                ))
                return cursor.lastrowid

    def listar_passaros_do_socio(self, socio_id):
        with self._conexao() as conn:
            if self.usar_postgres:
                cur = conn.cursor(cursor_factory=RealDictCursor)
                cur.execute("SELECT * FROM passaros WHERE socio_id = %s ORDER BY nome", (socio_id,))
                return cur.fetchall()
            else:
                rows = conn.execute("SELECT * FROM passaros WHERE socio_id = ? ORDER BY nome", (socio_id,)).fetchall()
                return [dict(r) for r in rows]

    def obter_passaro(self, passaro_id):
        with self._conexao() as conn:
            if self.usar_postgres:
                cur = conn.cursor(cursor_factory=RealDictCursor)
                cur.execute("SELECT * FROM passaros WHERE id = %s", (passaro_id,))
                return cur.fetchone()
            else:
                row = conn.execute("SELECT * FROM passaros WHERE id = ?", (passaro_id,)).fetchone()
                return dict(row) if row else None

    # ================================================================
    # EDIÇÃO DE PÁSSAROS COM APROVAÇÃO
    # ================================================================
    def editar_passaro(self, socio_id, passaro_id, nome, sigla_criador, numero_criador, numero_anilha, ano_anilha):
        with self._conexao() as conn:
            if self.usar_postgres:
                cur = conn.cursor(cursor_factory=RealDictCursor)
                cur.execute("SELECT * FROM passaros WHERE id = %s AND socio_id = %s", (passaro_id, socio_id))
                passaro = cur.fetchone()
                if not passaro:
                    raise ValueError("Pássaro não encontrado ou não pertence a você.")
                
                cur.execute("SELECT id FROM passaros_edicoes WHERE passaro_id = %s AND status = 'pendente'", (passaro_id,))
                if cur.fetchone():
                    raise regras.ErroValidacao("Já existe uma edição pendente para este pássaro.")
                
                cur.execute("""
                    INSERT INTO passaros_edicoes (
                        passaro_id, socio_id, nome, sigla_criador, numero_criador, numero_anilha, 
                        ano_anilha, status, criado_em
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, 'pendente', %s)
                """, (
                    passaro_id, socio_id, nome, sigla_criador, numero_criador, numero_anilha,
                    ano_anilha, datetime.datetime.now().isoformat()
                ))
            else:
                passaro = conn.execute(
                    "SELECT * FROM passaros WHERE id = ? AND socio_id = ?",
                    (passaro_id, socio_id)
                ).fetchone()
                if not passaro:
                    raise ValueError("Pássaro não encontrado ou não pertence a você.")
                
                pendente = conn.execute(
                    "SELECT id FROM passaros_edicoes WHERE passaro_id = ? AND status = 'pendente'",
                    (passaro_id,)
                ).fetchone()
                if pendente:
                    raise regras.ErroValidacao("Já existe uma edição pendente para este pássaro.")
                
                conn.execute("""
                    INSERT INTO passaros_edicoes (
                        passaro_id, socio_id, nome, sigla_criador, numero_criador, numero_anilha, 
                        ano_anilha, status, criado_em
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, 'pendente', ?)
                """, (
                    passaro_id, socio_id, nome, sigla_criador, numero_criador, numero_anilha,
                    ano_anilha, datetime.datetime.now().isoformat()
                ))

    def listar_edicoes_pendentes(self, clube_id):
        with self._conexao() as conn:
            if self.usar_postgres:
                cur = conn.cursor(cursor_factory=RealDictCursor)
                cur.execute("""
                    SELECT 
                        e.id AS edicao_id,
                        e.passaro_id,
                        e.nome AS nome_novo,
                        e.sigla_criador AS sigla_criador_novo,
                        e.numero_criador AS numero_criador_novo,
                        e.numero_anilha AS numero_anilha_novo,
                        e.ano_anilha AS ano_anilha_novo,
                        e.criado_em,
                        p.nome AS nome_atual,
                        p.codigo_ave,
                        s.nome AS socio_nome,
                        s.id AS socio_id
                    FROM passaros_edicoes e
                    JOIN passaros p ON p.id = e.passaro_id
                    JOIN socios s ON s.id = e.socio_id
                    WHERE e.status = 'pendente' AND s.clube_id = %s
                    ORDER BY e.criado_em DESC
                """, (clube_id,))
                return cur.fetchall()
            else:
                rows = conn.execute("""
                    SELECT 
                        e.id AS edicao_id,
                        e.passaro_id,
                        e.nome AS nome_novo,
                        e.sigla_criador AS sigla_criador_novo,
                        e.numero_criador AS numero_criador_novo,
                        e.numero_anilha AS numero_anilha_novo,
                        e.ano_anilha AS ano_anilha_novo,
                        e.criado_em,
                        p.nome AS nome_atual,
                        p.codigo_ave,
                        s.nome AS socio_nome,
                        s.id AS socio_id
                    FROM passaros_edicoes e
                    JOIN passaros p ON p.id = e.passaro_id
                    JOIN socios s ON s.id = e.socio_id
                    WHERE e.status = 'pendente' AND s.clube_id = ?
                    ORDER BY e.criado_em DESC
                """, (clube_id,)).fetchall()
                return [dict(r) for r in rows]

    def obter_clube_da_edicao(self, edicao_id):
        """Retorna o clube_id do sócio dono da edição pendente (para checagem de propriedade)."""
        with self._conexao() as conn:
            if self.usar_postgres:
                cur = conn.cursor(cursor_factory=RealDictCursor)
                cur.execute("""
                    SELECT s.clube_id FROM passaros_edicoes e 
                    JOIN socios s ON s.id = e.socio_id WHERE e.id = %s
                """, (edicao_id,))
                row = cur.fetchone()
                return row["clube_id"] if row else None
            else:
                row = conn.execute("""
                    SELECT s.clube_id FROM passaros_edicoes e 
                    JOIN socios s ON s.id = e.socio_id WHERE e.id = ?
                """, (edicao_id,)).fetchone()
                return row["clube_id"] if row else None

    def aprovar_edicao_passaro(self, edicao_id):
        with self._conexao() as conn:
            if self.usar_postgres:
                cur = conn.cursor(cursor_factory=RealDictCursor)
                cur.execute("SELECT * FROM passaros_edicoes WHERE id = %s AND status = 'pendente'", (edicao_id,))
                edicao = cur.fetchone()
                if not edicao:
                    raise ValueError("Edição não encontrada ou já processada.")
                
                cur.execute("""
                    UPDATE passaros SET 
                        nome = %s, sigla_criador = %s, numero_criador = %s, numero_anilha = %s, ano_anilha = %s
                    WHERE id = %s
                """, (edicao["nome"], edicao["sigla_criador"], edicao["numero_criador"], edicao["numero_anilha"], edicao["ano_anilha"], edicao["passaro_id"]))
                cur.execute("UPDATE passaros_edicoes SET status = 'aprovado' WHERE id = %s", (edicao_id,))
            else:
                edicao = conn.execute(
                    "SELECT * FROM passaros_edicoes WHERE id = ? AND status = 'pendente'",
                    (edicao_id,)
                ).fetchone()
                if not edicao:
                    raise ValueError("Edição não encontrada ou já processada.")
                
                conn.execute("""
                    UPDATE passaros SET 
                        nome = ?, sigla_criador = ?, numero_criador = ?, numero_anilha = ?, ano_anilha = ?
                    WHERE id = ?
                """, (edicao["nome"], edicao["sigla_criador"], edicao["numero_criador"], edicao["numero_anilha"], edicao["ano_anilha"], edicao["passaro_id"]))
                conn.execute("UPDATE passaros_edicoes SET status = 'aprovado' WHERE id = ?", (edicao_id,))

    def rejeitar_edicao_passaro(self, edicao_id):
        with self._conexao() as conn:
            if self.usar_postgres:
                cur = conn.cursor()
                cur.execute("UPDATE passaros_edicoes SET status = 'rejeitado' WHERE id = %s AND status = 'pendente'", (edicao_id,))
            else:
                conn.execute("UPDATE passaros_edicoes SET status = 'rejeitado' WHERE id = ? AND status = 'pendente'", (edicao_id,))

    # ================================================================
    # RESULTADOS
    # ================================================================
    def salvar_resultado_inscricao(self, inscricao_id, notas, classificacao=None):
        with self._conexao() as conn:
            media = sum(notas) / len(notas) if notas else 0
            
            if self.usar_postgres:
                cur = conn.cursor(cursor_factory=RealDictCursor)
                cur.execute("SELECT id FROM resultados WHERE inscricao_id = %s", (inscricao_id,))
                existe = cur.fetchone()
                
                if existe:
                    cur.execute("""
                        UPDATE resultados SET 
                            nota1 = %s, nota2 = %s, nota3 = %s, nota4 = %s, nota5 = %s,
                            media = %s, classificacao = %s
                        WHERE inscricao_id = %s
                    """, (*notas, media, classificacao, inscricao_id))
                else:
                    cur.execute("""
                        INSERT INTO resultados 
                        (inscricao_id, nota1, nota2, nota3, nota4, nota5, media, classificacao, criado_em)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """, (inscricao_id, *notas, media, classificacao, datetime.datetime.now().isoformat()))
            else:
                existe = conn.execute("SELECT id FROM resultados WHERE inscricao_id = ?", (inscricao_id,)).fetchone()
                if existe:
                    conn.execute("""
                        UPDATE resultados SET 
                            nota1 = ?, nota2 = ?, nota3 = ?, nota4 = ?, nota5 = ?,
                            media = ?, classificacao = ?
                        WHERE inscricao_id = ?
                    """, (*notas, media, classificacao, inscricao_id))
                else:
                    conn.execute("""
                        INSERT INTO resultados 
                        (inscricao_id, nota1, nota2, nota3, nota4, nota5, media, classificacao, criado_em)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """, (inscricao_id, *notas, media, classificacao, datetime.datetime.now().isoformat()))
            
            self._atualizar_ranking(inscricao_id)

    def _calcular_pontos(self, classificacao):
        if classificacao is None or classificacao <= 0:
            return 0
        if classificacao > 30:
            return 0
        return 31 - classificacao

    def _atualizar_ranking(self, inscricao_id):
        with self._conexao() as conn:
            if self.usar_postgres:
                cur = conn.cursor(cursor_factory=RealDictCursor)
                cur.execute("""
                    SELECT i.id, i.etapa_id, i.passaro_id, p.socio_id, r.classificacao
                    FROM inscricoes i
                    JOIN passaros p ON p.id = i.passaro_id
                    JOIN resultados r ON r.inscricao_id = i.id
                    WHERE i.id = %s
                """, (inscricao_id,))
                insc = cur.fetchone()
            else:
                row = conn.execute("""
                    SELECT i.id, i.etapa_id, i.passaro_id, p.socio_id, r.classificacao
                    FROM inscricoes i
                    JOIN passaros p ON p.id = i.passaro_id
                    JOIN resultados r ON r.inscricao_id = i.id
                    WHERE i.id = ?
                """, (inscricao_id,)).fetchone()
                insc = dict(row) if row else None
            
            if not insc:
                return
            
            pontos = self._calcular_pontos(insc["classificacao"])
            
            if self.usar_postgres:
                cur.execute("""
                    INSERT INTO ranking_geral (socio_id, passaro_id, etapa_id, pontos, classificacao, criado_em)
                    VALUES (%s, %s, %s, %s, %s, %s)
                    ON CONFLICT (socio_id, passaro_id, etapa_id) DO UPDATE SET
                        pontos = EXCLUDED.pontos,
                        classificacao = EXCLUDED.classificacao,
                        criado_em = EXCLUDED.criado_em
                """, (insc["socio_id"], insc["passaro_id"], insc["etapa_id"], pontos, insc["classificacao"], datetime.datetime.now().isoformat()))
            else:
                conn.execute("""
                    INSERT OR REPLACE INTO ranking_geral (socio_id, passaro_id, etapa_id, pontos, classificacao, criado_em)
                    VALUES (?, ?, ?, ?, ?, ?)
                """, (insc["socio_id"], insc["passaro_id"], insc["etapa_id"], pontos, insc["classificacao"], datetime.datetime.now().isoformat()))

    def obter_resultados_etapa(self, etapa_id):
        with self._conexao() as conn:
            if self.usar_postgres:
                cur = conn.cursor(cursor_factory=RealDictCursor)
                cur.execute("""
                    SELECT 
                        r.id AS resultado_id,
                        r.nota1, r.nota2, r.nota3, r.nota4, r.nota5,
                        r.media,
                        r.classificacao,
                        i.id AS inscricao_id,
                        i.ordem,
                        p.id AS passaro_id,
                        p.nome AS passaro_nome,
                        p.codigo_ave,
                        s.id AS socio_id,
                        s.nome AS socio_nome
                    FROM resultados r
                    JOIN inscricoes i ON i.id = r.inscricao_id
                    JOIN passaros p ON p.id = i.passaro_id
                    JOIN socios s ON s.id = p.socio_id
                    WHERE i.etapa_id = %s
                    ORDER BY r.classificacao ASC NULLS LAST
                """, (etapa_id,))
                return cur.fetchall()
            else:
                rows = conn.execute("""
                    SELECT 
                        r.id AS resultado_id,
                        r.nota1, r.nota2, r.nota3, r.nota4, r.nota5,
                        r.media,
                        r.classificacao,
                        i.id AS inscricao_id,
                        i.ordem,
                        p.id AS passaro_id,
                        p.nome AS passaro_nome,
                        p.codigo_ave,
                        s.id AS socio_id,
                        s.nome AS socio_nome
                    FROM resultados r
                    JOIN inscricoes i ON i.id = r.inscricao_id
                    JOIN passaros p ON p.id = i.passaro_id
                    JOIN socios s ON s.id = p.socio_id
                    WHERE i.etapa_id = ?
                    ORDER BY r.classificacao ASC NULLS LAST
                """, (etapa_id,)).fetchall()
                return [dict(r) for r in rows]

    # ================================================================
    # RESULTADOS IMPORTADOS (COM MÚLTIPLOS FORMATOS DE DATA)
    # ================================================================
    def listar_resultados_sistema(self, clube_sigla=None, etapa_nome=None, data_etapa=None):
        """Lista resultados de TODOS os clubes (compartilhado no sistema), com filtros opcionais
        por sigla do clube, nome da etapa/torneio (busca parcial) e data exata."""
        with self._conexao() as conn:
            condicoes = []
            params = []
            if clube_sigla:
                condicoes.append("c.sigla = " + ("%s" if self.usar_postgres else "?"))
                params.append(clube_sigla.strip().upper())
            if etapa_nome:
                condicoes.append(("ri.torneio_nome ILIKE " if self.usar_postgres else "ri.torneio_nome LIKE ") + ("%s" if self.usar_postgres else "?"))
                params.append(f"%{etapa_nome.strip()}%")
            if data_etapa:
                condicoes.append("ri.data_etapa = " + ("%s" if self.usar_postgres else "?"))
                params.append(data_etapa)
            where = ("WHERE " + " AND ".join(condicoes)) if condicoes else ""

            sql = f"""
                SELECT ri.torneio_nome, ri.categoria, ri.data_etapa, ri.clube_id,
                       c.nome AS clube_nome, c.sigla AS clube_sigla,
                       COUNT(*) as total_inscritos
                FROM resultados_importados ri
                LEFT JOIN clubes c ON c.id = ri.clube_id
                {where}
                GROUP BY ri.torneio_nome, ri.categoria, ri.data_etapa, ri.clube_id, c.nome, c.sigla
                ORDER BY ri.data_etapa DESC
            """
            if self.usar_postgres:
                cur = conn.cursor(cursor_factory=RealDictCursor)
                cur.execute(sql, tuple(params))
                return cur.fetchall()
            else:
                rows = conn.execute(sql, tuple(params)).fetchall()
                return [dict(r) for r in rows]

    def resultado_pertence_ao_clube(self, torneio_nome, data_etapa, categoria, clube_id):
        """Confirma que a etapa importada (torneio_nome/data/categoria) pertence ao clube informado."""
        with self._conexao() as conn:
            if self.usar_postgres:
                cur = conn.cursor()
                cur.execute("""
                    SELECT 1 FROM resultados_importados 
                    WHERE torneio_nome = %s AND data_etapa = %s AND categoria = %s AND clube_id = %s LIMIT 1
                """, (torneio_nome, data_etapa, categoria, clube_id))
                return cur.fetchone() is not None
            else:
                row = conn.execute("""
                    SELECT 1 FROM resultados_importados 
                    WHERE torneio_nome = ? AND data_etapa = ? AND categoria = ? AND clube_id = ? LIMIT 1
                """, (torneio_nome, data_etapa, categoria, clube_id)).fetchone()
                return row is not None

    def importar_resultado_etapa(self, torneio_nome, categoria, data_etapa, resultados, clube_id=None):
        """Importa resultados de uma etapa, vinculando ao torneio por nome (restrito ao clube quando informado)."""
        with self._conexao() as conn:
            # Busca o torneio_id pelo nome (com fallback), restrito ao clube do admin que está importando
            torneio_id = None
            if self.usar_postgres:
                cur = conn.cursor(cursor_factory=RealDictCursor)
                if clube_id is not None:
                    cur.execute("SELECT id FROM torneios WHERE nome = %s AND clube_id = %s", (torneio_nome, clube_id))
                else:
                    cur.execute("SELECT id FROM torneios WHERE nome = %s", (torneio_nome,))
                torneio = cur.fetchone()
                if torneio:
                    torneio_id = torneio["id"]
                else:
                    if clube_id is not None:
                        cur.execute("SELECT id FROM torneios WHERE nome ILIKE %s AND clube_id = %s", (f"%{torneio_nome}%", clube_id))
                    else:
                        cur.execute("SELECT id FROM torneios WHERE nome ILIKE %s", (f"%{torneio_nome}%",))
                    torneio = cur.fetchone()
                    if torneio:
                        torneio_id = torneio["id"]
                        print(f"⚠️ Torneio encontrado por ILIKE: {torneio_nome} -> ID {torneio_id}")
            else:
                if clube_id is not None:
                    row = conn.execute("SELECT id FROM torneios WHERE nome = ? AND clube_id = ?", (torneio_nome, clube_id)).fetchone()
                else:
                    row = conn.execute("SELECT id FROM torneios WHERE nome = ?", (torneio_nome,)).fetchone()
                if row:
                    torneio_id = row["id"]
                else:
                    if clube_id is not None:
                        row = conn.execute("SELECT id FROM torneios WHERE nome LIKE ? AND clube_id = ?", (f"%{torneio_nome}%", clube_id)).fetchone()
                    else:
                        row = conn.execute("SELECT id FROM torneios WHERE nome LIKE ?", (f"%{torneio_nome}%",)).fetchone()
                    if row:
                        torneio_id = row["id"]
                        print(f"⚠️ Torneio encontrado por LIKE: {torneio_nome} -> ID {torneio_id}")
            
            if torneio_id is None:
                print(f"❌ Torneio não encontrado para: {torneio_nome}")

            # Deriva o clube a partir do torneio encontrado (evita colidir/apagar
            # resultados de outro clube que tenha um torneio com nome igual)
            clube_id_resultado = clube_id
            
            # ================================================================
            # BUSCA A ETAPA POR NOME E DATA (TENTANDO VÁRIOS FORMATOS)
            # ================================================================
            etapa_id = None
            
            # Lista de formatos de data para tentar
            formatos_data = [
                data_etapa,  # Formato original
            ]
            
            # Tenta converter data_etapa para diferentes formatos
            if '/' in data_etapa:
                partes = data_etapa.split('/')
                if len(partes) == 3:
                    formatos_data.append(f"{partes[2]}-{partes[1]}-{partes[0]}")
                    formatos_data.append(f"{partes[2]}/{partes[1]}/{partes[0]}")
            
            if '-' in data_etapa:
                partes = data_etapa.split('-')
                if len(partes) == 3:
                    formatos_data.append(f"{partes[2]}/{partes[1]}/{partes[0]}")
            
            # Tenta cada formato
            for data_tentativa in formatos_data:
                if self.usar_postgres:
                    cur.execute("""
                        SELECT id FROM etapas 
                        WHERE torneio_id = %s AND nome = %s AND data_etapa = %s AND categoria = %s
                    """, (torneio_id, torneio_nome, data_tentativa, categoria))
                    etapa = cur.fetchone()
                else:
                    row = conn.execute("""
                        SELECT id FROM etapas 
                        WHERE torneio_id = ? AND nome = ? AND data_etapa = ? AND categoria = ?
                    """, (torneio_id, torneio_nome, data_tentativa, categoria)).fetchone()
                    etapa = dict(row) if row else None
                
                if etapa:
                    etapa_id = etapa["id"] if self.usar_postgres else etapa["id"]
                    print(f"✅ Etapa encontrada com data: {data_tentativa}")
                    break
            
            # Se não encontrou com os formatos, tenta buscar por nome e categoria apenas
            if etapa_id is None:
                if self.usar_postgres:
                    cur.execute("""
                        SELECT id FROM etapas 
                        WHERE torneio_id = %s AND nome = %s AND categoria = %s
                    """, (torneio_id, torneio_nome, categoria))
                    etapa = cur.fetchone()
                else:
                    row = conn.execute("""
                        SELECT id FROM etapas 
                        WHERE torneio_id = ? AND nome = ? AND categoria = ?
                    """, (torneio_id, torneio_nome, categoria)).fetchone()
                    etapa = dict(row) if row else None
                
                if etapa:
                    etapa_id = etapa["id"] if self.usar_postgres else etapa["id"]
                    print(f"⚠️ Etapa encontrada por nome/categoria (data ignorada): {torneio_nome}")
            
            if etapa_id is None:
                print(f"❌ Etapa não encontrada para: {torneio_nome} - {data_etapa}")
            
            # ================================================================
            # INSERE OS RESULTADOS
            # ================================================================
            if self.usar_postgres:
                cur = conn.cursor()
                cur.execute("""
                    DELETE FROM resultados_importados 
                    WHERE torneio_nome = %s AND data_etapa = %s AND categoria = %s
                    AND (clube_id = %s OR (clube_id IS NULL AND %s IS NULL))
                """, (torneio_nome, data_etapa, categoria, clube_id_resultado, clube_id_resultado))
                
                for r in resultados:
                    cur.execute("""
                        INSERT INTO resultados_importados 
                        (torneio_id, torneio_nome, categoria, data_etapa, posicao, passaro_nome, anilha, 
                         proprietario, tempo_eliminatoria, tempo, pontos, clube_id, criado_em)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """, (
                        torneio_id, torneio_nome, categoria, data_etapa, r["posicao"], r["passaro_nome"], 
                        r["anilha"], r["proprietario"], r.get("tempo_eliminatoria", ""), r.get("tempo", ""), 
                        r["pontos"], clube_id_resultado, datetime.datetime.now().isoformat()
                    ))
            else:
                conn.execute("""
                    DELETE FROM resultados_importados 
                    WHERE torneio_nome = ? AND data_etapa = ? AND categoria = ?
                    AND (clube_id = ? OR (clube_id IS NULL AND ? IS NULL))
                """, (torneio_nome, data_etapa, categoria, clube_id_resultado, clube_id_resultado))
                
                for r in resultados:
                    conn.execute("""
                        INSERT INTO resultados_importados 
                        (torneio_id, torneio_nome, categoria, data_etapa, posicao, passaro_nome, anilha, 
                         proprietario, tempo_eliminatoria, tempo, pontos, clube_id, criado_em)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """, (
                        torneio_id, torneio_nome, categoria, data_etapa, r["posicao"], r["passaro_nome"], 
                        r["anilha"], r["proprietario"], r.get("tempo_eliminatoria", ""), r.get("tempo", ""), 
                        r["pontos"], clube_id_resultado, datetime.datetime.now().isoformat()
                    ))
            
            # ================================================================
            # POPULA A RANKING_GERAL COM OS RESULTADOS IMPORTADOS
            # ================================================================
            if etapa_id:
                for r in resultados:
                    # Busca o passaro_id pela anilha
                    if self.usar_postgres:
                        cur.execute("SELECT id, socio_id FROM passaros WHERE codigo_ave = %s", (r["anilha"],))
                        passaro = cur.fetchone()
                    else:
                        row = conn.execute("SELECT id, socio_id FROM passaros WHERE codigo_ave = ?", (r["anilha"],)).fetchone()
                        passaro = dict(row) if row else None
                    
                    if passaro:
                        passaro_id = passaro["id"] if self.usar_postgres else passaro["id"]
                        socio_id = passaro["socio_id"] if self.usar_postgres else passaro["socio_id"]
                        
                        if self.usar_postgres:
                            cur.execute("""
                                SELECT id FROM ranking_geral 
                                WHERE passaro_id = %s AND etapa_id = %s
                            """, (passaro_id, etapa_id))
                            exists = cur.fetchone()
                            
                            if not exists:
                                cur.execute("""
                                    INSERT INTO ranking_geral (socio_id, passaro_id, etapa_id, pontos, classificacao, criado_em)
                                    VALUES (%s, %s, %s, %s, %s, %s)
                                """, (socio_id, passaro_id, etapa_id, r["pontos"], r["posicao"], datetime.datetime.now().isoformat()))
                        else:
                            exists = conn.execute("""
                                SELECT id FROM ranking_geral 
                                WHERE passaro_id = ? AND etapa_id = ?
                            """, (passaro_id, etapa_id)).fetchone()
                            
                            if not exists:
                                conn.execute("""
                                    INSERT INTO ranking_geral (socio_id, passaro_id, etapa_id, pontos, classificacao, criado_em)
                                    VALUES (?, ?, ?, ?, ?, ?)
                                """, (socio_id, passaro_id, etapa_id, r["pontos"], r["posicao"], datetime.datetime.now().isoformat()))
                
                conn.commit()
                print(f"✅ Ranking geral atualizado com {len(resultados)} resultados da etapa {torneio_nome}")
        
        return True

    def importar_csv_resultado(self, arquivo_csv, torneio_nome, categoria, data_etapa, clube_id=None):
        import re
        resultados = []
        
        with open(arquivo_csv, 'r', encoding='utf-8-sig') as f:
            linhas = [l.strip() for l in f.readlines() if l.strip()]
        
        inicio = 0
        for i, linha in enumerate(linhas):
            if 'Posição' in linha or 'Posicao' in linha:
                inicio = i + 1
                break
        if inicio == 0:
            inicio = 3
        
        for linha in linhas[inicio:]:
            if not linha:
                continue
            partes = [p.strip() for p in linha.split(';')]
            if len(partes) < 5:
                continue
            
            pos_str = re.sub(r'[°º]', '', partes[0])
            try:
                posicao = int(pos_str)
            except:
                continue
            
            passaro_nome = partes[2] if len(partes) > 2 else ""
            if not passaro_nome:
                continue
            
            anilha = partes[3] if len(partes) > 3 and partes[3] else "SEM ANILHA"
            proprietario = partes[1] if len(partes) > 1 and partes[1] else "SEM PROPRIETÁRIO"
            tempo = partes[4] if len(partes) > 4 and partes[4] else "00:00:000"
            
            pontos = 0
            if len(partes) > 5:
                try:
                    pontos = int(partes[5])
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
            raise ValueError("Nenhum dado válido encontrado no arquivo.")
        
        return self.importar_resultado_etapa(torneio_nome, categoria, data_etapa, resultados, clube_id=clube_id)

    def listar_etapas_importadas(self, clube_id, categoria=None):
        with self._conexao() as conn:
            if self.usar_postgres:
                cur = conn.cursor(cursor_factory=RealDictCursor)
                if categoria:
                    cur.execute("""
                        SELECT torneio_nome, categoria, data_etapa, 
                               COUNT(*) as total_inscritos,
                               MIN(posicao) as primeiro,
                               MAX(pontos) as max_pontos,
                               STRING_AGG(DISTINCT proprietario, ', ') as proprietarios
                        FROM resultados_importados
                        WHERE categoria = %s AND clube_id = %s
                        GROUP BY torneio_nome, categoria, data_etapa
                        ORDER BY data_etapa DESC
                    """, (categoria, clube_id))
                else:
                    cur.execute("""
                        SELECT torneio_nome, categoria, data_etapa, 
                               COUNT(*) as total_inscritos,
                               MIN(posicao) as primeiro,
                               MAX(pontos) as max_pontos,
                               STRING_AGG(DISTINCT proprietario, ', ') as proprietarios
                        FROM resultados_importados
                        WHERE clube_id = %s
                        GROUP BY torneio_nome, categoria, data_etapa
                        ORDER BY data_etapa DESC
                    """, (clube_id,))
                return cur.fetchall()
            else:
                if categoria:
                    rows = conn.execute("""
                        SELECT torneio_nome, categoria, data_etapa, 
                               COUNT(*) as total_inscritos,
                               MIN(posicao) as primeiro,
                               MAX(pontos) as max_pontos,
                               GROUP_CONCAT(DISTINCT proprietario) as proprietarios
                        FROM resultados_importados
                        WHERE categoria = ? AND clube_id = ?
                        GROUP BY torneio_nome, categoria, data_etapa
                        ORDER BY data_etapa DESC
                    """, (categoria, clube_id)).fetchall()
                else:
                    rows = conn.execute("""
                        SELECT torneio_nome, categoria, data_etapa, 
                               COUNT(*) as total_inscritos,
                               MIN(posicao) as primeiro,
                               MAX(pontos) as max_pontos,
                               GROUP_CONCAT(DISTINCT proprietario) as proprietarios
                        FROM resultados_importados
                        WHERE clube_id = ?
                        GROUP BY torneio_nome, categoria, data_etapa
                        ORDER BY data_etapa DESC
                    """, (clube_id,)).fetchall()
                return [dict(r) for r in rows]

    def obter_resultado_etapa_importado(self, torneio_nome, data_etapa, categoria):
        with self._conexao() as conn:
            if self.usar_postgres:
                cur = conn.cursor(cursor_factory=RealDictCursor)
                cur.execute("""
                    SELECT posicao, passaro_nome, anilha, proprietario, 
                           tempo_eliminatoria, tempo, pontos
                    FROM resultados_importados
                    WHERE torneio_nome = %s AND data_etapa = %s AND categoria = %s
                    ORDER BY posicao ASC
                """, (torneio_nome, data_etapa, categoria))
                return cur.fetchall()
            else:
                rows = conn.execute("""
                    SELECT posicao, passaro_nome, anilha, proprietario, 
                           tempo_eliminatoria, tempo, pontos
                    FROM resultados_importados
                    WHERE torneio_nome = ? AND data_etapa = ? AND categoria = ?
                    ORDER BY posicao ASC
                """, (torneio_nome, data_etapa, categoria)).fetchall()
                return [dict(r) for r in rows]

    # ================================================================
    # RANKING POR TORNEIO (SÓ ETAPAS FINALIZADAS)
    # ================================================================
    def obter_ranking_por_torneio(self, torneio_id, categoria=None):
        """
        Retorna o ranking de um campeonato específico usando a tabela ranking_geral.
        Soma apenas os pontos das etapas FINALIZADAS que pertencem ao torneio_id.
        """
        try:
            with self._conexao() as conn:
                if self.usar_postgres:
                    cur = conn.cursor(cursor_factory=RealDictCursor)
                    cur.execute("SELECT id FROM etapas WHERE torneio_id = %s AND finalizada = 1", (torneio_id,))
                    etapas_ids = [row["id"] for row in cur.fetchall()]
                else:
                    rows = conn.execute("SELECT id FROM etapas WHERE torneio_id = ? AND finalizada = 1", (torneio_id,)).fetchall()
                    etapas_ids = [row["id"] for row in rows]
                
                if not etapas_ids:
                    return []
                
                if self.usar_postgres:
                    cur = conn.cursor(cursor_factory=RealDictCursor)
                    
                    if categoria:
                        cur.execute("""
                            SELECT 
                                rg.passaro_id,
                                p.nome as passaro_nome,
                                p.codigo_ave as anilha,
                                s.nome as proprietario,
                                SUM(rg.pontos) as total_pontos,
                                COUNT(rg.etapa_id) as etapas_participadas
                            FROM ranking_geral rg
                            JOIN passaros p ON p.id = rg.passaro_id
                            JOIN socios s ON s.id = rg.socio_id
                            JOIN etapas e ON e.id = rg.etapa_id
                            WHERE rg.etapa_id = ANY(%s)
                            AND e.categoria = %s
                            GROUP BY rg.passaro_id, p.nome, p.codigo_ave, s.nome
                            HAVING SUM(rg.pontos) > 0
                            ORDER BY total_pontos DESC
                        """, (etapas_ids, categoria))
                    else:
                        cur.execute("""
                            SELECT 
                                rg.passaro_id,
                                p.nome as passaro_nome,
                                p.codigo_ave as anilha,
                                s.nome as proprietario,
                                SUM(rg.pontos) as total_pontos,
                                COUNT(rg.etapa_id) as etapas_participadas
                            FROM ranking_geral rg
                            JOIN passaros p ON p.id = rg.passaro_id
                            JOIN socios s ON s.id = rg.socio_id
                            JOIN etapas e ON e.id = rg.etapa_id
                            WHERE rg.etapa_id = ANY(%s)
                            GROUP BY rg.passaro_id, p.nome, p.codigo_ave, s.nome
                            HAVING SUM(rg.pontos) > 0
                            ORDER BY total_pontos DESC
                        """, (etapas_ids,))
                    
                    return cur.fetchall()
                else:
                    # SQLite - placeholders parametrizados (nunca colar valores direto na query)
                    placeholders = ','.join('?' for _ in etapas_ids)
                    
                    if categoria:
                        rows = conn.execute(f"""
                            SELECT 
                                rg.passaro_id,
                                p.nome as passaro_nome,
                                p.codigo_ave as anilha,
                                s.nome as proprietario,
                                SUM(rg.pontos) as total_pontos,
                                COUNT(rg.etapa_id) as etapas_participadas
                            FROM ranking_geral rg
                            JOIN passaros p ON p.id = rg.passaro_id
                            JOIN socios s ON s.id = rg.socio_id
                            JOIN etapas e ON e.id = rg.etapa_id
                            WHERE rg.etapa_id IN ({placeholders})
                            AND e.categoria = ?
                            GROUP BY rg.passaro_id, p.nome, p.codigo_ave, s.nome
                            HAVING SUM(rg.pontos) > 0
                            ORDER BY total_pontos DESC
                        """, (*etapas_ids, categoria)).fetchall()
                    else:
                        rows = conn.execute(f"""
                            SELECT 
                                rg.passaro_id,
                                p.nome as passaro_nome,
                                p.codigo_ave as anilha,
                                s.nome as proprietario,
                                SUM(rg.pontos) as total_pontos,
                                COUNT(rg.etapa_id) as etapas_participadas
                            FROM ranking_geral rg
                            JOIN passaros p ON p.id = rg.passaro_id
                            JOIN socios s ON s.id = rg.socio_id
                            JOIN etapas e ON e.id = rg.etapa_id
                            WHERE rg.etapa_id IN ({placeholders})
                            GROUP BY rg.passaro_id, p.nome, p.codigo_ave, s.nome
                            HAVING SUM(rg.pontos) > 0
                            ORDER BY total_pontos DESC
                        """, tuple(etapas_ids)).fetchall()
                    
                    return [dict(r) for r in rows]
        except Exception as e:
            print(f"Erro no ranking por torneio: {e}")
            return []

    # ================================================================
    # ATUALIZAR RANKING GERAL POR TORNEIO
    # ================================================================
    def atualizar_ranking_geral_por_torneio(self, torneio_id):
        """
        Atualiza a tabela ranking_geral para um torneio específico.
        Recria o ranking apenas com as etapas FINALIZADAS.
        """
        count = 0
        try:
            with self._conexao() as conn:
                if self.usar_postgres:
                    cur = conn.cursor(cursor_factory=RealDictCursor)
                    cur.execute("""
                        SELECT id FROM etapas 
                        WHERE torneio_id = %s AND finalizada = 1
                    """, (torneio_id,))
                    etapas_ids = [row["id"] for row in cur.fetchall()]
                else:
                    rows = conn.execute("""
                        SELECT id FROM etapas 
                        WHERE torneio_id = ? AND finalizada = 1
                    """, (torneio_id,)).fetchall()
                    etapas_ids = [row["id"] for row in rows]
                
                if not etapas_ids:
                    return 0
                
                if self.usar_postgres:
                    cur.execute("DELETE FROM ranking_geral WHERE etapa_id = ANY(%s)", (etapas_ids,))
                else:
                    placeholders = ','.join('?' for _ in etapas_ids)
                    conn.execute(f"DELETE FROM ranking_geral WHERE etapa_id IN ({placeholders})", tuple(etapas_ids))
                
                if self.usar_postgres:
                    cur.execute("""
                        SELECT 
                            ri.id as resultado_id,
                            ri.torneio_nome,
                            ri.data_etapa,
                            ri.categoria,
                            ri.posicao,
                            ri.pontos,
                            ri.anilha,
                            p.id as passaro_id,
                            p.socio_id,
                            e.id as etapa_id
                        FROM resultados_importados ri
                        JOIN passaros p ON p.codigo_ave = ri.anilha
                        JOIN etapas e ON e.nome = ri.torneio_nome AND e.data_etapa = ri.data_etapa AND e.categoria = ri.categoria
                        WHERE e.torneio_id = %s AND e.finalizada = 1
                    """, (torneio_id,))
                    pendentes = cur.fetchall()
                    
                    for r in pendentes:
                        cur.execute("""
                            INSERT INTO ranking_geral (socio_id, passaro_id, etapa_id, pontos, classificacao, criado_em)
                            VALUES (%s, %s, %s, %s, %s, %s)
                        """, (r["socio_id"], r["passaro_id"], r["etapa_id"], r["pontos"], r["posicao"], datetime.datetime.now().isoformat()))
                        count += 1
                    
                    conn.commit()
                else:
                    rows = conn.execute("""
                        SELECT 
                            ri.id as resultado_id,
                            ri.torneio_nome,
                            ri.data_etapa,
                            ri.categoria,
                            ri.posicao,
                            ri.pontos,
                            ri.anilha,
                            p.id as passaro_id,
                            p.socio_id,
                            e.id as etapa_id
                        FROM resultados_importados ri
                        JOIN passaros p ON p.codigo_ave = ri.anilha
                        JOIN etapas e ON e.nome = ri.torneio_nome AND e.data_etapa = ri.data_etapa AND e.categoria = ri.categoria
                        WHERE e.torneio_id = ? AND e.finalizada = 1
                    """, (torneio_id,)).fetchall()
                    
                    for r in rows:
                        conn.execute("""
                            INSERT INTO ranking_geral (socio_id, passaro_id, etapa_id, pontos, classificacao, criado_em)
                            VALUES (?, ?, ?, ?, ?, ?)
                        """, (r["socio_id"], r["passaro_id"], r["etapa_id"], r["pontos"], r["posicao"], datetime.datetime.now().isoformat()))
                        count += 1
                    
                    conn.commit()
        except Exception as e:
            print(f"Erro ao atualizar ranking por torneio: {e}")
        return count

    # ================================================================
    # ATUALIZAR RANKING GERAL (TODOS OS TORNEIOS)
    # ================================================================
    def atualizar_ranking_geral(self):
        """Atualiza a tabela ranking_geral a partir dos resultados_importados (todas as etapas finalizadas)."""
        count = 0
        try:
            with self._conexao() as conn:
                if self.usar_postgres:
                    cur = conn.cursor(cursor_factory=RealDictCursor)
                    cur.execute("SELECT id FROM etapas WHERE finalizada = 1")
                    etapas_ids = [row["id"] for row in cur.fetchall()]
                    
                    if etapas_ids:
                        cur.execute("DELETE FROM ranking_geral WHERE etapa_id = ANY(%s)", (etapas_ids,))
                        
                        cur.execute("""
                            SELECT 
                                ri.id as resultado_id,
                                ri.torneio_nome,
                                ri.data_etapa,
                                ri.categoria,
                                ri.posicao,
                                ri.pontos,
                                ri.anilha,
                                p.id as passaro_id,
                                p.socio_id,
                                e.id as etapa_id
                            FROM resultados_importados ri
                            JOIN passaros p ON p.codigo_ave = ri.anilha
                            JOIN etapas e ON e.nome = ri.torneio_nome AND e.data_etapa = ri.data_etapa AND e.categoria = ri.categoria
                            WHERE e.finalizada = 1
                        """)
                        pendentes = cur.fetchall()
                        
                        for r in pendentes:
                            cur.execute("""
                                INSERT INTO ranking_geral (socio_id, passaro_id, etapa_id, pontos, classificacao, criado_em)
                                VALUES (%s, %s, %s, %s, %s, %s)
                            """, (r["socio_id"], r["passaro_id"], r["etapa_id"], r["pontos"], r["posicao"], datetime.datetime.now().isoformat()))
                            count += 1
                        
                        conn.commit()
                else:
                    rows = conn.execute("SELECT id FROM etapas WHERE finalizada = 1").fetchall()
                    etapas_ids = [row["id"] for row in rows]
                    
                    if etapas_ids:
                        placeholders = ','.join('?' for _ in etapas_ids)
                        conn.execute(f"DELETE FROM ranking_geral WHERE etapa_id IN ({placeholders})", tuple(etapas_ids))
                        
                        rows = conn.execute("""
                            SELECT 
                                ri.id as resultado_id,
                                ri.torneio_nome,
                                ri.data_etapa,
                                ri.categoria,
                                ri.posicao,
                                ri.pontos,
                                ri.anilha,
                                p.id as passaro_id,
                                p.socio_id,
                                e.id as etapa_id
                            FROM resultados_importados ri
                            JOIN passaros p ON p.codigo_ave = ri.anilha
                            JOIN etapas e ON e.nome = ri.torneio_nome AND e.data_etapa = ri.data_etapa AND e.categoria = ri.categoria
                            WHERE e.finalizada = 1
                        """).fetchall()
                        
                        for r in rows:
                            conn.execute("""
                                INSERT INTO ranking_geral (socio_id, passaro_id, etapa_id, pontos, classificacao, criado_em)
                                VALUES (?, ?, ?, ?, ?, ?)
                            """, (r["socio_id"], r["passaro_id"], r["etapa_id"], r["pontos"], r["posicao"], datetime.datetime.now().isoformat()))
                            count += 1
                        
                        conn.commit()
        except Exception as e:
            print(f"Erro ao atualizar ranking geral: {e}")
        return count

    def obter_categorias_disponiveis(self, clube_id):
        try:
            with self._conexao() as conn:
                if self.usar_postgres:
                    cur = conn.cursor(cursor_factory=RealDictCursor)
                    cur.execute("SELECT DISTINCT categoria FROM resultados_importados WHERE clube_id = %s ORDER BY categoria", (clube_id,))
                    return [row["categoria"] for row in cur.fetchall()]
                else:
                    rows = conn.execute("SELECT DISTINCT categoria FROM resultados_importados WHERE clube_id = ? ORDER BY categoria", (clube_id,)).fetchall()
                    return [r["categoria"] for r in rows]
        except:
            return []

    def exportar_inscritos_para_excel(self, torneio_nome, data_etapa, categoria):
        with self._conexao() as conn:
            if self.usar_postgres:
                cur = conn.cursor(cursor_factory=RealDictCursor)
                cur.execute("""
                    SELECT passaro_nome, anilha, proprietario
                    FROM resultados_importados
                    WHERE torneio_nome = %s AND data_etapa = %s AND categoria = %s
                    ORDER BY posicao ASC
                """, (torneio_nome, data_etapa, categoria))
                return cur.fetchall()
            else:
                rows = conn.execute("""
                    SELECT passaro_nome, anilha, proprietario
                    FROM resultados_importados
                    WHERE torneio_nome = ? AND data_etapa = ? AND categoria = ?
                    ORDER BY posicao ASC
                """, (torneio_nome, data_etapa, categoria)).fetchall()
                return [dict(r) for r in rows]

    def excluir_etapa_importada(self, torneio_nome, data_etapa, categoria, clube_id=None):
        with self._conexao() as conn:
            if self.usar_postgres:
                cur = conn.cursor()
                if clube_id is not None:
                    cur.execute("DELETE FROM resultados_importados WHERE torneio_nome = %s AND data_etapa = %s AND categoria = %s AND clube_id = %s",
                               (torneio_nome, data_etapa, categoria, clube_id))
                else:
                    cur.execute("DELETE FROM resultados_importados WHERE torneio_nome = %s AND data_etapa = %s AND categoria = %s",
                               (torneio_nome, data_etapa, categoria))
            else:
                if clube_id is not None:
                    conn.execute("DELETE FROM resultados_importados WHERE torneio_nome = ? AND data_etapa = ? AND categoria = ? AND clube_id = ?",
                               (torneio_nome, data_etapa, categoria, clube_id))
                else:
                    conn.execute("DELETE FROM resultados_importados WHERE torneio_nome = ? AND data_etapa = ? AND categoria = ?",
                               (torneio_nome, data_etapa, categoria))
            return True

    def editar_resultado_etapa(self, torneio_nome, data_etapa, categoria, resultados, clube_id=None):
        self.excluir_etapa_importada(torneio_nome, data_etapa, categoria, clube_id=clube_id)
        return self.importar_resultado_etapa(torneio_nome, categoria, data_etapa, resultados, clube_id=clube_id)

    def contar_resultados_importados(self):
        try:
            with self._conexao() as conn:
                if self.usar_postgres:
                    cur = conn.cursor(cursor_factory=RealDictCursor)
                    cur.execute("SELECT COUNT(*) as total FROM resultados_importados")
                    row = cur.fetchone()
                    return row["total"] if row else 0
                else:
                    row = conn.execute("SELECT COUNT(*) as total FROM resultados_importados").fetchone()
                    return row["total"] if row else 0
        except:
            return 0

    # ================================================================
    # CRIADORES
    # ================================================================
    def listar_criadores(self, clube_id, busca=None):
        with self._conexao() as conn:
            if self.usar_postgres:
                cur = conn.cursor(cursor_factory=RealDictCursor)
                if busca:
                    cur.execute("""
                        SELECT id, nome, criatorio, ddi, ddd, celular, whatsapp, email,
                               facebook, instagram, youtube
                        FROM socios 
                        WHERE exibir_dados = 1 AND aprovado = 1 AND clube_id = %s AND (nome ILIKE %s OR criatorio ILIKE %s)
                        ORDER BY nome ASC
                    """, (clube_id, f"%{busca}%", f"%{busca}%"))
                else:
                    cur.execute("""
                        SELECT id, nome, criatorio, ddi, ddd, celular, whatsapp, email,
                               facebook, instagram, youtube
                        FROM socios 
                        WHERE exibir_dados = 1 AND aprovado = 1 AND clube_id = %s
                        ORDER BY nome ASC
                    """, (clube_id,))
                return cur.fetchall()
            else:
                if busca:
                    rows = conn.execute("""
                        SELECT id, nome, criatorio, ddi, ddd, celular, whatsapp, email,
                               facebook, instagram, youtube
                        FROM socios 
                        WHERE exibir_dados = 1 AND aprovado = 1 AND clube_id = ? AND (nome LIKE ? OR criatorio LIKE ?)
                        ORDER BY nome ASC
                    """, (clube_id, f"%{busca}%", f"%{busca}%")).fetchall()
                else:
                    rows = conn.execute("""
                        SELECT id, nome, criatorio, ddi, ddd, celular, whatsapp, email,
                               facebook, instagram, youtube
                        FROM socios 
                        WHERE exibir_dados = 1 AND aprovado = 1 AND clube_id = ?
                        ORDER BY nome ASC
                    """, (clube_id,)).fetchall()
                return [dict(r) for r in rows]

    def obter_criador(self, socio_id, clube_id=None):
        """Se clube_id for informado, só retorna o criador se ele for do mesmo clube (isolamento entre clubes)."""
        with self._conexao() as conn:
            if self.usar_postgres:
                cur = conn.cursor(cursor_factory=RealDictCursor)
                if clube_id is not None:
                    cur.execute("""
                        SELECT id, nome, criatorio, ddi, ddd, celular, whatsapp, email,
                               facebook, instagram, youtube
                        FROM socios 
                        WHERE id = %s AND exibir_dados = 1 AND aprovado = 1 AND clube_id = %s
                    """, (socio_id, clube_id))
                else:
                    cur.execute("""
                        SELECT id, nome, criatorio, ddi, ddd, celular, whatsapp, email,
                               facebook, instagram, youtube
                        FROM socios 
                        WHERE id = %s AND exibir_dados = 1 AND aprovado = 1
                    """, (socio_id,))
                return cur.fetchone()
            else:
                if clube_id is not None:
                    row = conn.execute("""
                        SELECT id, nome, criatorio, ddi, ddd, celular, whatsapp, email,
                               facebook, instagram, youtube
                        FROM socios 
                        WHERE id = ? AND exibir_dados = 1 AND aprovado = 1 AND clube_id = ?
                    """, (socio_id, clube_id)).fetchone()
                else:
                    row = conn.execute("""
                        SELECT id, nome, criatorio, ddi, ddd, celular, whatsapp, email,
                               facebook, instagram, youtube
                        FROM socios 
                        WHERE id = ? AND exibir_dados = 1 AND aprovado = 1
                    """, (socio_id,)).fetchone()
                return dict(row) if row else None

    # ================================================================
    # INSCRIÇÕES DO SÓCIO
    # ================================================================
    def listar_inscricoes_do_socio_por_categoria(self, socio_id):
        with self._conexao() as conn:
            if self.usar_postgres:
                cur = conn.cursor(cursor_factory=RealDictCursor)
                cur.execute("""
                    SELECT 
                        i.id AS inscricao_id,
                        i.etapa_id,
                        i.ordem,
                        i.liberada_manual,
                        i.pagamento_confirmado,
                        i.criado_em,
                        p.id AS passaro_id,
                        p.nome AS passaro_nome,
                        p.codigo_ave,
                        e.id AS etapa_id,
                        e.nome AS etapa_nome,
                        e.data_etapa,
                        e.modalidade,
                        e.categoria,
                        e.info_pagamento,
                        e.prazo_pagamento,
                        t.id AS torneio_id,
                        t.nome AS torneio_nome,
                        t.endereco,
                        t.mapa_url,
                        pg.status AS pagamento_status,
                        pg.comprovante
                    FROM inscricoes i
                    JOIN passaros p ON p.id = i.passaro_id
                    JOIN etapas e ON e.id = i.etapa_id
                    LEFT JOIN torneios t ON t.id = e.torneio_id
                    LEFT JOIN pagamentos pg ON pg.inscricao_id = i.id
                    WHERE p.socio_id = %s
                    ORDER BY e.categoria, e.modalidade, e.data_etapa DESC
                """, (socio_id,))
                
                resultado = {}
                for row in cur.fetchall():
                    d = dict(row)
                    if d['categoria'] == "MISTO":
                        chave = f"Misto - {d['modalidade']}"
                    else:
                        chave = f"{d['categoria']} - {d['modalidade']}"
                    if chave not in resultado:
                        resultado[chave] = []
                    resultado[chave].append(d)
                return resultado
            else:
                rows = conn.execute("""
                    SELECT 
                        i.id AS inscricao_id,
                        i.etapa_id,
                        i.ordem,
                        i.liberada_manual,
                        i.pagamento_confirmado,
                        i.criado_em,
                        p.id AS passaro_id,
                        p.nome AS passaro_nome,
                        p.codigo_ave,
                        e.id AS etapa_id,
                        e.nome AS etapa_nome,
                        e.data_etapa,
                        e.modalidade,
                        e.categoria,
                        e.info_pagamento,
                        e.prazo_pagamento,
                        t.id AS torneio_id,
                        t.nome AS torneio_nome,
                        t.endereco,
                        t.mapa_url,
                        pg.status AS pagamento_status,
                        pg.comprovante
                    FROM inscricoes i
                    JOIN passaros p ON p.id = i.passaro_id
                    JOIN etapas e ON e.id = i.etapa_id
                    LEFT JOIN torneios t ON t.id = e.torneio_id
                    LEFT JOIN pagamentos pg ON pg.inscricao_id = i.id
                    WHERE p.socio_id = ?
                    ORDER BY e.categoria, e.modalidade, e.data_etapa DESC
                """, (socio_id,)).fetchall()
                
                resultado = {}
                for row in rows:
                    d = dict(row)
                    if d['categoria'] == "MISTO":
                        chave = f"Misto - {d['modalidade']}"
                    else:
                        chave = f"{d['categoria']} - {d['modalidade']}"
                    if chave not in resultado:
                        resultado[chave] = []
                    resultado[chave].append(d)
                return resultado

    def inscrever_multiplos_passaros(self, etapa_id, passaros_ids, socio_id):
        inscritos = []
        erros = []
        for passaro_id in passaros_ids:
            try:
                with self._conexao() as conn:
                    if self.usar_postgres:
                        cur = conn.cursor(cursor_factory=RealDictCursor)
                        cur.execute("SELECT * FROM passaros WHERE id = %s AND socio_id = %s", (passaro_id, socio_id))
                        if not cur.fetchone():
                            erros.append("Pássaro não encontrado ou não pertence a você.")
                            continue
                    else:
                        row = conn.execute("SELECT * FROM passaros WHERE id = ? AND socio_id = ?", (passaro_id, socio_id)).fetchone()
                        if not row:
                            erros.append("Pássaro não encontrado ou não pertence a você.")
                            continue
                inscricao_id = self.inscrever_passaro_na_etapa(etapa_id, passaro_id, socio_id)
                inscritos.append(inscricao_id)
            except (regras.ErroValidacao, ValueError) as e:
                erros.append(str(e))
            except Exception as e:
                erros.append(f"Erro ao inscrever: {str(e)}")
        return inscritos, erros

    # ================================================================
    # TRANSFERÊNCIAS
    # ================================================================
    def listar_transferencias_do_socio(self, socio_id):
        """Lista todas as transferências de um sócio (recebidas e enviadas)."""
        with self._conexao() as conn:
            if self.usar_postgres:
                cur = conn.cursor(cursor_factory=RealDictCursor)
                cur.execute("""
                    SELECT 
                        t.id as transferencia_id,
                        t.passaro_id,
                        t.status,
                        t.criado_em,
                        t.cpf_destino,
                        p.nome as passaro_nome,
                        p.codigo_ave,
                        so.nome as socio_origem_nome,
                        sd.nome as socio_destino_nome,
                        'recebida' as tipo
                    FROM transferencias t
                    JOIN passaros p ON p.id = t.passaro_id
                    JOIN socios so ON so.id = t.socio_origem_id
                    JOIN socios sd ON sd.id = t.socio_destino_id
                    WHERE t.socio_destino_id = %s AND t.status = 'pendente'
                    ORDER BY t.criado_em DESC
                """, (socio_id,))
                recebidas = cur.fetchall()
                
                cur.execute("""
                    SELECT 
                        t.id as transferencia_id,
                        t.passaro_id,
                        t.status,
                        t.criado_em,
                        t.cpf_destino,
                        p.nome as passaro_nome,
                        p.codigo_ave,
                        so.nome as socio_origem_nome,
                        sd.nome as socio_destino_nome,
                        'enviada' as tipo
                    FROM transferencias t
                    JOIN passaros p ON p.id = t.passaro_id
                    JOIN socios so ON so.id = t.socio_origem_id
                    JOIN socios sd ON sd.id = t.socio_destino_id
                    WHERE t.socio_origem_id = %s
                    ORDER BY t.criado_em DESC
                """, (socio_id,))
                enviadas = cur.fetchall()
                
                return {
                    'recebidas': recebidas if recebidas else [],
                    'enviadas': enviadas if enviadas else []
                }
            else:
                recebidas = conn.execute("""
                    SELECT 
                        t.id as transferencia_id,
                        t.passaro_id,
                        t.status,
                        t.criado_em,
                        t.cpf_destino,
                        p.nome as passaro_nome,
                        p.codigo_ave,
                        so.nome as socio_origem_nome,
                        sd.nome as socio_destino_nome,
                        'recebida' as tipo
                    FROM transferencias t
                    JOIN passaros p ON p.id = t.passaro_id
                    JOIN socios so ON so.id = t.socio_origem_id
                    JOIN socios sd ON sd.id = t.socio_destino_id
                    WHERE t.socio_destino_id = ? AND t.status = 'pendente'
                    ORDER BY t.criado_em DESC
                """, (socio_id,)).fetchall()
                
                enviadas = conn.execute("""
                    SELECT 
                        t.id as transferencia_id,
                        t.passaro_id,
                        t.status,
                        t.criado_em,
                        t.cpf_destino,
                        p.nome as passaro_nome,
                        p.codigo_ave,
                        so.nome as socio_origem_nome,
                        sd.nome as socio_destino_nome,
                        'enviada' as tipo
                    FROM transferencias t
                    JOIN passaros p ON p.id = t.passaro_id
                    JOIN socios so ON so.id = t.socio_origem_id
                    JOIN socios sd ON sd.id = t.socio_destino_id
                    WHERE t.socio_origem_id = ?
                    ORDER BY t.criado_em DESC
                """, (socio_id,)).fetchall()
                
                return {
                    'recebidas': [dict(r) for r in recebidas] if recebidas else [],
                    'enviadas': [dict(r) for r in enviadas] if enviadas else []
                }

    def solicitar_transferencia(self, passaro_id, socio_origem_id, cpf_destino):
        with self._conexao() as conn:
            if self.usar_postgres:
                cur = conn.cursor(cursor_factory=RealDictCursor)
                cur.execute("SELECT * FROM passaros WHERE id = %s AND socio_id = %s", (passaro_id, socio_origem_id))
                if not cur.fetchone():
                    raise ValueError("Pássaro não encontrado ou não pertence a você.")
                
                cur.execute("SELECT id, nome FROM socios WHERE cpf = %s", (cpf_destino,))
                socio_destino = cur.fetchone()
                if not socio_destino:
                    raise ValueError("CPF do novo proprietário não encontrado.")
                if socio_destino["id"] == socio_origem_id:
                    raise ValueError("Não é possível transferir para você mesmo.")
                
                cur.execute("SELECT id FROM transferencias WHERE passaro_id = %s AND status = 'pendente'", (passaro_id,))
                if cur.fetchone():
                    raise ValueError("Já existe uma solicitação de transferência pendente para este pássaro.")
                
                cur.execute("""
                    INSERT INTO transferencias (passaro_id, socio_origem_id, socio_destino_id, cpf_destino, status, criado_em)
                    VALUES (%s, %s, %s, %s, 'pendente', %s) RETURNING id
                """, (passaro_id, socio_origem_id, socio_destino["id"], cpf_destino, datetime.datetime.now().isoformat()))
                resultado = cur.fetchone()
                return resultado["id"]
            else:
                passaro = conn.execute("SELECT * FROM passaros WHERE id = ? AND socio_id = ?", (passaro_id, socio_origem_id)).fetchone()
                if not passaro:
                    raise ValueError("Pássaro não encontrado ou não pertence a você.")
                
                socio_destino = conn.execute("SELECT id, nome FROM socios WHERE cpf = ?", (cpf_destino,)).fetchone()
                if not socio_destino:
                    raise ValueError("CPF do novo proprietário não encontrado.")
                if socio_destino["id"] == socio_origem_id:
                    raise ValueError("Não é possível transferir para você mesmo.")
                
                pendente = conn.execute("SELECT id FROM transferencias WHERE passaro_id = ? AND status = 'pendente'", (passaro_id,)).fetchone()
                if pendente:
                    raise ValueError("Já existe uma solicitação de transferência pendente para este pássaro.")
                
                cursor = conn.execute("""
                    INSERT INTO transferencias (passaro_id, socio_origem_id, socio_destino_id, cpf_destino, status, criado_em)
                    VALUES (?, ?, ?, ?, 'pendente', ?)
                """, (passaro_id, socio_origem_id, socio_destino["id"], cpf_destino, datetime.datetime.now().isoformat()))
                return cursor.lastrowid

    def listar_transferencias_pendentes(self, socio_id=None, clube_origem_id=None):
        with self._conexao() as conn:
            if self.usar_postgres:
                cur = conn.cursor(cursor_factory=RealDictCursor)
                if socio_id:
                    cur.execute("""
                        SELECT t.id as transferencia_id, t.cpf_destino, t.status, t.criado_em,
                               p.id as passaro_id, p.nome as passaro_nome, p.codigo_ave,
                               so.nome as socio_origem_nome, sd.nome as socio_destino_nome
                        FROM transferencias t
                        JOIN passaros p ON p.id = t.passaro_id
                        JOIN socios so ON so.id = t.socio_origem_id
                        JOIN socios sd ON sd.id = t.socio_destino_id
                        WHERE t.socio_destino_id = %s AND t.status = 'pendente'
                        ORDER BY t.criado_em DESC
                    """, (socio_id,))
                elif clube_origem_id:
                    cur.execute("""
                        SELECT t.id as transferencia_id, t.cpf_destino, t.status, t.criado_em,
                               p.id as passaro_id, p.nome as passaro_nome, p.codigo_ave,
                               so.nome as socio_origem_nome, sd.nome as socio_destino_nome
                        FROM transferencias t
                        JOIN passaros p ON p.id = t.passaro_id
                        JOIN socios so ON so.id = t.socio_origem_id
                        JOIN socios sd ON sd.id = t.socio_destino_id
                        WHERE t.status = 'pendente' AND so.clube_id = %s
                        ORDER BY t.criado_em DESC
                    """, (clube_origem_id,))
                else:
                    cur.execute("""
                        SELECT t.id as transferencia_id, t.cpf_destino, t.status, t.criado_em,
                               p.id as passaro_id, p.nome as passaro_nome, p.codigo_ave,
                               so.nome as socio_origem_nome, sd.nome as socio_destino_nome
                        FROM transferencias t
                        JOIN passaros p ON p.id = t.passaro_id
                        JOIN socios so ON so.id = t.socio_origem_id
                        JOIN socios sd ON sd.id = t.socio_destino_id
                        WHERE t.status = 'pendente'
                        ORDER BY t.criado_em DESC
                    """)
                return cur.fetchall()
            else:
                if socio_id:
                    rows = conn.execute("""
                        SELECT t.id as transferencia_id, t.cpf_destino, t.status, t.criado_em,
                               p.id as passaro_id, p.nome as passaro_nome, p.codigo_ave,
                               so.nome as socio_origem_nome, sd.nome as socio_destino_nome
                        FROM transferencias t
                        JOIN passaros p ON p.id = t.passaro_id
                        JOIN socios so ON so.id = t.socio_origem_id
                        JOIN socios sd ON sd.id = t.socio_destino_id
                        WHERE t.socio_destino_id = ? AND t.status = 'pendente'
                        ORDER BY t.criado_em DESC
                    """, (socio_id,)).fetchall()
                elif clube_origem_id:
                    rows = conn.execute("""
                        SELECT t.id as transferencia_id, t.cpf_destino, t.status, t.criado_em,
                               p.id as passaro_id, p.nome as passaro_nome, p.codigo_ave,
                               so.nome as socio_origem_nome, sd.nome as socio_destino_nome
                        FROM transferencias t
                        JOIN passaros p ON p.id = t.passaro_id
                        JOIN socios so ON so.id = t.socio_origem_id
                        JOIN socios sd ON sd.id = t.socio_destino_id
                        WHERE t.status = 'pendente' AND so.clube_id = ?
                        ORDER BY t.criado_em DESC
                    """, (clube_origem_id,)).fetchall()
                else:
                    rows = conn.execute("""
                        SELECT t.id as transferencia_id, t.cpf_destino, t.status, t.criado_em,
                               p.id as passaro_id, p.nome as passaro_nome, p.codigo_ave,
                               so.nome as socio_origem_nome, sd.nome as socio_destino_nome
                        FROM transferencias t
                        JOIN passaros p ON p.id = t.passaro_id
                        JOIN socios so ON so.id = t.socio_origem_id
                        JOIN socios sd ON sd.id = t.socio_destino_id
                        WHERE t.status = 'pendente'
                        ORDER BY t.criado_em DESC
                    """).fetchall()
                return [dict(r) for r in rows]

    def obter_clube_origem_transferencia(self, transferencia_id):
        with self._conexao() as conn:
            if self.usar_postgres:
                cur = conn.cursor(cursor_factory=RealDictCursor)
                cur.execute("""
                    SELECT so.clube_id FROM transferencias t
                    JOIN socios so ON so.id = t.socio_origem_id WHERE t.id = %s
                """, (transferencia_id,))
                row = cur.fetchone()
                return row["clube_id"] if row else None
            else:
                row = conn.execute("""
                    SELECT so.clube_id FROM transferencias t
                    JOIN socios so ON so.id = t.socio_origem_id WHERE t.id = ?
                """, (transferencia_id,)).fetchone()
                return row["clube_id"] if row else None

    def listar_transferencias_enviadas(self, socio_id):
        with self._conexao() as conn:
            if self.usar_postgres:
                cur = conn.cursor(cursor_factory=RealDictCursor)
                cur.execute("""
                    SELECT t.id as transferencia_id, t.cpf_destino, t.status, t.criado_em,
                           p.id as passaro_id, p.nome as passaro_nome, p.codigo_ave,
                           sd.nome as socio_destino_nome
                    FROM transferencias t
                    JOIN passaros p ON p.id = t.passaro_id
                    JOIN socios sd ON sd.id = t.socio_destino_id
                    WHERE t.socio_origem_id = %s
                    ORDER BY t.criado_em DESC
                """, (socio_id,))
                return cur.fetchall()
            else:
                rows = conn.execute("""
                    SELECT t.id as transferencia_id, t.cpf_destino, t.status, t.criado_em,
                           p.id as passaro_id, p.nome as passaro_nome, p.codigo_ave,
                           sd.nome as socio_destino_nome
                    FROM transferencias t
                    JOIN passaros p ON p.id = t.passaro_id
                    JOIN socios sd ON sd.id = t.socio_destino_id
                    WHERE t.socio_origem_id = ?
                    ORDER BY t.criado_em DESC
                """, (socio_id,)).fetchall()
                return [dict(r) for r in rows]

    def aceitar_transferencia(self, transferencia_id, socio_destino_id):
        with self._conexao() as conn:
            if self.usar_postgres:
                cur = conn.cursor(cursor_factory=RealDictCursor)
                cur.execute("SELECT * FROM transferencias WHERE id = %s AND socio_destino_id = %s AND status = 'pendente'",
                           (transferencia_id, socio_destino_id))
                trans = cur.fetchone()
                if not trans:
                    raise ValueError("Transferência não encontrada ou já processada.")
                cur.execute("UPDATE passaros SET socio_id = %s WHERE id = %s", (socio_destino_id, trans["passaro_id"]))
                cur.execute("UPDATE transferencias SET status = 'aprovado' WHERE id = %s", (transferencia_id,))
            else:
                trans = conn.execute(
                    "SELECT * FROM transferencias WHERE id = ? AND socio_destino_id = ? AND status = 'pendente'",
                    (transferencia_id, socio_destino_id)
                ).fetchone()
                if not trans:
                    raise ValueError("Transferência não encontrada ou já processada.")
                conn.execute("UPDATE passaros SET socio_id = ? WHERE id = ?", (socio_destino_id, trans["passaro_id"]))
                conn.execute("UPDATE transferencias SET status = 'aprovado' WHERE id = ?", (transferencia_id,))
            return True

    def recusar_transferencia(self, transferencia_id, socio_destino_id):
        with self._conexao() as conn:
            if self.usar_postgres:
                cur = conn.cursor()
                cur.execute("SELECT id FROM transferencias WHERE id = %s AND socio_destino_id = %s AND status = 'pendente'",
                           (transferencia_id, socio_destino_id))
                if not cur.fetchone():
                    raise ValueError("Transferência não encontrada ou já processada.")
                cur.execute("UPDATE transferencias SET status = 'recusado' WHERE id = %s", (transferencia_id,))
            else:
                trans = conn.execute(
                    "SELECT id FROM transferencias WHERE id = ? AND socio_destino_id = ? AND status = 'pendente'",
                    (transferencia_id, socio_destino_id)
                ).fetchone()
                if not trans:
                    raise ValueError("Transferência não encontrada ou já processada.")
                conn.execute("UPDATE transferencias SET status = 'recusado' WHERE id = ?", (transferencia_id,))
            return True

    def aprovar_transferencia_admin(self, transferencia_id):
        with self._conexao() as conn:
            if self.usar_postgres:
                cur = conn.cursor(cursor_factory=RealDictCursor)
                cur.execute("SELECT * FROM transferencias WHERE id = %s AND status = 'pendente'", (transferencia_id,))
                trans = cur.fetchone()
                if not trans:
                    raise ValueError("Transferência não encontrada.")
                
                cur.execute("SELECT id FROM ranking_geral WHERE passaro_id = %s LIMIT 1", (trans["passaro_id"],))
                tem_pontuacao = cur.fetchone()
                
                if tem_pontuacao:
                    cur.execute("UPDATE transferencias SET status = 'aprovado_admin' WHERE id = %s", (transferencia_id,))
                else:
                    cur.execute("UPDATE transferencias SET status = 'aprovado' WHERE id = %s", (transferencia_id,))
                cur.execute("UPDATE passaros SET socio_id = %s WHERE id = %s", (trans["socio_destino_id"], trans["passaro_id"]))
            else:
                trans = conn.execute(
                    "SELECT * FROM transferencias WHERE id = ? AND status = 'pendente'",
                    (transferencia_id,)
                ).fetchone()
                if not trans:
                    raise ValueError("Transferência não encontrada.")
                
                tem_pontuacao = conn.execute(
                    "SELECT id FROM ranking_geral WHERE passaro_id = ? LIMIT 1",
                    (trans["passaro_id"],)
                ).fetchone()
                
                if tem_pontuacao:
                    conn.execute("UPDATE transferencias SET status = 'aprovado_admin' WHERE id = ?", (transferencia_id,))
                else:
                    conn.execute("UPDATE transferencias SET status = 'aprovado' WHERE id = ?", (transferencia_id,))
                conn.execute("UPDATE passaros SET socio_id = ? WHERE id = ?", (trans["socio_destino_id"], trans["passaro_id"]))
            return True

    def recusar_transferencia_admin(self, transferencia_id):
        with self._conexao() as conn:
            if self.usar_postgres:
                cur = conn.cursor()
                cur.execute("UPDATE transferencias SET status = 'recusado_admin' WHERE id = %s AND status = 'pendente'", (transferencia_id,))
            else:
                conn.execute("UPDATE transferencias SET status = 'recusado_admin' WHERE id = ? AND status = 'pendente'", (transferencia_id,))
            return True

    # ================================================================
    # INSCRIÇÕES
    # ================================================================
    def inscrever_passaro_na_etapa(self, etapa_id, passaro_id, socio_id):
        etapa = self.obter_etapa(etapa_id)
        if etapa is None:
            raise ValueError("Etapa não encontrada.")
        
        if not etapa["inscricoes_abertas"]:
            raise regras.ErroValidacao("Inscrições para esta etapa estão encerradas.")

        total_inscritos = self.contar_inscricoes_na_etapa(etapa_id)
        if etapa.get("limite_inscricoes") is not None:
            if total_inscritos >= etapa["limite_inscricoes"]:
                raise regras.ErroValidacao(f"Limite de {etapa['limite_inscricoes']} inscrições atingido.")

        if etapa.get("prazo_pagamento"):
            try:
                prazo = datetime.datetime.fromisoformat(etapa["prazo_pagamento"])
                if datetime.datetime.now() > prazo:
                    raise regras.ErroValidacao("Prazo para pagamento já encerrou.")
            except:
                pass

        with self._conexao() as conn:
            if self.usar_postgres:
                cur = conn.cursor(cursor_factory=RealDictCursor)
                cur.execute("SELECT * FROM passaros WHERE id = %s", (passaro_id,))
                passaro = cur.fetchone()
                if passaro is None:
                    raise ValueError("Pássaro não encontrado.")
                if passaro["socio_id"] != socio_id:
                    raise regras.ErroValidacao("Este pássaro não pertence a você.")

                categoria_calculada = regras.calcular_categoria(passaro["codigo_ave"])
                categoria_etapa = etapa["categoria"]
                if categoria_etapa != "MISTO" and categoria_calculada != categoria_etapa:
                    raise regras.ErroValidacao(f"O pássaro é {categoria_calculada}, mas a etapa é {categoria_etapa}.")

                cur.execute("SELECT * FROM socios WHERE id = %s", (socio_id,))
                socio = cur.fetchone()
                if socio is None:
                    raise ValueError("Sócio não encontrado.")

                cur.execute("""
                    SELECT COUNT(*) AS total
                    FROM inscricoes i
                    JOIN passaros p ON p.id = i.passaro_id
                    JOIN socios s ON s.id = p.socio_id
                    WHERE i.etapa_id = %s AND s.cpf = %s
                """, (etapa_id, socio["cpf"]))
                ja_inscritos = cur.fetchone()["total"]
                regras.validar_limite_cpf(ja_inscritos, etapa["limite_por_cpf"])

                cur.execute("SELECT id FROM inscricoes WHERE etapa_id = %s AND passaro_id = %s", (etapa_id, passaro_id))
                if cur.fetchone():
                    raise ValueError("Este pássaro já está inscrito nesta etapa.")

                cur.execute("SELECT ordem FROM inscricoes WHERE etapa_id = %s AND ordem IS NOT NULL", (etapa_id,))
                ordens_ocupadas = [row["ordem"] for row in cur.fetchall()]
                
                limite_inscricoes = etapa.get("limite_inscricoes")
                if limite_inscricoes is None:
                    limite_inscricoes = total_inscritos + 10
                elif limite_inscricoes <= total_inscritos:
                    raise regras.ErroValidacao("Limite de inscrições atingido.")
                
                disponiveis = [i for i in range(1, limite_inscricoes + 1) if i not in ordens_ocupadas]
                if not disponiveis:
                    raise regras.ErroValidacao("Não há posições disponíveis para inscrição.")
                
                ordem_escolhida = random.choice(disponiveis)
                cur.execute("""
                    INSERT INTO inscricoes (etapa_id, passaro_id, ordem, criado_em) 
                    VALUES (%s, %s, %s, %s) RETURNING id
                """, (etapa_id, passaro_id, ordem_escolhida, datetime.datetime.now().isoformat()))
                resultado = cur.fetchone()
                return resultado["id"]
            else:
                passaro = conn.execute("SELECT * FROM passaros WHERE id = ?", (passaro_id,)).fetchone()
                if passaro is None:
                    raise ValueError("Pássaro não encontrado.")
                if passaro["socio_id"] != socio_id:
                    raise regras.ErroValidacao("Este pássaro não pertence a você.")

                categoria_calculada = regras.calcular_categoria(passaro["codigo_ave"])
                categoria_etapa = etapa["categoria"]
                if categoria_etapa != "MISTO" and categoria_calculada != categoria_etapa:
                    raise regras.ErroValidacao(f"O pássaro é {categoria_calculada}, mas a etapa é {categoria_etapa}.")

                socio = conn.execute("SELECT * FROM socios WHERE id = ?", (socio_id,)).fetchone()
                if socio is None:
                    raise ValueError("Sócio não encontrado.")

                ja_inscritos = conn.execute("""
                    SELECT COUNT(*) AS total
                    FROM inscricoes i
                    JOIN passaros p ON p.id = i.passaro_id
                    JOIN socios s ON s.id = p.socio_id
                    WHERE i.etapa_id = ? AND s.cpf = ?
                """, (etapa_id, socio["cpf"])).fetchone()["total"]
                regras.validar_limite_cpf(ja_inscritos, etapa["limite_por_cpf"])

                existente = conn.execute("SELECT id FROM inscricoes WHERE etapa_id = ? AND passaro_id = ?", (etapa_id, passaro_id)).fetchone()
                if existente:
                    raise ValueError("Este pássaro já está inscrito nesta etapa.")

                ordens_ocupadas = [row["ordem"] for row in conn.execute("SELECT ordem FROM inscricoes WHERE etapa_id = ? AND ordem IS NOT NULL", (etapa_id,)).fetchall()]
                
                limite_inscricoes = etapa.get("limite_inscricoes")
                if limite_inscricoes is None:
                    limite_inscricoes = total_inscritos + 10
                elif limite_inscricoes <= total_inscritos:
                    raise regras.ErroValidacao("Limite de inscrições atingido.")
                
                disponiveis = [i for i in range(1, limite_inscricoes + 1) if i not in ordens_ocupadas]
                if not disponiveis:
                    raise regras.ErroValidacao("Não há posições disponíveis para inscrição.")
                
                ordem_escolhida = random.choice(disponiveis)
                cursor = conn.execute("""
                    INSERT INTO inscricoes (etapa_id, passaro_id, ordem, criado_em) 
                    VALUES (?, ?, ?, ?)
                """, (etapa_id, passaro_id, ordem_escolhida, datetime.datetime.now().isoformat()))
                return cursor.lastrowid

    def cancelar_inscricao(self, inscricao_id, socio_id):
        with self._conexao() as conn:
            if self.usar_postgres:
                cur = conn.cursor(cursor_factory=RealDictCursor)
                cur.execute("""
                    SELECT i.* FROM inscricoes i
                    JOIN passaros p ON p.id = i.passaro_id
                    WHERE i.id = %s AND p.socio_id = %s
                """, (inscricao_id, socio_id))
                inscricao = cur.fetchone()
                if not inscricao:
                    cur.execute("SELECT * FROM inscricoes WHERE id = %s", (inscricao_id,))
                    if not cur.fetchone():
                        raise ValueError("Inscrição não encontrada.")
                
                cur.execute("DELETE FROM inscricoes WHERE id = %s", (inscricao_id,))
                cur.execute("DELETE FROM pagamentos WHERE inscricao_id = %s", (inscricao_id,))
                cur.execute("DELETE FROM resultados WHERE inscricao_id = %s", (inscricao_id,))
            else:
                inscricao = conn.execute("""
                    SELECT i.* FROM inscricoes i
                    JOIN passaros p ON p.id = i.passaro_id
                    WHERE i.id = ? AND p.socio_id = ?
                """, (inscricao_id, socio_id)).fetchone()
                if not inscricao:
                    inscricao = conn.execute("SELECT * FROM inscricoes WHERE id = ?", (inscricao_id,)).fetchone()
                    if not inscricao:
                        raise ValueError("Inscrição não encontrada.")
                
                conn.execute("DELETE FROM inscricoes WHERE id = ?", (inscricao_id,))
                conn.execute("DELETE FROM pagamentos WHERE inscricao_id = ?", (inscricao_id,))
                conn.execute("DELETE FROM resultados WHERE inscricao_id = ?", (inscricao_id,))
            return True

    def listar_inscricoes_do_socio(self, socio_id):
        with self._conexao() as conn:
            if self.usar_postgres:
                cur = conn.cursor(cursor_factory=RealDictCursor)
                cur.execute("""
                    SELECT 
                        i.id AS inscricao_id,
                        i.etapa_id,
                        i.ordem,
                        i.liberada_manual,
                        i.pagamento_confirmado,
                        i.criado_em,
                        p.id AS passaro_id,
                        p.nome AS passaro_nome,
                        p.codigo_ave,
                        e.nome AS etapa_nome,
                        e.data_etapa,
                        e.modalidade,
                        e.categoria,
                        e.info_pagamento,
                        e.prazo_pagamento,
                        t.nome AS torneio_nome,
                        t.endereco,
                        t.mapa_url,
                        pg.status AS pagamento_status,
                        pg.comprovante
                    FROM inscricoes i
                    JOIN passaros p ON p.id = i.passaro_id
                    JOIN etapas e ON e.id = i.etapa_id
                    LEFT JOIN torneios t ON t.id = e.torneio_id
                    LEFT JOIN pagamentos pg ON pg.inscricao_id = i.id
                    WHERE p.socio_id = %s
                    ORDER BY e.data_etapa DESC
                """, (socio_id,))
                return cur.fetchall()
            else:
                rows = conn.execute("""
                    SELECT 
                        i.id AS inscricao_id,
                        i.etapa_id,
                        i.ordem,
                        i.liberada_manual,
                        i.pagamento_confirmado,
                        i.criado_em,
                        p.id AS passaro_id,
                        p.nome AS passaro_nome,
                        p.codigo_ave,
                        e.nome AS etapa_nome,
                        e.data_etapa,
                        e.modalidade,
                        e.categoria,
                        e.info_pagamento,
                        e.prazo_pagamento,
                        t.nome AS torneio_nome,
                        t.endereco,
                        t.mapa_url,
                        pg.status AS pagamento_status,
                        pg.comprovante
                    FROM inscricoes i
                    JOIN passaros p ON p.id = i.passaro_id
                    JOIN etapas e ON e.id = i.etapa_id
                    LEFT JOIN torneios t ON t.id = e.torneio_id
                    LEFT JOIN pagamentos pg ON pg.inscricao_id = i.id
                    WHERE p.socio_id = ?
                    ORDER BY e.data_etapa DESC
                """, (socio_id,)).fetchall()
                return [dict(r) for r in rows]

    def liberar_inscricao_manual(self, etapa_id, inscricao_id):
        with self._conexao() as conn:
            if self.usar_postgres:
                cur = conn.cursor()
                cur.execute("UPDATE inscricoes SET liberada_manual = 1 WHERE id = %s AND etapa_id = %s", (inscricao_id, etapa_id))
            else:
                conn.execute("UPDATE inscricoes SET liberada_manual = 1 WHERE id = ? AND etapa_id = ?", (inscricao_id, etapa_id))

    def listar_inscritos_na_etapa(self, etapa_id):
        with self._conexao() as conn:
            if self.usar_postgres:
                cur = conn.cursor(cursor_factory=RealDictCursor)
                cur.execute("""
                    SELECT 
                        i.id AS inscricao_id,
                        i.ordem,
                        i.liberada_manual,
                        i.pagamento_confirmado,
                        p.id AS passaro_id,
                        p.nome AS passaro_nome,
                        p.codigo_ave,
                        s.nome AS socio_nome,
                        s.cpf,
                        pg.status AS pagamento_status
                    FROM inscricoes i
                    JOIN passaros p ON p.id = i.passaro_id
                    JOIN socios s ON s.id = p.socio_id
                    LEFT JOIN pagamentos pg ON pg.inscricao_id = i.id
                    WHERE i.etapa_id = %s
                    ORDER BY i.ordem ASC NULLS LAST
                """, (etapa_id,))
                return cur.fetchall()
            else:
                rows = conn.execute("""
                    SELECT 
                        i.id AS inscricao_id,
                        i.ordem,
                        i.liberada_manual,
                        i.pagamento_confirmado,
                        p.id AS passaro_id,
                        p.nome AS passaro_nome,
                        p.codigo_ave,
                        s.nome AS socio_nome,
                        s.cpf,
                        pg.status AS pagamento_status
                    FROM inscricoes i
                    JOIN passaros p ON p.id = i.passaro_id
                    JOIN socios s ON s.id = p.socio_id
                    LEFT JOIN pagamentos pg ON pg.inscricao_id = i.id
                    WHERE i.etapa_id = ?
                    ORDER BY i.ordem ASC NULLS LAST
                """, (etapa_id,)).fetchall()
                return [dict(r) for r in rows]

    # ================================================================
    # PAGAMENTOS
    # ================================================================
    def registrar_pagamento(self, inscricao_id, comprovante=None):
        with self._conexao() as conn:
            if self.usar_postgres:
                cur = conn.cursor(cursor_factory=RealDictCursor)
                cur.execute("SELECT id FROM pagamentos WHERE inscricao_id = %s", (inscricao_id,))
                existe = cur.fetchone()
                if existe:
                    cur.execute("""
                        UPDATE pagamentos SET comprovante = %s, status = 'pendente', data_pagamento = %s
                        WHERE inscricao_id = %s
                    """, (comprovante, datetime.datetime.now().isoformat(), inscricao_id))
                else:
                    cur.execute("""
                        INSERT INTO pagamentos (inscricao_id, comprovante, status, data_pagamento, criado_em)
                        VALUES (%s, %s, 'pendente', %s, %s)
                    """, (inscricao_id, comprovante, datetime.datetime.now().isoformat(), datetime.datetime.now().isoformat()))
            else:
                existe = conn.execute("SELECT id FROM pagamentos WHERE inscricao_id = ?", (inscricao_id,)).fetchone()
                if existe:
                    conn.execute("""
                        UPDATE pagamentos SET comprovante = ?, status = 'pendente', data_pagamento = ?
                        WHERE inscricao_id = ?
                    """, (comprovante, datetime.datetime.now().isoformat(), inscricao_id))
                else:
                    conn.execute("""
                        INSERT INTO pagamentos (inscricao_id, comprovante, status, data_pagamento, criado_em)
                        VALUES (?, ?, 'pendente', ?, ?)
                    """, (inscricao_id, comprovante, datetime.datetime.now().isoformat(), datetime.datetime.now().isoformat()))

    def confirmar_pagamento(self, inscricao_id):
        with self._conexao() as conn:
            if self.usar_postgres:
                cur = conn.cursor()
                cur.execute("UPDATE pagamentos SET status = 'pago' WHERE inscricao_id = %s", (inscricao_id,))
                cur.execute("UPDATE inscricoes SET pagamento_confirmado = 1 WHERE id = %s", (inscricao_id,))
            else:
                conn.execute("UPDATE pagamentos SET status = 'pago' WHERE inscricao_id = ?", (inscricao_id,))
                conn.execute("UPDATE inscricoes SET pagamento_confirmado = 1 WHERE id = ?", (inscricao_id,))

    def recusar_pagamento(self, inscricao_id):
        with self._conexao() as conn:
            if self.usar_postgres:
                cur = conn.cursor()
                cur.execute("UPDATE pagamentos SET status = 'recusado' WHERE inscricao_id = %s", (inscricao_id,))
            else:
                conn.execute("UPDATE pagamentos SET status = 'recusado' WHERE inscricao_id = ?", (inscricao_id,))

    def verificar_pagamentos_pendentes(self):
        with self._conexao() as conn:
            if self.usar_postgres:
                cur = conn.cursor(cursor_factory=RealDictCursor)
                cur.execute("""
                    SELECT i.id
                    FROM inscricoes i
                    JOIN etapas e ON e.id = i.etapa_id
                    WHERE e.prazo_pagamento IS NOT NULL
                    AND e.prazo_pagamento < NOW()
                    AND i.pagamento_confirmado = 0
                    AND i.id NOT IN (SELECT inscricao_id FROM pagamentos WHERE status = 'pago')
                """)
                expiradas = cur.fetchall()
                for exp in expiradas:
                    cur.execute("DELETE FROM inscricoes WHERE id = %s", (exp["id"],))
                    cur.execute("DELETE FROM pagamentos WHERE inscricao_id = %s", (exp["id"],))
                return len(expiradas)
            else:
                expiradas = conn.execute("""
                    SELECT i.id
                    FROM inscricoes i
                    JOIN etapas e ON e.id = i.etapa_id
                    WHERE e.prazo_pagamento IS NOT NULL
                    AND e.prazo_pagamento < datetime('now')
                    AND i.pagamento_confirmado = 0
                    AND i.id NOT IN (SELECT inscricao_id FROM pagamentos WHERE status = 'pago')
                """).fetchall()
                for exp in expiradas:
                    conn.execute("DELETE FROM inscricoes WHERE id = ?", (exp["id"],))
                    conn.execute("DELETE FROM pagamentos WHERE inscricao_id = ?", (exp["id"],))
                return len(expiradas)

    # ================================================================
    # AVISOS
    # ================================================================
    def obter_aviso(self, aviso_id):
        with self._conexao() as conn:
            if self.usar_postgres:
                cur = conn.cursor(cursor_factory=RealDictCursor)
                cur.execute("SELECT * FROM avisos WHERE id = %s", (aviso_id,))
                return cur.fetchone()
            else:
                row = conn.execute("SELECT * FROM avisos WHERE id = ?", (aviso_id,)).fetchone()
                return dict(row) if row else None

    def criar_aviso(self, titulo, mensagem, admin_id, imagem_url=None, clube_id=None):
        """clube_id=None => aviso GLOBAL (visível em todos os clubes, uso do admin geral)."""
        with self._conexao() as conn:
            if self.usar_postgres:
                cur = conn.cursor(cursor_factory=RealDictCursor)
                cur.execute("""
                    INSERT INTO avisos (titulo, mensagem, imagem_url, clube_id, criado_em, criado_por)
                    VALUES (%s, %s, %s, %s, %s, %s) RETURNING id
                """, (titulo, mensagem, imagem_url, clube_id, datetime.datetime.now().isoformat(), admin_id))
                resultado = cur.fetchone()
                return resultado["id"]
            else:
                cursor = conn.execute("""
                    INSERT INTO avisos (titulo, mensagem, imagem_url, clube_id, criado_em, criado_por)
                    VALUES (?, ?, ?, ?, ?, ?)
                """, (titulo, mensagem, imagem_url, clube_id, datetime.datetime.now().isoformat(), admin_id))
                return cursor.lastrowid

    def listar_avisos_nao_lidos(self, socio_id=None, clube_id=None, admin_geral=False):
        """
        - socio_id informado: avisos do próprio clube do sócio + avisos globais (clube_id NULL).
        - admin_geral=True: só os avisos globais (gerenciados pelo admin geral).
        - clube_id informado (visão de admin de clube): só os avisos daquele clube (não os globais).
        """
        with self._conexao() as conn:
            if socio_id:
                if self.usar_postgres:
                    cur = conn.cursor(cursor_factory=RealDictCursor)
                    cur.execute("""
                        SELECT a.*, 
                               CASE WHEN al.id IS NOT NULL THEN 1 ELSE 0 END as lido
                        FROM avisos a
                        LEFT JOIN avisos_lidos al ON al.aviso_id = a.id AND al.socio_id = %s
                        JOIN socios s ON s.id = %s
                        WHERE a.ativo = 1 AND (a.clube_id = s.clube_id OR a.clube_id IS NULL)
                        ORDER BY a.criado_em DESC
                    """, (socio_id, socio_id))
                    return cur.fetchall()
                else:
                    rows = conn.execute("""
                        SELECT a.*, 
                               CASE WHEN al.id IS NOT NULL THEN 1 ELSE 0 END as lido
                        FROM avisos a
                        LEFT JOIN avisos_lidos al ON al.aviso_id = a.id AND al.socio_id = ?
                        JOIN socios s ON s.id = ?
                        WHERE a.ativo = 1 AND (a.clube_id = s.clube_id OR a.clube_id IS NULL)
                        ORDER BY a.criado_em DESC
                    """, (socio_id, socio_id)).fetchall()
                    return [dict(r) for r in rows]
            else:
                # visão administrativa
                if admin_geral:
                    condicao = "a.ativo = 1 AND a.clube_id IS NULL"
                    params = ()
                else:
                    condicao = "a.ativo = 1 AND a.clube_id = " + ("%s" if self.usar_postgres else "?")
                    params = (clube_id,)
                if self.usar_postgres:
                    cur = conn.cursor(cursor_factory=RealDictCursor)
                    cur.execute(f"SELECT a.*, 0 as lido FROM avisos a WHERE {condicao} ORDER BY a.criado_em DESC", params)
                    return cur.fetchall()
                else:
                    rows = conn.execute(f"SELECT a.*, 0 as lido FROM avisos a WHERE {condicao} ORDER BY a.criado_em DESC", params).fetchall()
                    return [dict(r) for r in rows]

    def marcar_aviso_lido(self, aviso_id, socio_id):
        with self._conexao() as conn:
            if self.usar_postgres:
                cur = conn.cursor()
                cur.execute("""
                    INSERT INTO avisos_lidos (aviso_id, socio_id, lido_em)
                    VALUES (%s, %s, %s)
                    ON CONFLICT (aviso_id, socio_id) DO NOTHING
                """, (aviso_id, socio_id, datetime.datetime.now().isoformat()))
            else:
                conn.execute("""
                    INSERT OR IGNORE INTO avisos_lidos (aviso_id, socio_id, lido_em)
                    VALUES (?, ?, ?)
                """, (aviso_id, socio_id, datetime.datetime.now().isoformat()))

    def contar_avisos_nao_lidos(self, socio_id):
        with self._conexao() as conn:
            if self.usar_postgres:
                cur = conn.cursor(cursor_factory=RealDictCursor)
                cur.execute("""
                    SELECT COUNT(*) as total
                    FROM avisos a
                    LEFT JOIN avisos_lidos al ON al.aviso_id = a.id AND al.socio_id = %s
                    WHERE a.ativo = 1 AND al.id IS NULL
                """, (socio_id,))
                return cur.fetchone()["total"]
            else:
                row = conn.execute("""
                    SELECT COUNT(*) as total
                    FROM avisos a
                    LEFT JOIN avisos_lidos al ON al.aviso_id = a.id AND al.socio_id = ?
                    WHERE a.ativo = 1 AND al.id IS NULL
                """, (socio_id,)).fetchone()
                return row["total"] if row else 0

    # ================================================================
    # SORTEIO
    # ================================================================
    def sortear_etapa(self, etapa_id):
        etapa = self.obter_etapa(etapa_id)
        if etapa is None:
            raise ValueError("Etapa não encontrada.")

        with self._conexao() as conn:
            if self.usar_postgres:
                cur = conn.cursor(cursor_factory=RealDictCursor)
                cur.execute("SELECT COUNT(*) as total FROM inscricoes WHERE etapa_id = %s AND pagamento_confirmado = 0", (etapa_id,))
                nao_pagos = cur.fetchone()["total"]
            else:
                nao_pagos = conn.execute("SELECT COUNT(*) as total FROM inscricoes WHERE etapa_id = ? AND pagamento_confirmado = 0", (etapa_id,)).fetchone()["total"]
            
            if nao_pagos > 0:
                raise regras.ErroValidacao(f"Existem {nao_pagos} inscrições com pagamento pendente.")

        inscritos = self.listar_inscritos_na_etapa(etapa_id)
        if len(inscritos) < 2:
            raise regras.ErroValidacao("É necessário pelo menos 2 inscritos para sortear.")

        por_dono = {}
        for ins in inscritos:
            cpf = ins["cpf"]
            if cpf not in por_dono:
                por_dono[cpf] = []
            por_dono[cpf].append(ins)

        modalidade = etapa["modalidade"]

        etapas_irmas = []
        if etapa["torneio_id"]:
            todas_etapas = self.listar_etapas_do_torneio(etapa["torneio_id"])
            for e in todas_etapas:
                if e["id"] != etapa_id and e["modalidade"] == modalidade:
                    etapas_irmas.append(e)

        ordens_ocupadas_por_cpf = {}
        if modalidade == "CANTO_LIVRE":
            for e in etapas_irmas:
                inscritos_irma = self.listar_inscritos_na_etapa(e["id"])
                for ins in inscritos_irma:
                    if ins["ordem"] is not None:
                        cpf = ins["cpf"]
                        if cpf not in ordens_ocupadas_por_cpf:
                            ordens_ocupadas_por_cpf[cpf] = []
                        ordens_ocupadas_por_cpf[cpf].append(ins["ordem"])

        cpfs = list(por_dono.keys())
        num_passaros = len(inscritos)
        ordem_final = [None] * num_passaros
        quantos_por_dono = {cpf: len(por_dono[cpf]) for cpf in cpfs}
        donos_ordenados = sorted(cpfs, key=lambda x: quantos_por_dono[x], reverse=True)
        posicoes_disponiveis = list(range(1, num_passaros + 1))
        DISTANCIA_MINIMA = 5

        def posicao_valida(pos, cpf, posicoes_ocupadas):
            if modalidade == "FIBRA":
                for ocupada in posicoes_ocupadas:
                    if abs(pos - ocupada) < DISTANCIA_MINIMA:
                        return False
            if modalidade == "CANTO_LIVRE":
                if cpf in ordens_ocupadas_por_cpf and pos in ordens_ocupadas_por_cpf[cpf]:
                    return False
                for ocupada in posicoes_ocupadas:
                    if abs(pos - ocupada) < DISTANCIA_MINIMA:
                        return False
            return True

        posicoes_ocupadas_por_dono = {cpf: [] for cpf in cpfs}
        for cpf in donos_ordenados:
            qtd = quantos_por_dono[cpf]
            for _ in range(qtd):
                validas = []
                for pos in posicoes_disponiveis:
                    if posicao_valida(pos, cpf, posicoes_ocupadas_por_dono.get(cpf, [])):
                        validas.append(pos)
                if not validas:
                    for pos in posicoes_disponiveis:
                        ok = True
                        for ocupada in posicoes_ocupadas_por_dono.get(cpf, []):
                            if abs(pos - ocupada) < 3:
                                ok = False
                                break
                        if ok:
                            validas.append(pos)
                if not validas:
                    for pos in posicoes_disponiveis:
                        ok = True
                        for ocupada in posicoes_ocupadas_por_dono.get(cpf, []):
                            if abs(pos - ocupada) < 2:
                                ok = False
                                break
                        if ok:
                            validas.append(pos)
                if not validas:
                    validas = posicoes_disponiveis
                
                if len(validas) > 1 and posicoes_ocupadas_por_dono.get(cpf, []):
                    melhor_pos = None
                    melhor_distancia = -1
                    for pos in validas:
                        min_dist = min(abs(pos - ocupada) for ocupada in posicoes_ocupadas_por_dono.get(cpf, []))
                        if min_dist > melhor_distancia:
                            melhor_distancia = min_dist
                            melhor_pos = pos
                    pos_escolhida = melhor_pos if melhor_pos is not None else random.choice(validas)
                else:
                    pos_escolhida = random.choice(validas)
                
                posicoes_disponiveis.remove(pos_escolhida)
                ordem_final[pos_escolhida - 1] = cpf
                if cpf not in posicoes_ocupadas_por_dono:
                    posicoes_ocupadas_por_dono[cpf] = []
                posicoes_ocupadas_por_dono[cpf].append(pos_escolhida)

        for i, cpf in enumerate(ordem_final):
            if cpf is None and posicoes_disponiveis:
                ordem_final[posicoes_disponiveis[0] - 1] = cpfs[0] if cpfs else None
                posicoes_disponiveis.pop(0)

        resultado = []
        for pos, cpf in enumerate(ordem_final, 1):
            if cpf and cpf in por_dono and por_dono[cpf]:
                passaro = por_dono[cpf].pop(0)
                resultado.append({
                    "ordem": pos,
                    "passaro_id": passaro["passaro_id"],
                    "passaro_nome": passaro["passaro_nome"],
                    "codigo_ave": passaro["codigo_ave"],
                    "socio_nome": passaro["socio_nome"],
                    "cpf": passaro["cpf"],
                    "inscricao_id": passaro["inscricao_id"]
                })

        with self._conexao() as conn:
            if self.usar_postgres:
                cur = conn.cursor()
                for item in resultado:
                    cur.execute("UPDATE inscricoes SET ordem = %s WHERE id = %s", (item["ordem"], item["inscricao_id"]))
                cur.execute("UPDATE etapas SET ordem_sorteada = 1 WHERE id = %s", (etapa_id,))
            else:
                for item in resultado:
                    conn.execute("UPDATE inscricoes SET ordem = ? WHERE id = ?", (item["ordem"], item["inscricao_id"]))
                conn.execute("UPDATE etapas SET ordem_sorteada = 1 WHERE id = ?", (etapa_id,))

        return resultado
