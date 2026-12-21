import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).with_name('cadastro.db')
GROUPS = {
    '010': ('ME', 10000),
    '020': ('MP', 20000),
    '030': ('PA', 30000),  # Provisório: confirmar faixa existente antes de importar
    '140': ('OPEX', 14000),
    '180': ('PI', 180000),
}

def connect():
    con = sqlite3.connect(DB_PATH, timeout=10)
    con.row_factory = sqlite3.Row
    con.execute('PRAGMA foreign_keys=ON')
    return con

def initialize():
    with connect() as con:
        con.execute('''CREATE TABLE IF NOT EXISTS grupos (
            grupo TEXT PRIMARY KEY, nome TEXT NOT NULL, proximo_codigo INTEGER NOT NULL
        )''')
        con.execute('''CREATE TABLE IF NOT EXISTS itens (
            codigo TEXT PRIMARY KEY, grupo TEXT NOT NULL REFERENCES grupos(grupo),
            descricao TEXT NOT NULL, unidade TEXT NOT NULL, centro_custo TEXT,
            ativo INTEGER NOT NULL DEFAULT 1 CHECK(ativo IN (0,1)),
            criado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            atualizado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )''')
        for grupo, (nome, inicial) in GROUPS.items():
            con.execute('INSERT OR IGNORE INTO grupos VALUES (?,?,?)', (grupo, nome, inicial))

def create_item(grupo, descricao, unidade, centro_custo):
    descricao = descricao.strip()
    if not descricao or grupo not in GROUPS or not unidade.strip():
        raise ValueError('Preencha descrição, grupo e unidade.')
    con = connect()
    try:
        con.execute('BEGIN IMMEDIATE')
        row = con.execute('SELECT proximo_codigo FROM grupos WHERE grupo=?', (grupo,)).fetchone()
        codigo_num = row['proximo_codigo']
        # A restrição de unicidade no banco é a proteção final.
        while con.execute('SELECT 1 FROM itens WHERE codigo=?', (str(codigo_num),)).fetchone():
            codigo_num += 1
        codigo = str(codigo_num)
        con.execute('''INSERT INTO itens (codigo, grupo, descricao, unidade, centro_custo)
                       VALUES (?,?,?,?,?)''', (codigo, grupo, descricao, unidade.strip(), centro_custo.strip()))
        con.execute('UPDATE grupos SET proximo_codigo=? WHERE grupo=?', (codigo_num + 1, grupo))
        con.commit()
        return codigo
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()

def list_items(search='', grupo='Todos', include_inactive=True):
    query = '''SELECT i.codigo, i.descricao, i.grupo, g.nome AS categoria,
                      i.unidade, i.centro_custo, i.ativo
               FROM itens i JOIN grupos g ON g.grupo=i.grupo WHERE 1=1'''
    args = []
    if search.strip():
        query += ' AND (i.codigo LIKE ? OR i.descricao LIKE ?)'
        args += [f'%{search.strip()}%', f'%{search.strip()}%']
    if grupo != 'Todos':
        query += ' AND i.grupo=?'
        args.append(grupo)
    if not include_inactive:
        query += ' AND i.ativo=1'
    query += ' ORDER BY i.grupo, CAST(i.codigo AS INTEGER)'
    with connect() as con:
        return [dict(row) for row in con.execute(query, args)]

def update_item(codigo, descricao, unidade, centro_custo, ativo):
    if not descricao.strip() or not unidade.strip():
        raise ValueError('Descrição e unidade são obrigatórias.')
    with connect() as con:
        result = con.execute('''UPDATE itens SET descricao=?, unidade=?, centro_custo=?,
                                ativo=?, atualizado_em=CURRENT_TIMESTAMP WHERE codigo=?''',
                             (descricao.strip(), unidade.strip(), centro_custo.strip(), int(ativo), codigo))
        if result.rowcount != 1:
            raise ValueError('Código não encontrado.')
