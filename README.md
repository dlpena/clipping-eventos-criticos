# Clipping de eventos críticos

Notícias de eventos críticos no Brasil (água e barragens, desastres, abastecimento e energia), triadas pelo
Claude e classificadas por gravidade e urgência. A prioridade é não publicar falso positivo.

Página: https://dlpena.github.io/clipping-eventos-criticos/

Duas telas sobre os mesmos dados: **Mapa** (pontos agrupados com contagem; clicar dá zoom e abre a ficha do
evento com os links das notícias) e **Régua** (raias por gravidade e eventos novos por hora).

## Como funciona

```
relógio (cron-job.org, 30 min, 7h às 0h) -> GitHub Actions -> python -m clipping.main
  1. coleta: Google Notícias por RSS          uma busca por termo, só o período desde a última rodada
  2. filtro sem custo                         link já visto, título repetido, exclusões pelo título
  3. passo 1, Haiku, lote de títulos          tira o que é claramente de outro assunto
  4. passo 2, Haiku, texto completo           extrai tipo, local, indicadores e um trecho literal
  5. travas de código                         o trecho tem de existir no texto; indicadores sobem a gravidade
  6. agrupamento                              várias notícias do mesmo evento viram um item
  7. passo 3, Sonnet, uma vez por evento      decide o que é publicado
                                              gravidade 3 e 4 em lote (metade do preço, até 10 min); 5 na hora
  8. site/dados/painel.json                   o arquivo que a página (a desenhar) vai ler
```

- **Janela de 72 horas.** Notícia publicada há mais de 72 h não entra, e um evento sai da página 72 h depois da
  última notícia somada a ele. Cada notícia nova sobre o evento renova o prazo. O histórico de cada dia fica em
  `data/arquivo/`.
- **Incremental.** Notícia já vista (mesmo link, ou mesmo título) não volta ao Claude. A lista fica em
  `data/vistos.json` por 7 dias. Notícia nova de um evento já publicado só acrescenta a fonte; o Sonnet é
  chamado de novo apenas se a gravidade subir.
- **Aviso de chuva não é evento.** Aviso meteorológico do Inmet ou da Defesa Civil sem fato ocorrido fica em
  acompanhamento (gravidade 2) e não vai à página. Alerta de risco localizado (um rio, uma barragem, um
  município, com risco concreto de inundação) continua publicável.
- **Eventos repetidos são juntados.** Na confirmação, o Sonnet vê os eventos já publicados no mesmo estado e
  pode dizer que é o mesmo acontecimento; as fontes se somam e os outros municípios ficam em `outros_locais`.
- **O que foi barrado fica registrado** em `data/descartes.json` (3 dias), com a etapa e o motivo. É onde se
  confere se a triagem está deixando passar evento real.
- **Sem falso positivo de leitura:** o evento só é publicado se o trecho citado pelo modelo existir
  literalmente no texto baixado. Notícia sem texto completo, de um veículo só, espera uma segunda fonte.
- **Limite do método:** o Claude confirma o que os textos dizem, e não o fato. Notícia errada ou exagerada
  passa. O número de veículos que relatam o evento vai no item para ajudar a julgar.

## Ajustes do dia a dia

Todos se fazem pelo site do GitHub: abra o arquivo, clique no lápis, altere e salve.

| Quero | Arquivo |
|---|---|
| Acrescentar um termo, fixo ou do momento (com data de validade) | `config/termos.yml` |
| Mudar a busca, o período ou os sites barrados da seção "ANA na mídia" | `config/termos.yml`, bloco `ana_na_midia` |
| Acompanhar um desastre em andamento numa aba própria, trocar o caso ou encerrá-lo | `config/termos.yml`, bloco `caso` (carga dos dias já passados: `python -m clipping.caso --horas 48`) |
| Barrar um tipo de título que nunca é evento | `config/exclusoes.yml` |
| Mudar o que conta como grave, ou acrescentar exemplos | `config/rubrica.md` |
| Trocar modelo, teto de gasto diário e mensal, horário das rodadas | `config/modelos.yml` |
| Mudar a frequência | no cron-job.org (abaixo) |

