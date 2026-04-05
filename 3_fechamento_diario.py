import os
import requests
import firebase_admin
from firebase_admin import credentials, firestore

# ====================================================
# 1. CONEXÃO COM O FIREBASE
# ====================================================
print("Iniciando o Fechamento da Rodada (Robô das 03:00)...")
pasta_atual = os.path.dirname(os.path.abspath(__file__))
caminho_chave = os.path.join(pasta_atual, 'chave-mestra.json')

if not firebase_admin._apps:
    cred = credentials.Certificate(caminho_chave)
    firebase_admin.initialize_app(cred)
db = firestore.client()
headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)'}

# ====================================================
# 2. BUSCAR PLACARES REAIS NA ESPN
# ====================================================
print("🔄 Sincronizando placares reais com a ESPN...")
url_placar = "https://site.api.espn.com/apis/site/v2/sports/soccer/bra.2/scoreboard?dates=2026&limit=1000"

try:
    resposta = requests.get(url_placar, headers=headers)
    eventos_espn = resposta.json().get('events', [])
    
    jogos_atuais_ref = db.collection('rodada_atual').stream()
    
    for jogo_doc in jogos_atuais_ref:
        dados_db = jogo_doc.to_dict()
        id_jogo = dados_db['id_jogo']
        
        for ev in eventos_espn:
            if ev['id'] == id_jogo:
                status_name = ev['status']['type']['name']
                is_completed = ev['status']['type'].get('completed', False)
                
                if is_completed or status_name in ['STATUS_FULL_TIME', 'STATUS_FINAL']:
                    status_db = 'post'
                else:
                    status_db = ev['status']['type']['state']
                    
                competidores = ev['competitions'][0]['competitors']
                mandante = next(c for c in competidores if c['homeAway'] == 'home')
                visitante = next(c for c in competidores if c['homeAway'] == 'away')
                
                m_placar = int(mandante.get('score', 0))
                v_placar = int(visitante.get('score', 0))
                
                db.collection('rodada_atual').document(id_jogo).update({
                    'mandante_placar': m_placar,
                    'visitante_placar': v_placar,
                    'status': status_db
                })
                break
    print("✅ Placares sincronizados no banco!")
except Exception as e:
    print(f"❌ Erro ao buscar placares: {e}")

# ====================================================
# 3. A NOVA REGRA DE OURO (5, 3 e 2 PONTOS)
# ====================================================
def calcular_pontos(palpite_m, palpite_v, real_m, real_v):
    pontos = 0
    if real_m > real_v: tendencia_real = 'M'
    elif real_m < real_v: tendencia_real = 'V'
    else: tendencia_real = 'E'

    if palpite_m > palpite_v: tendencia_palpite = 'M'
    elif palpite_m < palpite_v: tendencia_palpite = 'V'
    else: tendencia_palpite = 'E'

    if tendencia_real == tendencia_palpite:
        pontos = 2  
        if tendencia_real != 'E':  
            if tendencia_real == 'M' and palpite_m == real_m: pontos = 3
            if tendencia_real == 'V' and palpite_v == real_v: pontos = 3
        if palpite_m == real_m and palpite_v == real_v:
            pontos = 5
    return pontos

# ====================================================
# 4. EXECUÇÃO PRINCIPAL
# ====================================================
try:
    jogos_atuais_ref = db.collection('rodada_atual').stream()
    jogos_atuais = list(jogos_atuais_ref)
    
    todos_encerrados = True
    tem_jogo = len(jogos_atuais) > 0
    
    for jogo in jogos_atuais:
        dados_jogo = jogo.to_dict()
        status_jogo = dados_jogo.get('status', '').lower()
        
        if status_jogo not in ['post', 'postponed', 'canceled']:
            todos_encerrados = False
            # 🚨 O RASTREADOR: Agora ele cagueta quem tá segurando a fila!
            print(f"🚨 TRAVA ATIVADA PELO JOGO: {dados_jogo.get('mandante_nome')} x {dados_jogo.get('visitante_nome')} | Status na ESPN: '{status_jogo}'")
            
    if tem_jogo and not todos_encerrados:
        print("\n⏳ A rodada ainda tem jogos pendentes na API. Os pontos só serão calculados quando a ESPN mudar todos para 'post'.")
    elif tem_jogo and todos_encerrados:
        print("\n🏆 A rodada acabou completamente! Iniciando o cálculo geral de pontos...")
        jogos_processados = 0
        
        for jogo in jogos_atuais:
            dados_jogo = jogo.to_dict()
            if dados_jogo.get('calculado') == True:
                continue 
                
            id_jogo = dados_jogo['id_jogo']
            real_m = dados_jogo['mandante_placar']
            real_v = dados_jogo['visitante_placar']
            status_j = dados_jogo.get('status', '').lower()
            
            if status_j in ['postponed', 'canceled']:
                continue 
            
            print(f"Calculando jogo: {dados_jogo['mandante_nome']} {real_m} x {real_v} {dados_jogo['visitante_nome']}")
            
            palpites = db.collection('palpites').where('id_jogo', '==', id_jogo).stream()
            
            for p in palpites:
                dados_palpite = p.to_dict()
                uid_usuario = dados_palpite['uid_usuario']
                palpite_m = dados_palpite['palpite_mandante']
                palpite_v = dados_palpite['palpite_visitante']
                
                pontos_ganhos = calcular_pontos(palpite_m, palpite_v, real_m, real_v)
                
                if pontos_ganhos > 0:
                    db.collection('usuarios').document(uid_usuario).update({
                        'pontos_totais': firestore.Increment(pontos_ganhos)
                    })
                
                db.collection('palpites').document(p.id).update({
                    'pontos_obtidos': pontos_ganhos
                })
            
            db.collection('rodada_atual').document(id_jogo).update({'calculado': True})
            jogos_processados += 1
            
        print(f"\n✅ Fechamento concluído com sucesso! {jogos_processados} jogos calculados.")
            
    else:
        print("Nenhum jogo no banco de dados para calcular hoje.")

except Exception as e:
    print(f"❌ Erro no cálculo: {e}")