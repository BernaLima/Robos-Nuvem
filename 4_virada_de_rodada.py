import os
import requests
import firebase_admin
from firebase_admin import credentials, firestore
from datetime import datetime, timedelta

print("🌅 Iniciando a Virada de Rodada (Robô Inteligente)...")

# 1. Conecta no Firebase
pasta_atual = os.path.dirname(os.path.abspath(__file__))
caminho_chave = os.path.join(pasta_atual, 'chave-mestra.json')

if not firebase_admin._apps:
    cred = credentials.Certificate(caminho_chave)
    firebase_admin.initialize_app(cred)
db = firestore.client()

# ====================================================
# LÓGICA DE VIRADA DE RODADA
# ====================================================
# 2. Verifica o status da rodada atual
jogos_atuais_ref = db.collection('rodada_atual').stream()
jogos_atuais = list(jogos_atuais_ref)

todos_encerrados = True
tem_jogo = len(jogos_atuais) > 0

for jogo in jogos_atuais:
    dados = jogo.to_dict()
    status = dados.get('status', '').lower()
    
    # 'post' = Encerrado. 'postponed' ou 'canceled' = Adiado/Cancelado (NÃO TRAVAM MAIS A RODADA)
    if status not in ['post', 'postponed', 'canceled']:
        todos_encerrados = False
        break

if tem_jogo and not todos_encerrados:
    print("Ainda tem bola rolando ou jogo pendente na rodada atual. Voltando a dormir... 😴")
else:
    print("Rodada atual 100% finalizada (ou tem jogos adiados)! Preparando a virada...")
    
    # 3. Descobre qual é a rodada atual no sistema
    doc_sistema = db.collection('sistema').document('geral').get()
    rodada_velha_num = 1
    if doc_sistema.exists and 'rodada_atual' in doc_sistema.to_dict():
        rodada_velha_num = int(doc_sistema.to_dict()['rodada_atual'])
    
    # 4. Arquiva os jogos velhos (Separa normais de Adiados)
    if tem_jogo:
        print(f"Arquivando jogos da Rodada {rodada_velha_num} para o Histórico e Adiados...")
        batch_historico = db.batch()
        
        for jogo in jogos_atuais:
            dados_j = jogo.to_dict()
            # 👉 INTELIGÊNCIA: Força a rodada velha na hora de arquivar
            dados_j['rodada'] = rodada_velha_num 
            status_jogo = dados_j.get('status', '').lower()
            
            if status_jogo in ['postponed', 'canceled']:
                ref_adiado = db.collection('jogos_adiados').document(jogo.id)
                batch_historico.set(ref_adiado, dados_j)
            else:
                ref_hist = db.collection('jogos_historico').document(jogo.id)
                batch_historico.set(ref_hist, dados_j)
                
            batch_historico.delete(jogo.reference)
            
        batch_historico.commit()
        print("✅ Jogos antigos e adiados separados e arquivados com sucesso!")
        
        nova_rodada_num = rodada_velha_num + 1
        db.collection('sistema').document('geral').set({'rodada_atual': nova_rodada_num}, merge=True)
        print(f"👉 Sistema atualizado para a Rodada {nova_rodada_num}!")
    else:
        nova_rodada_num = rodada_velha_num

    # 5. Puxa os escudos perfeitos do banco de dados
    print("Carregando escudos de alta qualidade do banco...")
    times_db = db.collection('times_serie_b').stream()
    escudos = {}
    for t in times_db:
        dados_time = t.to_dict()
        escudos[dados_time['id_time_api']] = dados_time.get('url_escudo', '')

    # 6. 🚀 CALENDÁRIO INTELIGENTE: Pega de hoje até 20 dias pra frente sozinho!
    hoje = datetime.now()
    futuro = hoje + timedelta(days=20)
    
    data_inicio = hoje.strftime('%Y%m%d')
    data_fim = futuro.strftime('%Y%m%d')
    
    url = f"https://site.api.espn.com/apis/site/v2/sports/soccer/bra.2/scoreboard?dates={data_inicio}-{data_fim}&limit=50"
    
    try:
        resposta = requests.get(url)
        dados = resposta.json()
        novos_jogos = dados.get('events', [])
        
        if len(novos_jogos) == 0:
            print("Nenhum jogo novo agendado na ESPN para esse período.")
        else:
            jogos_da_rodada = []
            times_inclusos = set() 
            
            for jogo in novos_jogos:
                if jogo['status']['type']['state'] != 'pre':
                    continue
                    
                times = jogo['competitions'][0]['competitors']
                mandante = [t for t in times if t['homeAway'] == 'home'][0]
                visitante = [t for t in times if t['homeAway'] == 'away'][0]
                
                id_m = mandante['team']['id']
                id_v = visitante['team']['id']
                
                if id_m not in times_inclusos and id_v not in times_inclusos:
                    jogos_da_rodada.append(jogo)
                    times_inclusos.add(id_m) 
                    times_inclusos.add(id_v) 
                
                if len(jogos_da_rodada) == 10:
                    break

            print(f"✅ Filtro aplicado! {len(jogos_da_rodada)} jogos perfeitos encontrados. Injetando no app...")
            
            batch_novos = db.batch()
            
            for jogo in jogos_da_rodada:
                id_jogo = jogo['id']
                data_jogo = jogo['date']
                status_geral = jogo['status']['type']['state']
                
                times = jogo['competitions'][0]['competitors']
                mandante = [t for t in times if t['homeAway'] == 'home'][0]
                visitante = [t for t in times if t['homeAway'] == 'away'][0]
                
                id_m = mandante['team']['id']
                id_v = visitante['team']['id']
                
                img_mandante = escudos.get(id_m, "")
                img_visitante = escudos.get(id_v, "")
                
                ref_novo_jogo = db.collection('rodada_atual').document(id_jogo)
                batch_novos.set(ref_novo_jogo, {
                    'id_jogo': id_jogo,
                    'rodada': nova_rodada_num,  # 🎯 O CARIMBO SÊNIOR! A ESPN NÃO MANDA MAIS AQUI!
                    'data_jogo': data_jogo,
                    'status': status_geral,
                    'minuto': "0'",
                    'periodo': 0,
                    'mandante_id': id_m,
                    'mandante_nome': mandante['team']['name'],
                    'mandante_escudo': img_mandante,
                    'mandante_placar': 0,
                    'visitante_id': id_v,
                    'visitante_nome': visitante['team']['name'],
                    'visitante_escudo': img_visitante,
                    'visitante_placar': 0,
                    'calculado': False
                })
            
            batch_novos.commit()
            print(f"🚀 Injeção concluída! O painel tá abastecido com a Rodada {nova_rodada_num} garantida.")
            
    except Exception as e:
        print(f"❌ Erro ao buscar nova rodada: {e}")