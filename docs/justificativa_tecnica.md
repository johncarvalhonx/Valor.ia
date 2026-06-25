# Justificativa técnica e comparativos

Este projeto foi reconstruído como **Valor.ia** para atuar como educador financeiro em português, priorizando explicabilidade e execução local (sem depender de APIs fechadas).

## Arquitetura explicada
- **STT (voz para texto)**: Vosk offline (reconhecimento Kaldi) em PT-BR, executando localmente. Aceita modelos pt-br (`VOSK_MODEL_DIR`) e não envia áudio para a nuvem.
- **NLU (intenção)**: Naive Bayes com n-grams (modelo interno) + similaridade TF-IDF para sugestões; fallback de regras em português. Permite re-treino incremental via `/api/nlu/retrain` e dataset local.
- **TTS (texto para fala)**: pyttsx3 offline gera WAV, sem APIs externas.
- **Dados**: SQLite local com transações, orçamentos, planos recorrentes, metas e logs de NLU/STT para auditoria.
- **Planejamento**: motor interno simula planos de receitas/despesas, metas e projeções mensais, entregando insights e score de saúde financeira.
- **IA financeira**: previsão por ensemble (média, suavização, tendência), alertas de risco e perfil comportamental.

## Comparativo resumido
- **Guiabolso/Olivia/Mint (SaaS)**: dependem de APIs bancárias e modelos proprietários; explicabilidade limitada; requerem internet e consentimento bancário.  
- **LLM genéricos (API)**: alta qualidade de linguagem, mas custo, latência e privacidade de dados sensíveis são críticos; pouca previsibilidade.  
- **Valor.ia (local)**: roda em rede interna/offline, algoritmos abertos e documentados, respostas nativas em PT-BR, com logs e métricas auditáveis.

## Por que as escolhas
- **Portugues nativo**: intents, respostas e UI em PT-BR; Vosk aceita modelo pt-br; dataset NLU com foco em PT-BR.  
- **Explicabilidade**: regras + Naive Bayes/TF-IDF permitem detalhar sinais e pesos; logs armazenam slots, intenção, latência e sucesso.  
- **Autonomia**: STT/TTS/NLU locais evitam dependência de terceiros e facilitam demonstração acadêmica de cada algoritmo.

## Como demonstrar à banca
1) Rodar o backend local e provar que STT/NLU/TTS funcionam offline (definir `USE_VOSK=1` e apontar modelo pt-br).  
2) Mostrar `/api/planner` e `/api/tips` evidenciando planejamento, metas, alertas e perfil comportamental em PT.  
3) Exibir logs em `finance.db` para auditar decisões (slots, confiança, latência) e o re-treino via `/api/nlu/retrain`.  
4) Comparar com soluções SaaS: privacidade, custo e explicabilidade como diferenciais do projeto.