## Rodar no computador

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env        # e preencha ANTHROPIC_API_KEY no .env
.\.venv\Scripts\python.exe -m clipping.main --sem-claude      # mede o volume, não gasta nada
.\.venv\Scripts\python.exe -m clipping.main --limite 10       # tria 10 notícias
.\.venv\Scripts\python.exe -m clipping.main --teste           # teste: o gasto não conta para os tetos
.\.venv\Scripts\python.exe -m unittest discover -s tests      # testes das travas
```

O resultado de cada rodada fica em `site/dados/painel.json`.

## Como está publicado

- **Repositório:** `dlpena/clipping-eventos-criticos`, público. O GitHub Pages publica a pasta `site/` a cada
  rodada do workflow `.github/workflows/clipping.yml`.
- **Chave da API:** segredo `ANTHROPIC_API_KEY` do repositório. No Console da Anthropic, a chave fica no espaço
  de trabalho `clipping-eventos-criticos`, com limite de US$ 60 por mês desde 16/12/2026 (antes, US$ 40), igual
  ao teto mensal do código.
- **Relógio:** job "Clipping eventos críticos" no cron-job.org, a cada 30 minutos, que dispara o workflow pela
  API do GitHub com um token restrito a este repositório (permissão Actions). O token vence em 03/03/2027.
  O `schedule` do workflow fica de reserva, de hora em hora.
- **Horário:** fora da janela de `config/modelos.yml` (7h à meia-noite) a rodada termina sem coletar nem gastar.
- Rodada atrasada ou repetida não duplica nada.

## Dados gerados

| Arquivo | Conteúdo |
|---|---|
| `site/dados/painel.json` | tudo o que a página vai mostrar: eventos publicados, avisos da rodada, gasto |
| `data/eventos.json` | eventos com notícia nas últimas 72 horas, com o status de cada um (publicado, monitorar, barrado, aguardando) |
| `data/ana.json` | seção "ANA na mídia": notícias dos últimos 7 dias em que a Agência é assunto ou fonte, fora da escala de gravidade (`clipping/ana.py`) |
| `data/caso.json` | caso em acompanhamento: notícias e notas oficiais sobre um desastre em andamento, desde o começo do caso; a aba sai depois de 7 dias sem notícia nova (`clipping/caso.py`) |
| `data/descartes.json` | o que foi barrado, em que etapa e por quê |
| `data/custo.json` | gasto por dia e por modelo, calculado pelo uso que a API devolve |
| `data/vistos.json`, `data/pendentes.json`, `data/estado.json` | controle do incremental |
| `data/arquivo/AAAA-MM-DD.json` | eventos publicados vistos pela primeira vez naquele dia |

Cada evento traz `cod_ibge`, `lat`, `lon` e `localizacao`. A coordenada vem de `config/municipios_ibge.csv`
(centroide do município, API do IBGE, gerado por `scripts/gera_municipios.py`), nunca do modelo. Sem
município reconhecido, o ponto é o centro da UF e o item avisa "ponto aproximado".

## Evoluções registradas

- **Página**, desenhada no Claude Design a partir do `painel.json`, antes de qualquer código de front-end.
- **Mapa do Brasil** com os eventos (os dados de posição já estão no `painel.json`).
- **Bot do Telegram** avisando quando entrar evento de gravidade 5.
- **Alertas oficiais do CEMADEN e do INMET**: os dois endereços públicos respondem e foram lidos em
  03/12/2026; a leitura chegou a ser escrita e foi retirada a pedido do Diego. Só voltam se ele pedir.
- **S2ID**: reconhecimentos federais de situação de emergência e calamidade, como selo de confirmação.
- **Defesa Civil Nacional (IDAP)**: não foi localizado feed público em tempo real; os dados abertos do MIDR
  saem em CSV mensal, com cerca de um mês de atraso. A página da Anatel sobre alertas de desastres (de 2024)
  aponta a consulta pública em `idap.mdr.gov.br`, mas esse endereço não resolveu em 03/12/2026. Falta achar o
  endereço atual e ver se ele expõe os alertas em formato legível por programa.
- **Cruzar com dados de estação** (cota e vazão), para confirmar o fato e não só o texto.
- **Avaliação**: conjunto de notícias rotuladas para medir falsos positivos e eventos perdidos, comparando
  Haiku + Sonnet com Sonnet puro.
