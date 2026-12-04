# Contexto do projeto: Bot Telegram de Monitoramento TI

## Objetivo
Bot do Telegram para a equipe de TI que reúne:
1. Status dos problemas do Zabbix via API.
2. Monitoramento de links HTTP.
3. Uma tela de eventos.
4. Alertas automáticos em um supergrupo, roteados por tópico.

## Stack e ambiente
- Python 3.14, `python-telegram-bot` 22.x (async), `requests`, `python-dotenv`
- Desenvolvimento no Windows/PowerShell, com execução por `python bot.py`
- Zabbix 6.4+ autenticado pelo header `Authorization: Bearer`
- Implantação em Linux com Docker Compose (`docker compose up -d`)

## Arquivos principais
- `bot.py`: registra handlers, inicializa e encerra os loops.
- `config.py`: carrega variáveis do `.env` e a lista `links.json`.
- `handlers.py` e `keyboards.py`: comandos e menus.
- `http_monitor.py`: checagem e estado dos links HTTP.
- `zabbix.py`: consultas e alertas de novos problemas.
- `notify.py`: rotina única de envio para o supergrupo/tópicos.
- `.env`: credenciais locais; nunca versionar. Modelo em `.env.example`.

## Configuração
- `BOT_TOKEN`: token do bot do Telegram.
- `ZABBIX_URL` e `ZABBIX_API_TOKEN`: acesso à API do Zabbix.
- `ALERT_CHAT_ID`: ID do supergrupo que recebe os alertas. Vazio desativa alertas sem impedir a inicialização.
- `ALERT_THREAD_ZABBIX`: tópico de alertas Zabbix; vazio ou `1` envia ao General.
- `ALERT_THREAD_HTTP`: tópico dos alertas HTTP; vazio ou `1` envia ao General.
- `HTTP_ALERT_QUIET_START` e `HTTP_ALERT_QUIET_END`: janela diária de silêncio dos alertas HTTP, no horário local do processo (padrão `22:00`–`06:00`). No Docker, o fuso padrão é `America/Sao_Paulo`. Se iguais, a janela fica desativada; valores inválidos geram aviso e usam o padrão.
- `EMAIL_SMTP_HOST`, `EMAIL_SMTP_PORT`, `EMAIL_SMTP_USER`, `EMAIL_SMTP_PASSWORD`, `EMAIL_FROM`, `EMAIL_TO` e `EMAIL_SMTP_TLS`: configuração opcional dos relatórios por e-mail. Enquanto houver campos vazios, o envio fica desativado.
- `EMAIL_REPORT_END_TIME`: horário local para envio do PDF diário e do resumo semanal de sexta-feira (padrão `18:00`).
- `ALLOWED_CHAT_IDS`: IDs separados por vírgula autorizados a usar comandos. Vazio nega comandos, exceto `/id` e `/thread`.
- `LINKS_FILE`, `LOG_FILE`, `LOG_LEVEL` e `LOG_FILE_LEVEL`: caminho da lista de links e opções de logging.

## Comandos e menus
- `/start` e `/menu`: menu principal (requer autorização).
- `/status`: resumo de problemas por severidade.
- `/eventos`: eventos recentes do Zabbix.
- `/links`: estado dos links HTTP.
- `/id`: mostra o ID do chat e é público.
- `/thread`: mostra `chat_id` e `message_thread_id` e é público.
- `/testealerta`: envia um teste aos destinos de tópico do Zabbix e HTTP (requer autorização).
- `/chats`: mostra o destino de alertas e a lista de chats autorizados.
- `/ajuda`: lista de comandos.

## Monitor HTTP
- Links definidos em `links.json`, com `nome`, `url` e opções `ssl`/`timeout`.
- `CHECK_INTERVAL`, `HTTP_TIMEOUT` e `HTTP_OK_ABAIXO_DE` controlam as checagens.
- `FALHAS_PARA_ALERTA = 2` confirma uma queda após duas falhas consecutivas.
- `SUCESSOS_PARA_RECUPERAR = 1` confirma recuperação após um sucesso.
- A primeira checagem após iniciar estabelece o estado inicial e não envia alerta.
- Uma transição confirmada envia somente um alerta para o tópico HTTP; o alerta de recuperação informa o tempo fora do ar.
- Durante `HTTP_ALERT_QUIET_START`–`HTTP_ALERT_QUIET_END`, as checagens continuam, mas as transições são guardadas em memória e não geram alertas individuais.
- Ao terminar a janela (inclusive quando atravessa a meia-noite), um resumo único com todas as quedas e recuperações é enviado ao tópico HTTP; sem transições, informa que não houve mudanças. O mesmo resumo é enviado por e-mail em PDF.
- Um relatório diário é enviado no horário `EMAIL_REPORT_END_TIME`; às sextas-feiras, também é enviado um resumo dos últimos sete dias. Esses PDFs incluem o status atual dos links, problemas Zabbix e até dez eventos recentes do período. O envio usa SMTP configurado no `.env` e não requer dependências adicionais.
- Alertas do Zabbix, comandos e menus permanecem ativos durante a janela quieta. O bot usa o fuso local do processo.
- `ESTADO` e os contadores são mantidos em memória e reiniciam junto com o bot.

## Envio e segurança
- `notify.enviar` envia HTML com prévia de links desativada e divide mensagens por linhas; os resumos quietos também usam essa rotina.
- Thread ausente ou `1` é omitida na chamada Telegram, usando o tópico General.
- Erros `Forbidden`/`BadRequest` são registrados uma vez por destino; `RetryAfter` aguarda e tenta novamente, até três tentativas.
- Conteúdo dinâmico de alertas é escapado com `html.escape`.
- O logger `httpx` fica em WARNING para evitar expor URLs de requisição nos logs.
- Sem `ALLOWED_CHAT_IDS`, comandos são negados por padrão, com exceção de `/id` e `/thread`.

## Roadmap
1. Menus e comandos básicos (feito).
2. Monitoramento HTTP, anti-flapping e janela quieta com resumo de transições (feito).
3. Segurança básica, alertas por tópico, `/thread` e `/testealerta` (feito).
4. Persistir em SQLite mudanças de links e problemas do Zabbix.
5. Criar uma tela unificada de eventos com ordenação e paginação.
6. Completar detalhes de host e horário nos eventos do Zabbix.
7. Configurar execução como serviço no Windows, com logs rotativos.

## Notas de operação
- Adicione o bot ao supergrupo e confirme que ele pode enviar mensagens.
- Para descobrir IDs, use `/id` no grupo e `/thread` dentro de cada tópico.
- Se ocorrer `Chat not found`, confirme o ID e as permissões do bot. Para tópicos inválidos, confira o `message_thread_id`.
- O estado do monitor e o baseline do push do Zabbix são em memória.

## Implantação com Docker em Linux
1. Copie o projeto para o servidor e crie `.env` a partir de `.env.example`.
2. Preencha `BOT_TOKEN`, `ZABBIX_URL` e `ZABBIX_API_TOKEN`; configure o SMTP se quiser os relatórios por e-mail. Não use os valores de exemplo.
3. Execute `docker compose up -d --build` no diretório do projeto.
4. Acompanhe com `docker compose logs -f bot` e verifique o estado com `docker compose ps`.

O container usa o fuso `America/Sao_Paulo`, roda sem root, não publica portas e reinicia após falhas. Os logs persistem no volume Docker `bot_data`; `links.json` é montado somente para leitura. Para aplicar alterações nesse arquivo, reinicie o serviço com `docker compose restart bot`.
