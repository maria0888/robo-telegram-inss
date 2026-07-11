import os
import pandas as pd
import requests
import io
import time
import schedule
import telebot
from threading import Thread
from datetime import datetime
from cryptography.fernet import Fernet

# ==============================================================================
# CONFIGURAÇÕES DE LINKS, TOKENS E SEGURANÇA (Seguras para o Render/GitHub)
# ==============================================================================
# O código tenta puxar do servidor. Se não achar (como no seu PC), usa o padrão.
LINK_GOOGLE_SHEETS = os.getenv("LINK_GOOGLE_SHEETS", "https://docs.google.com/spreadsheets/d/1j1BsqPjNvK-lk6CTN9wiLzcyxBw3XQHWDgHN2hBXGLg/edit?usp=sharing")
TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN", "SEU_TOKEN_AQUI_APENAS_PARA_TESTE_LOCAL")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "-1004427213506")
SENHA_MESTRA_TEXTO = os.getenv("SENHA_MESTRA_TEXTO", "Senha@2025")

# Chave interna para o robô trancar o arquivo na memória dele
CHAVE_INTERNA = Fernet.generate_key()
cipher_suite = Fernet(CHAVE_INTERNA)

# Inicializa o bot para ouvir o grupo
bot = telebot.TeleBot(TELEGRAM_TOKEN)

# Variável global para guardar o relatório criptografado na memória do robô
relatorio_trancado_memoria = None
# ==============================================================================

if "/edit" in LINK_GOOGLE_SHEETS:
    link_corrigido = LINK_GOOGLE_SHEETS.split("/edit")[0] + "/export?format=csv"
else:
    link_corrigido = LINK_GOOGLE_SHEETS

def criar_tabela_html(df_filtrado, titulo, cor_cabecalho):
    if df_filtrado.empty:
        return f"<p style='color: #777; font-style: italic;'>Nenhum cliente nesta situação no momento.</p>"
    
    html = f"""
    <h3 style="color: {cor_cabecalho}; margin-top: 25px; font-family: Arial, sans-serif; border-bottom: 2px solid {cor_cabecalho}; padding-bottom: 5px;">{titulo} ({df_filtrado.shape[0]})</h3>
    <table style="width: 100%; border-collapse: collapse; font-family: Arial, sans-serif; font-size: 12px; margin-bottom: 20px;">
        <thead>
            <tr style="background-color: {cor_cabecalho}; color: white; text-align: left;">
                <th style="padding: 10px; border: 1px solid #ddd;">NOME</th>
                <th style="padding: 10px; border: 1px solid #ddd;">SITUAÇÃO</th>
                <th style="padding: 10px; border: 1px solid #ddd;">ÚLTIMA CONSULTA</th>
                <th style="padding: 10px; border: 1px solid #ddd;">REQUERIMENTO ASSISTENCIAL</th>
                <th style="padding: 10px; border: 1px solid #ddd; text-align: center;">AÇÃO INSS</th>
            </tr>
        </thead>
        <tbody>
    """
    for i, (_, row) in enumerate(df_filtrado.iterrows()):
        bg_color = "#f9f9f9" if i % 2 == 0 else "#ffffff"
        nome = row.get(df_filtrado.columns[0], '-')
        situacao = row.get(df_filtrado.columns[1], '-')
        consulta = row.get('CONSULTA_FORMATADA', '-')
        req = row.get(df_filtrado.columns[4], '-') if len(df_filtrado.columns) > 4 else '-'
        
        cpf_cliente = row.get('CPF', row.get('DOCUMENTO', ''))
        cpf_limpo = ''.join(filter(str.isdigit, str(cpf_cliente)))
        link_inss = f"https://meu.inss.gov.br/"
        
        botao_inss = f"""
        <a href="{link_inss}" target="_blank" style="background-color: #0056b3; color: white; padding: 5px 10px; text-decoration: none; border-radius: 4px; font-weight: bold; font-size: 11px; display: inline-block;">
            🔍 INSS ({cpf_limpo if cpf_limpo else 'Ver'})
        </a>
        """
        html += f"""
            <tr style="background-color: {bg_color};">
                <td style="padding: 8px; border: 1px solid #ddd; font-weight: bold;">{nome}</td>
                <td style="padding: 8px; border: 1px solid #ddd;">{situacao}</td>
                <td style="padding: 8px; border: 1px solid #ddd;">{consulta}</td>
                <td style="padding: 8px; border: 1px solid #ddd;">{req}</td>
                <td style="padding: 8px; border: 1px solid #ddd; text-align: center;">{botao_inss}</td>
            </tr>
        """
    html += "</tbody></table>"
    return html

