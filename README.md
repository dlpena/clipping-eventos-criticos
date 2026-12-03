# Clipping de eventos críticos

Notícias de eventos críticos no Brasil (água e barragens, desastres, abastecimento e energia), triadas pelo
Claude e classificadas por gravidade e urgência. A prioridade é não publicar falso positivo.

Estado em 03/12/2026: o processamento está pronto e testado com a API simulada; a triagem real ainda não
rodou. **Ainda não existe página.** O front-end será desenhado no Claude Design antes de qualquer código, a
partir do `site/dados/painel.json` que cada rodada grava.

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
  8. site/dados/painel.json                   o arquivo que a página (a desenhar) vai ler
```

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

## Publicar

1. Criar o repositório público no GitHub e enviar o código.
2. Em Settings > Secrets and variables > Actions, criar o segredo `ANTHROPIC_API_KEY`.
3. Em Settings > Pages, escolher "GitHub Actions" como fonte.
4. No Console da Anthropic, definir um limite de gasto mensal para o workspace da chave (segunda trava).
5. Relógio: o cron do GitHub atrasa, então o disparo vem do [cron-job.org](https://cron-job.org). Criar um
   token "fine-grained" do GitHub só para este repositório, com permissão Actions: Read and write. No
   cron-job.org, um job a cada 30 minutos, das 7h às 23h30 (fuso America/Sao_Paulo):
   - URL: `https://api.github.com/repos/<usuario>/<repositorio>/actions/workflows/clipping.yml/dispatches`
   - Método POST, corpo `{"ref":"main"}`
   - Cabeçalhos: `Authorization: Bearer <token>`, `Accept: application/vnd.github+json`
   O `schedule` do workflow fica de reserva, de hora em hora. Rodada atrasada ou repetida não duplica nada.

## Dados gerados

| Arquivo | Conteúdo |
|---|---|
| `site/dados/painel.json` | tudo o que a página vai mostrar: eventos publicados, avisos da rodada, gasto |
| `data/eventos.json` | eventos dos últimos 7 dias, com o status de cada um (publicado, monitorar, barrado, aguardando) |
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
