"""
Aplica correções factuais ao Capitulo_4_ValorIA.docx.
Execute após criar Capitulo_4_ValorIA.backup.docx manualmente ou via script.
"""
from __future__ import annotations

import sys
from pathlib import Path

from docx import Document
from docx.text.paragraph import Paragraph


def _replace_in_paragraph(paragraph: Paragraph, old: str, new: str) -> bool:
    if old not in paragraph.text:
        return False
    new_text = paragraph.text.replace(old, new)
    runs = paragraph.runs
    if runs:
        runs[0].text = new_text
        for r in runs[1:]:
            r.text = ""
    else:
        paragraph.add_run(new_text)
    return True


def _iter_paragraphs(doc: Document):
    for p in doc.paragraphs:
        yield p
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                for p in cell.paragraphs:
                    yield p
    for section in doc.sections:
        for part in (section.header, section.footer):
            for p in part.paragraphs:
                yield p
            for table in part.tables:
                for row in table.rows:
                    for cell in row.cells:
                        for p in cell.paragraphs:
                            yield p


def apply_replacements(doc: Document, pairs: list[tuple[str, str]]) -> int:
    hits = 0
    for paragraph in _iter_paragraphs(doc):
        for old, new in pairs:
            if _replace_in_paragraph(paragraph, old, new):
                hits += 1
    return hits


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    doc_path = root / "Capitulo_4_ValorIA.docx"
    if not doc_path.is_file():
        print(f"Arquivo nao encontrado: {doc_path}", file=sys.stderr)
        return 1

    doc = Document(str(doc_path))

    replacements: list[tuple[str, str]] = [
        (
            "A aplicação serve index.html na rota / como painel principal de desktop e mobile.html em /mobile como interface otimizada para tela pequena.",
            "A aplicação serve o mesmo index.html na rota / (experiência principal) e novamente em /mobile, reutilizando o template e aplicando layout responsivo via app/static/styles.css.",
        ),
        (
            "Para suportar esse comportamento, o projeto implementa um módulo próprio de NLU em app/nlu.py. O classificador foi construído sem depender de serviços externos ou de modelos generativos remotos, apoiando-se em técnicas clássicas de representação e classificação textual, como bag-of-ngrams, Naive Bayes, ponderação TF-IDF e similaridade de cosseno. A lógica subjacente a essa escolha é compatível com a literatura consolidada de classificação textual supervisionada, na qual frases são convertidas em vetores numéricos por contagem de termos e ponderação de frequência, permitindo posterior comparação e inferência de classe (SCIKIT-LEARN DEVELOPERS, 2026a; SCIKIT-LEARN DEVELOPERS, 2026b; SCIKIT-LEARN DEVELOPERS, 2026c; SCIKIT-LEARN DEVELOPERS, 2026d). No Valor.ia, essas técnicas aparecem não como um stack genérico de aprendizado de máquina, mas como mecanismos controláveis e suficientes para um domínio delimitado, em que as intenções possíveis são conhecidas, os exemplos de treinamento estão em português do Brasil e a explicabilidade do resultado é mais importante que a abertura irrestrita do espaço semântico.",
            "Para suportar esse comportamento, o projeto implementa um módulo próprio de NLU em app/nlu.py. O classificador foi construído sem depender de serviços externos ou de modelos generativos remotos, apoiando-se em representação esparsa local: contagem de n-gramas (bag-of-ngrams), vetorização TF-IDF e decisão por similaridade de cosseno entre o texto de entrada e os exemplos de treino, implementadas em Python puro no módulo app/ai/text.py — sem scikit-learn e sem Naive Bayes. A lógica subjacente é compatível com a ideia de classificação por similaridade em espaço TF-IDF. No Valor.ia, essas técnicas aparecem não como um stack genérico de aprendizado de máquina pesado, mas como mecanismos controláveis e suficientes para um domínio delimitado, em que as intenções possíveis são conhecidas, os exemplos de treinamento estão em português do Brasil e a explicabilidade do resultado é mais importante que a abertura irrestrita do espaço semântico.",
        ),
        (
            "O uso de bag-of-ngrams, Naive Bayes, TF-IDF e similaridade de cosseno fornece uma base suficientemente robusta para o domínio delimitado do projeto, enquanto o dataset incremental e as regras de fallback ampliam sua adaptabilidade sem romper o controle semântico da aplicação.",
            "O uso de bag-of-ngrams, TF-IDF e similaridade de cosseno fornece uma base suficientemente robusta para o domínio delimitado do projeto, enquanto o dataset incremental e as regras de fallback ampliam sua adaptabilidade sem romper o controle semântico da aplicação.",
        ),
        (
            "Essa interface está distribuída entre app/templates/index.html, app/static/style.css, app/static/ui.css e app/static/app.js, sem utilização de frameworks como React, Vue ou Angular, sem Tailwind, sem Vite e sem etapa intermediária de build.",
            "Essa interface está distribuída entre app/templates/index.html, app/static/styles.css e app/static/app.js, sem utilização de frameworks como React, Vue ou Angular, sem Tailwind, sem Vite e sem etapa intermediária de build.",
        ),
        (
            "essa interface é disponibilizada em GET /mobile, a partir do template app/templates/mobile.html, e consome os mesmos recursos de API expostos pelo servidor. O comportamento dinâmico também não foi reescrito em uma base separada para dispositivos móveis. A versão mobile reutiliza o mesmo app.js empregado na interface desktop, combinando essa lógica compartilhada com uma folha principal de estilos distinta, baseada em styles.css e ui.css.",
            "essa interface é disponibilizada em GET /mobile reutilizando o mesmo template app/templates/index.html já servido na rota raiz (/), e consome os mesmos recursos de API expostos pelo servidor. O comportamento dinâmico também não foi reescrito em uma base separada para dispositivos móveis. A versão mobile reutiliza o mesmo app.js empregado na interface desktop, combinando essa lógica compartilhada com a mesma folha app/static/styles.css (responsividade por media queries), sem arquivo dedicado mobile.html nem folhas separadas ui.css ou style.css.",
        ),
        (
            "Entretanto, a análise do código atual também mostra uma diferença clara entre o que já está integrado de forma operacional e o que ainda permanece apenas como estrutura visual no HTML. O template mobile.html inclui elementos como connectivity-pill, queue-pill, cache-pill, toggle-contrast, profile-card, toggle-budgets e clear-chat, mas esses componentes não são ligados pelo app.js atual. Em consequência, apesar de aparecerem na marcação da página, eles não possuem comportamento implementado correspondente no cliente. Isso significa que determinados controles ou indicadores presentes na interface devem ser tratados, no estado atual do repositório, como placeholders de interface, e não como funcionalidades completas já concluídas.",
            "Assim, a experiência em /mobile não é um segundo aplicativo com markup próprio: a rota reutiliza o mesmo index.html da raiz (/), e a adaptação a telas pequenas é feita por CSS responsivo em app/static/styles.css. Descrições de componentes listados apenas em documentação auxiliar, mas ausentes do index.html versionado, devem ser tratadas como material legado e não como funcionalidade entregue no repositório.",
        ),
        (
            "Essa distinção é importante para descrever tecnicamente a maturidade real da versão mobile. Em uma observação superficial, a presença desses elementos poderia sugerir que a interface já oferece recursos adicionais de contraste, conectividade, gerenciamento de fila, cache, alternância de orçamentos ou limpeza explícita do chat. Contudo, a ausência de acoplamento entre esses identificadores e a lógica do app.js indica que tais recursos não estão efetivamente operacionalizados. Em termos de engenharia de interface, isso revela que o template mobile foi preparado com alguns pontos de expansão visual, mas que o comportamento correspondente ainda não foi finalizado. Em um TCC técnico, esse tipo de delimitação é essencial para que a descrição do sistema permaneça fiel ao estado do código e não converta intenção de design em funcionalidade entregue.",
            "",
        ),
        (
            "Em síntese, a interface web mobile do Valor.ia é uma superfície responsiva servida em GET /mobile, apoiada em mobile.html, styles.css, ui.css e no reaproveitamento do mesmo app.js utilizado no desktop. A parte efetivamente implementada cobre KPIs, planejamento, metas, comandos por texto, voz, TTS e histórico de sessão, oferecendo uma experiência funcional de uso em navegador móvel. Contudo, a presença de elementos visuais ainda não conectados ao JavaScript mostra que parte da interface permanece em estado de placeholder. Somada à ausência de aplicativo nativo e de PWA completo, essa característica define com precisão a natureza da solução: uma interface web móvel coerente com a arquitetura do projeto, funcional para operação básica e multimodal, mas ainda limitada ao que foi efetivamente conectado entre template, cliente JavaScript e backend.",
            "Em síntese, a interface web mobile do Valor.ia é uma superfície responsiva servida em GET /mobile com o mesmo index.html e o mesmo app.js do desktop, estilizada por app/static/styles.css. A parte efetivamente implementada cobre KPIs, planejamento, metas, comandos por texto, voz, TTS e histórico de sessão em navegador móvel. Somada à ausência de aplicativo nativo e de PWA completo, essa característica define a natureza da solução: interface web responsiva coerente com a arquitetura do projeto, sem template mobile dedicado nem folhas CSS extras além de styles.css.",
        ),
        (
            "Apesar de a integração ser tecnicamente coerente, o estado atual do projeto expõe incompatibilidades reais que precisam ser registradas com precisão. A primeira delas está relacionada à autenticação. O firmware, no estado atual do .ino, não envia cabeçalho Authorization nas requisições HTTP. Esse comportamento entra em conflito direto com o backend do Valor.ia, que exige bearer token por padrão quando API_AUTH_REQUIRED=1. Em consequência, a integração não funciona ponta a ponta sob a configuração de segurança padrão da aplicação sem ajuste externo de ambiente ou modificação do próprio firmware. Essa limitação não é hipotética, mas estrutural ao estado atual do código.",
            "Apesar de a integração ser tecnicamente coerente, o estado atual do projeto expõe pontos de atenção reais. Em relação à autenticação, o firmware esp32_voice_client.ino envia o cabeçalho Authorization com esquema Bearer em GET /api/summary, em POST /api/audio e no download do TTS, usando API_TOKEN alinhado ao API_AUTH_TOKEN do backend (incluindo o valor padrão distribuído em run.bat). Falhas nessa etapa costumam decorrer de token divergente entre sketch e servidor ou de alterações locais no firmware, não da ausência do header no arquivo de referência versionado.",
        ),
        (
            "A segunda limitação diz respeito à exposição do backend na rede local. O run.bat utilizado pelo projeto sobe o Flask em 127.0.0.1, configuração adequada para acesso local via navegador na própria máquina, mas inadequada para um cliente de rede como o ESP32. Para que o microcontrolador consiga alcançar o servidor pelo IP do computador hospedeiro, o backend precisa estar vinculado a 0.0.0.0 ou a uma configuração equivalente de escuta em interface de rede. Assim, o dispositivo embarcado não depende apenas de estar corretamente programado e conectado ao Wi-Fi; ele também depende de um modo de execução do backend diferente daquele adotado pelo atalho padrão do desktop.",
            "Quanto à exposição na rede local, o run.bat do repositório inicia explicitamente python -m app.main --host 0.0.0.0 --port 5005, fazendo o Flask escutar em todas as interfaces IPv4 da máquina. O ESP32 acessa o PC pelo endereço configurado em SERVER_HOST; bloqueios típicos vêm de firewall do sistema operacional ou de IP incorreto, e não de um bind forçado a 127.0.0.1 pelo script padrão.",
        ),
        (
            "Portanto, a integração embarcada com ESP32 deve ser entendida como uma prova de conceito tecnicamente consistente e funcional em sua arquitetura, mas ainda dependente de condições específicas para operar sem fricção. O sketch demonstra de forma concreta que o Valor.ia pode ser estendido para uma interface física de voz com captura I2S, envio HTTP e reprodução local. Ao mesmo tempo, o estado real do código mostra que a integração ainda requer alinhamento entre autenticação, publicação do backend na LAN e formato do TTS. A descrição correta dessa seção, portanto, não é a de uma integração plenamente transparente em qualquer ambiente, mas a de uma extensão embarcada viável e bem estruturada, cuja operação ponta a ponta ainda depende de ajustes explícitos de execução compatíveis com o desenho atual do sistema.",
            "Portanto, a integração embarcada com ESP32 deve ser entendida como uma prova de conceito tecnicamente consistente, cuja operação fluida depende sobretudo de alinhar token, IP do servidor, Wi-Fi e formato de áudio do TTS. O sketch demonstra captura I2S, envio HTTP e reprodução local. A principal incompatibilidade recorrente permanece o uso de TTS em modo automático com edge-tts (tipicamente MP3) frente ao pipeline do firmware, que espera WAV PCM; para uso estável com o cliente atual recomenda-se TTS_ENGINE=local ou evolução do firmware para decodificar MP3.",
        ),
        (
            "A integração com ESP32, por sua vez, ainda depende de ajustes de host, autenticação e formato de TTS para funcionar ponta a ponta.",
            "A integração com ESP32 depende de alinhar IP/host, token e formato de TTS; o firmware de referência já envia Authorization compatível com o backend quando o token está correto.",
        ),
        (
            "SCIKIT-LEARN DEVELOPERS. 6.2. Feature extraction. Scikit-learn 1.5.2 documentation. 2026a. Disponível em: <https://scikit-learn.org/1.5/modules/feature_extraction.html>. Acesso em: 23 mar. 2026.",
            "",
        ),
        (
            "SCIKIT-LEARN DEVELOPERS. TfidfTransformer. Scikit-learn 1.8.0 documentation. 2026b. Disponível em: <https://scikit-learn.org/stable/modules/generated/sklearn.feature_extraction.text.TfidfTransformer.html>. Acesso em: 23 mar. 2026.",
            "",
        ),
        (
            "SCIKIT-LEARN DEVELOPERS. sklearn.naive_bayes. Scikit-learn 1.5.2 documentation. 2026c. Disponível em: <https://scikit-learn.org/1.5/api/sklearn.naive_bayes.html>. Acesso em: 23 mar. 2026.",
            "",
        ),
        (
            "SCIKIT-LEARN DEVELOPERS. cosine_similarity. Scikit-learn 1.8.0 documentation. 2026d. Disponível em: <https://scikit-learn.org/stable/modules/generated/sklearn.metrics.pairwise.cosine_similarity.html>. Acesso em: 23 mar. 2026.",
            "",
        ),
    ]

    n = apply_replacements(doc, replacements)
    doc.save(str(doc_path))
    print(f"Salvo: {doc_path} ({n} substituicoes de texto em paragrafos/celulas)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