def rotina_gerar_relatorio():
    global relatorio_trancado_memoria
    try:
        print(f"⏳ [{datetime.now().strftime('%H:%M:%S')}] Buscando dados da planilha...")
        df = pd.read_csv(link_corrigido, skiprows=10)
        df = df.dropna(how='all', axis=1).dropna(how='all', axis=0)
        df.columns = df.columns.str.strip().str.upper()
        
        col_situacao = df.columns[1]
        col_consulta = df.columns[2]
        col_pericia = df.columns[7] if len(df.columns) > 7 else df.columns[-1]

        df['CONSULTA_DT'] = pd.to_datetime(df[col_consulta], format='%d/%m/%Y', errors='coerce')
        df['CONSULTA_FORMATADA'] = df['CONSULTA_DT'].dt.strftime('%d/%m/%Y').fillna(df[col_consulta])
        df['PERICIA_DT'] = pd.to_datetime(df[col_pericia], format='%d/%m/%Y', errors='coerce')

        df_pericia = df[df[col_situacao].astype(str).str.contains('PERÍCIA|PERICIA|MARCADA', na=False, case=False)].copy().sort_values(by='PERICIA_DT', ascending=True)
        df_resultados = df[df[col_situacao].astype(str).str.contains('DEFERIDO|INDEFERIDO', na=False, case=False)].copy()
        df_exigencias = df[df[col_situacao].astype(str).str.contains('EXIGÊNCIA|EXIGENCIA|CUMPRIR', na=False, case=False)].copy()
        df_analise = df[df[col_situacao].astype(str).str.contains('ANÁLISE|ANALISE', na=False, case=False)].copy().sort_values(by='CONSULTA_DT', ascending=True)

        html_completo = f"""<!DOCTYPE html>
        <html>
        <head><meta charset="utf-8"><title>Relatório</title></head>
        <body style="background-color: #f4f6f9; padding: 20px; font-family: Arial, sans-serif;">
            <div style="max-width: 1000px; margin: 0 auto; background-color: white; padding: 30px; border-radius: 8px;">
                <div style="background-color: #1e3d59; color: white; padding: 20px; border-radius: 6px; text-align: center; margin-bottom: 25px;">
                    <h1 style="margin: 0; font-size: 24px;">📋 RELATÓRIO DE MONITORAMENTO COMPACTO</h1>
                    <p style="margin: 5px 0 0 0; opacity: 0.8; font-size: 14px;">Acesso Liberado via Senha Mestra</p>
                </div>
                {criar_tabela_html(df_pericia, "🔵 Perícias Agendadas", "#4a148c")}
                {criar_tabela_html(df_exigencias, "🟡 Cumprimento de Exigências", "#f57f17")}
                {criar_tabela_html(df_analise, "⚪ Clientes em Análise", "#0d47a1")}
                {criar_tabela_html(df_resultados, "🟢 Resultados Finais", "#1b5e20")}
            </div>
        </body>
        </html>"""

        # Encripta e joga na memória temporária do script
        dados_html = html_completo.encode('utf-8')
        relatorio_trancado_memoria = cipher_suite.encrypt(dados_html)
        
        # Avisa no Telegram que o relatório está aguardando a senha
        aviso = f"🔔 *Novo Relatório Disponível!* ({datetime.now().strftime('%d/%m/%Y %H:%M')})\n\nDigite a *chave mestra* neste grupo para liberar o arquivo aberto."
        bot.send_message(TELEGRAM_CHAT_ID, aviso, parse_mode="Markdown")
        print("🔐 Relatório gerado e aguardando liberação por senha no grupo.")

    except Exception as e:
        print(f"⚠️ Erro ao gerar relatório: {e}")

