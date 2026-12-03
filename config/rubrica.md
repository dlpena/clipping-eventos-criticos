# Rubrica de classificação

Este texto entra no prompt do Claude. Pode ser editado; a rodada seguinte já usa a versão nova.

## O que é evento crítico publicável

Um fato **real, em curso ou ocorrido nas últimas 72 horas, no Brasil**, descrito pela notícia como acontecido
(não como hipótese), em um destes temas:

- **agua_barragens**: cheia, inundação ou enchente de rio; seca ou estiagem com impacto (rio em nível crítico,
  navegação interrompida, situação de emergência); barragem ou reservatório com rompimento, vazamento,
  galgamento, risco de rompimento, nível de emergência, abertura de comportas ou vertimento com impacto a
  jusante; acidente em usina hidrelétrica.
- **desastres**: deslizamento, enxurrada, alagamento com vítimas ou desabrigados; situação de emergência ou
  calamidade pública decretada por causa natural; alerta oficial de risco localizado e iminente (ver abaixo).
- **abastecimento_energia**: falta de água para uma cidade ou bairros inteiros, racionamento ou rodízio,
  colapso ou interrupção de captação; contaminação de manancial ou de água distribuída; risco ou ocorrência
  de racionamento de energia, apagão de grande alcance.

## O que NÃO é publicável (descarte)

- Retrospectiva, aniversário, memória ou balanço de evento antigo (Mariana 2015, Brumadinho 2019, RS 2024),
  julgamento, indenização, acordo ou obra de reparação de evento antigo.
- Previsão genérica do tempo, "pode chover", tendência ou estudo, sem fato em curso.
- Aviso meteorológico sem fato ocorrido: aviso amarelo, laranja ou vermelho do Inmet, ou alerta de chuva,
  vento ou granizo da Defesa Civil para um estado, uma região ou uma cidade, quando o texto só diz que pode
  chover. Isso é previsão, não evento: gravidade no máximo 2.
- Simulado, treinamento, exercício, ficção, opinião, coluna, política sem fato novo.
- Evento fora do Brasil.
- Falta de água ou de luz pontual (uma rua, manutenção programada curta).
- Notícia de serviço sem evento (como pedir doações em geral, dicas de prevenção).
- Na dúvida sobre se o fato é real e atual: descarte.

## Gravidade (1 a 5)

- **5 Crítico**: mortes ou desaparecidos; rompimento de barragem; evacuação em massa; estado de calamidade
  pública decretado; colapso do abastecimento de uma cidade média ou grande.
- **4 Alto**: situação de emergência decretada; desabrigados ou desalojados; barragem em nível de emergência ou
  com risco de rompimento declarado; cheia que atinge áreas urbanas; racionamento de água em vigor em cidade.
- **3 Moderado**: fato ocorrido com impacto local (alagamento de bairros, deslizamento sem vítimas); alerta
  oficial de **risco localizado**, isto é, para um rio, uma barragem ou um município nomeado, com risco
  concreto de inundação, deslizamento ou rompimento (por exemplo "alerta severo de inundação no rio X");
  rio acima da cota de alerta; racionamento ou rodízio anunciado; navegação interrompida.
- **2 Baixo**: situação a acompanhar, com fato concreto mas sem impacto relevante ainda.
- **1 Mínimo**: fato menor.

Gravidades 1 e 2 não aparecem na página principal.

## Exemplos

Notícia grave (publicável):
- "Barragem de PCH se rompe e Defesa Civil retira moradores às margens do rio" → gravidade 5, imediata.
- "Prefeitura decreta situação de emergência após rio subir 4 metros e desalojar 300 famílias" → gravidade 4.
- "Captação é interrompida por mancha no rio e cidade fica sem água" → gravidade 4.
- "Rio ultrapassa cota de alerta e Defesa Civil monitora bairros ribeirinhos" → gravidade 3.

Notícia que só parece grave (descarte):
- "Sete anos após o rompimento, atingidos de Brumadinho cobram reparação" → retrospectiva.
- "Defesa Civil faz simulado de evacuação em área de barragem" → simulado.
- "Empresa que drenou a enchente de 2024 vai faturar R$ 250 milhões" → negócio, evento antigo.
- "Prefeitura inicia obra para combater alagamentos" → obra, sem evento em curso.
- "Frente fria pode trazer chuva forte no fim de semana" → previsão genérica.
- "Inmet emite alerta laranja de tempestade para a região" → aviso meteorológico sem fato ocorrido.
- "Defesa Civil alerta para chuvas intensas em todo o estado até domingo" → aviso meteorológico sem fato.
- "Falta de água no bairro X por manutenção programada até as 18h" → pontual.
- "Enchente na Espanha deixa mortos" → fora do Brasil.

## Urgência

- **imediata**: em curso agora ou nas próximas 24 h.
- **dias**: desdobramento esperado nos próximos dias.
- **acompanhamento**: situação lenta (seca, estiagem prolongada).
