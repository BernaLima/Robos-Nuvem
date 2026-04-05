import os
import requests
import unicodedata
import re
import firebase_admin
from firebase_admin import credentials, firestore

# ==========================================
# 1. FUNÇÃO PARA PADRONIZAR O NOME DO TIME
# ==========================================
def formatar_id_time(nome):
    nome_limpo = ''.join(c for c in unicodedata.normalize('NFD', nome) if unicodedata.category(c) != 'Mn')
    nome_limpo = re.sub(r'\s+', '-', nome_limpo).lower()
    nome_limpo = re.sub(r'[^\w\-]+', '', nome_limpo)
    
    dicionario = {
        "america-mg": "america-mineiro",
        "atletico-go": "atletico-goianiense",
        "athletic-club": "athletic",
        "operario": "operario-pr",
        "botafogo": "botafogo-sp"
    }
    return dicionario.get(nome_limpo, nome_limpo)

# ==========================================
# 2. CONEXÃO COM O FIREBASE
# ==========================================
print("🔗 Conectando ao Firebase...")
pasta_atual = os.path.dirname(os.path.abspath(__file__))
caminho_chave = os.path.join(pasta_atual, 'chave-mestra.json')

if not firebase_admin._apps:
    cred = credentials.Certificate(caminho_chave)
    firebase_admin.initialize_app(cred)
db = firestore.client()
headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)'}

# ==========================================
# 3. BUSCA DO HISTÓRICO E CÁLCULO DAS BOLINHAS
# ==========================================
print("\n⚽ Buscando histórico apenas para calcular a sequência de bolinhas...")
url_placar = "https://site.api.espn.com/apis/site/v2/sports/soccer/bra.2/scoreboard?dates=2026&limit=1000"
sequencia_times = {}

try:
    resposta_placar = requests.get(url_placar, headers=headers)
    dados_placar = resposta_placar.json()
    eventos = dados_placar.get('events', [])
    
    eventos_ordenados = sorted(eventos, key=lambda x: x['date'])
    
    for evento in eventos_ordenados:
        status = evento['status']['type']['name']
        is_completed = evento['status']['type'].get('completed', False)
        
        # 🛡️ Pega qualquer jogo finalizado da Série B
        if is_completed or status in ['STATUS_FULL_TIME', 'STATUS_FINAL']:
            competidores = evento['competitions'][0]['competitors']
            mandante_data = next(c for c in competidores if c['homeAway'] == 'home')
            visitante_data = next(c for c in competidores if c['homeAway'] == 'away')
            
            mandante_nome = mandante_data['team']['name']
            visitante_nome = visitante_data['team']['name']
            m_id = formatar_id_time(mandante_nome)
            v_id = formatar_id_time(visitante_nome)
            
            mandante_placar = int(mandante_data['score'])
            visitante_placar = int(visitante_data['score'])
            
            # 🚀 CÁLCULO DA SEQUÊNCIA (Sem salvar nada no banco de jogos!)
            if m_id not in sequencia_times: sequencia_times[m_id] = []
            if v_id not in sequencia_times: sequencia_times[v_id] = []
            
            if mandante_placar > visitante_placar:
                sequencia_times[m_id].append('V')
                sequencia_times[v_id].append('D')
            elif visitante_placar > mandante_placar:
                sequencia_times[m_id].append('D')
                sequencia_times[v_id].append('V')
            else:
                sequencia_times[m_id].append('E')
                sequencia_times[v_id].append('E')

    # Corta pra deixar só os 5 últimos jogos de cada time
    for t_id in sequencia_times:
        sequencia_times[t_id] = sequencia_times[t_id][-5:]

    print(f"✅ Sequências calculadas com sucesso! Histórico preservado.")

except Exception as e:
    print(f"❌ Erro crítico ao buscar os placares: {e}")

# ==========================================
# 4. BUSCA DA TABELA OFICIAL (API ESPN) E ANEXA AS BOLINHAS
# ==========================================
print("\n📊 Buscando a tabela oficial da Série B...")
url_espn = "https://site.api.espn.com/apis/v2/sports/soccer/bra.2/standings"

try:
    resposta = requests.get(url_espn, headers=headers)
    dados = resposta.json()
    times = dados['children'][0]['standings']['entries']
    
    if len(times) == 0:
        print("❌ Nenhum time encontrado na API no momento.")
    else:
        for time_data in times:
            time_info = time_data['team']
            stats = time_data['stats']
            
            nome_time = time_info.get('name', 'Desconhecido')
            id_banco = formatar_id_time(nome_time)
            
            posicao = 0; pontos = 0; jogos = 0; vitorias = 0
            empates = 0; derrotas = 0; saldo_gols = 0
            
            for s in stats:
                nome_stat = s.get('name', '')
                valor = int(s.get('value', 0))
                
                if nome_stat == 'rank': posicao = valor
                elif nome_stat == 'points': pontos = valor
                elif nome_stat == 'gamesPlayed': jogos = valor
                elif nome_stat == 'wins': vitorias = valor
                elif nome_stat == 'ties': empates = valor
                elif nome_stat == 'losses': derrotas = valor
                elif nome_stat == 'pointDifferential': saldo_gols = valor

            seq_final = sequencia_times.get(id_banco, [])

            print(f"Atualizando Tabela: {posicao}º - {nome_time} ({pontos} pts) | Sequência: {seq_final}")
            
            db.collection('tabela_serieb').document(id_banco).set({
                'id': id_banco,
                'nome': nome_time,
                'posicao': posicao,
                'pontos': pontos,
                'jogos': jogos,
                'vitorias': vitorias,
                'empates': empates,
                'derrotas': derrotas,
                'saldo_gols': saldo_gols,
                'sequencia': seq_final,
                'ultima_atualizacao': firestore.SERVER_TIMESTAMP
            }, merge=True)
            
        print("\n✅ Sucesso Absoluto! Tabela e Bolinhas sincronizadas em tempo real!")

except Exception as e:
    print(f"❌ Erro crítico ao buscar a tabela: {e}")