# --- MONITOR DE MENSAGENS DO GRUPO ---
@bot.message_handler(func=lambda msg: str(msg.chat.id) == TELEGRAM_CHAT_ID)
def verificar_senha(message):
    global relatorio_trancado_memoria
    
    # Se a pessoa digitou a senha correta
    if message.text.strip() == SENHA_MESTRA_TEXTO:
        if relatorio_trancado_memoria is None:
            bot.reply_to(message, "📭 Não há nenhum relatório gerado recentemente na memória. Aguarde o próximo horário ou force uma execução.")
            return
        
        bot.reply_to(message, "🔓 Chave correta! Descriptografando e enviando relatório...")
        
        try:
            # Descriptografa o relatório que estava guardado na memória
            dados_html = cipher_suite.decrypt(relatorio_trancado_memoria)
            
            # Prepara o arquivo aberto (.html) para envio direto
            arquivo_aberto = io.BytesIO(dados_html)
            arquivo_aberto.name = f"RELATORIO_{datetime.now().strftime('%Y%m%d_%H%M')}.html"
            
            # Envia o arquivo limpo que abre direto no navegador
            bot.send_document(TELEGRAM_CHAT_ID, arquivo_aberto, caption="📋 Aqui está o seu relatório pronto para leitura!")
            print("🎉 Relatório aberto entregue com sucesso após validação de senha!")
            
        except Exception as e:
            bot.reply_to(message, f"⚠️ Erro ao processar o arquivo: {e}")
            
    # Se digitou algo que parece uma tentativa de senha mas errou (opcional)
    elif message.text.isdigit() and len(message.text) == len(SENHA_MESTRA_TEXTO):
        bot.reply_to(message, "❌ Chave mestra incorreta. Tente novamente.")

# --- AGENDADOR (Usado apenas se rodar no PC ou VPS) ---
def rodar_agendador():
    # Roda apenas de Segunda a Sexta às 07:00
    schedule.every().monday.at("07:00").do(rotina_gerar_relatorio)
    schedule.every().tuesday.at("07:00").do(rotina_gerar_relatorio)
    schedule.every().wednesday.at("07:00").do(rotina_gerar_relatorio)
    schedule.every().thursday.at("07:00").do(rotina_gerar_relatorio)
    schedule.every().friday.at("07:00").do(rotina_gerar_relatorio)

    # Roda apenas de Segunda a Sexta às 16:50
    schedule.every().monday.at("16:50").do(rotina_gerar_relatorio)
    schedule.every().tuesday.at("16:50").do(rotina_gerar_relatorio)
    schedule.every().wednesday.at("16:50").do(rotina_gerar_relatorio)
    schedule.every().thursday.at("16:50").do(rotina_gerar_relatorio)
    schedule.every().friday.at("16:50").do(rotina_gerar_relatorio)

    while True:
        schedule.run_pending()
        time.sleep(10)

# Inicializa o Agendador em uma linha separada (Thread)
thread_agenda = Thread(target=rodar_agendador)
thread_agenda.daemon = True
thread_agenda.start()

print("🎯 Robô Ligado com Sucesso!")
print(f"🔑 Chave Mestra configurada como: '{SENHA_MESTRA_TEXTO}'")
print("⏰ Monitorando horários de dias úteis: 07:00 e 16:50. Aguardando comandos no grupo...")

# Inicia o robô para ficar escutando o grupo sem parar
bot.infinity_polling()