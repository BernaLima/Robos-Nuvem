import os
import requests
import firebase_admin
from firebase_admin import credentials, firestore

print("🔴📡 Iniciando o Radar AO VIVO (Live Score)...")

# 1. Configuração do Firebase
pasta_atual = os.path.dirname(os.path.abspath(__file__))
caminho_chave = os.path.join(pasta_atual, 'chave-mestra.json')

if not firebase_admin._apps:
    cred = credentials.Certificate(caminho_chave)
    firebase_admin.initialize_app(cred)
db = firestore.client()

# 2. Pega apenas os jogos que estão atualmente na vitrine do app
jogos_ref = db.collection('rodada_atual').stream()
batch = db.batch()
atualizacoes = 0

for jogo in jogos_ref:
    dados = jogo.to_dict()
    id_jogo = dados.get('id_jogo')
    status_banco = dados.get('status', '')

    # Se o jogo já acabou (post) e os pontos já foram pagos (calculado), o robô ignora
    if status_banco == 'post' and dados.get('calculado') == True:
        continue

    # 3. Bate na porta da ESPN especificamente para este jogo
    url = f"https://site.api.espn.com/apis/site/v2/sports/soccer/bra.2/summary?event={id_jogo}"
    
    try:
        # Adicionado headers para evitar bloqueios simples da API
        res = requests.get(url, headers={'User-Agent': 'Mozilla/5.0'})
        if res.status_code == 200:
            dados_espn = res.json()
            header = dados_espn.get('header', {}).get('competitions', [])[0]
            
            # --- CORREÇÃO SÊNIOR: MAPEAMENTO DE STATUS DETALHADO ---
            status_obj = header.get('status', {}).get('type', {})
            status_api = status_obj.get('state')      # 'pre', 'in', 'post'
            status_name = status_obj.get('name', '')  # Ex: 'STATUS_HALFTIME', 'STATUS_FINAL'
            is_completed = status_obj.get('completed', False)
            
            minuto = header['status'].get('displayClock', "0")
            
            competidores = header['competitors']
            mandante = next(c for c in competidores if c['homeAway'] == 'home')
            visitante = next(c for c in competidores if c['homeAway'] == 'away')
            
            placar_m = int(mandante.get('score', '0'))
            placar_v = int(visitante.get('score', '0'))
            
            # --- LÓGICA REFORMULADA DO RELÓGIO (O Pulo do Gato) ---
            if is_completed or status_name in ['STATUS_FULL_TIME', 'STATUS_FINAL']:
                relogio = "FIM"
                status_api = "post" # Força o status para encerrado se a API vacilar
            elif status_name == 'STATUS_HALFTIME':
                relogio = "INT"     # Exibe Intervalo de forma limpa
            elif status_api == 'in':
                # Limpa aspas extras e garante o formato 90'+3'
                minuto_limpo = minuto.replace("'", "")
                relogio = f"{minuto_limpo}'" if not minuto_limpo.isalpha() else minuto_limpo
            else:
                relogio = "0'"      # Pré-jogo ou indefinido

            # A MÁGICA: Só gasta o banco de dados se houve MUDANÇA real
            if (dados.get('status') != status_api or 
                dados.get('minuto') != relogio or 
                dados.get('mandante_placar') != placar_m or 
                dados.get('visitante_placar') != placar_v):
                
                print(f"⚽ MUDANÇA DETECTADA: {mandante['team']['name']} {placar_m} x {placar_v} {visitante['team']['name']} | {relogio}")
                
                doc_ref = db.collection('rodada_atual').document(jogo.id)
                batch.update(doc_ref, {
                    'status': status_api,
                    'minuto': relogio,
                    'mandante_placar': placar_m,
                    'visitante_placar': placar_v
                })
                atualizacoes += 1

    except Exception as e:
        print(f"⚠️ Erro ao buscar o jogo {id_jogo}: {e}")

# 4. Salva em lote
if atualizacoes > 0:
    batch.commit()
    print(f"✅ Sucesso! {atualizacoes} atualizações enviadas.")
else:
    print("⏸️ Sem mudanças detectadas.")