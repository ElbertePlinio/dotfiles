---
name: catch-up
description: 'Use para retomar o contexto de uma conversa, tarefa ou PR com /catch-up, $catch-up, “onde paramos?”, “me situa”, “catch up” ou “catch me up”. No T3, execute a verificação final só em entregas autônomas mergeadas ou pedidos explícitos de encerramento.'
license: MIT
metadata:
  origin: "Adapted from https://github.com/t3dotgg/tstack/tree/main/skills/catch-up (Copyright 2026 Theo Browne)."
---

Na verificação automática de uma entrega no T3, use apenas a seção “Verificação final”. Reaproveite as provas atuais e mantenha a resposta normal da tarefa, sem resumo extra.

Para um pedido de resumo, responda no idioma do pedido, em três frases que caibam em 15 segundos. Explique o objetivo e por que importa. Diga onde parou, com um link para a prova atual quando existir. Termine com o que falta e uma ação concreta ou decisão, com sua recomendação primeiro. Se acabou, diga que nada falta. Evite repetir o objetivo ou inventar prazos e motivos.

Use a conversa atual por padrão. Se o usuário indicar outra, leia a conversa indicada. Recupere a intenção mais recente, as correções e a última ação confirmada. Sem código, confira o resultado ou a decisão na fonte disponível. Diga o que não conseguiu verificar.

Com código, confira a base remota atual, o estado do PR e da issue, os testes e a revisão. Verifique se o problema ainda existe e se outra entrega o resolveu ou avançou mais. Separe merge de instalação quando a entrega exigir ambos. Uma mudança de arquitetura pode invalidar a solução mesmo sem conflito de Git.

Recomende encerrar apenas com prova. Em dúvida, mantenha o trabalho aberto e indique a menor verificação decisiva. Se o objetivo vale e a solução envelheceu, sugira a menor adaptação antes de publicar.

O resumo é uma consulta. Não dispare agentes. A única exceção é o settle descrito abaixo. Se o usuário também pediu execução, preserve o escopo e as permissões já concedidas. Conclua a ação autorizada antes de resumir.

Ao atualizar uma branch com autorização, preserve edições locais, compare as séries com `git range-diff` e rode os testes pertinentes. Reescrever histórico exige autorização. Se houver push de rebase autorizado, use a trava `--force-with-lease` com o SHA remoto observado antes da operação.

Com autorização para encerrar, feche somente PRs e issues próprios desta tarefa que ficaram obsoletos. Preserve a issue compartilhada se o substituto ainda estiver aberto. Deixe o motivo e a mensagem de transição com links em rascunho. Não publique comentários pelo usuário.

Na limpeza autorizada, libere apenas recursos exclusivos da tarefa pelo identificador registrado e confirme o dono. Preserve dados compartilhados. Remova o acompanhamento do PR encerrado.

No T3, um pedido explícito de catch-up da conversa atual, por comando ou por extenso, inclui settle automático se a entrega estiver comprovada. Perguntas comuns de status, menções, consultas sobre outra conversa e pedidos para só resumir ficam em modo de leitura.

## Verificação final

Peça settle automático em dois casos: pedido explícito do usuário, como `/catch-up` ou ordem para encerrar, ou entrega autorizada até o merge, com o PR já mergeado e verificado e nada pendente. Nos demais, não encerre. Também não deixe trabalho pendente em Done: siga os estados de espera de [delivery.md](../kickoff/references/delivery.md).

Nunca peça settle automático quando o usuário ainda precisa ler, assistir, testar ou opinar sobre a resposta. Isso bloqueia settle em pesquisas, benchmarks, comparações, análises, rascunhos, respostas com gráficos, vídeos ou prévias e edições locais sem PR mergeado.

Antes de encerrar um caso permitido, confira cada resultado pedido, inclusive testes, merge, issue e instalação quando exigidos. Verifique o estado atual no T3, mesmo após um pedido anterior de settle. Só prossiga na conversa principal do perfil padrão, aberta, sem fixação, adiamento ou coordenação. Exclua filhos e automações. Confira fila, agentes ativos, tarefas em segundo plano, perguntas, aprovações, PRs abertos da tarefa, acompanhamentos e reservas de merge. Confira com `brontes-lab session status <id>` cada sessão que esta conversa ou seus agentes criaram e encerre as que sobraram, salvo pedido para manter. Use só os IDs registrados. A lista geral não informa o dono. Se faltar prova ou houver pendência, mantenha a conversa aberta.

Se elegível, chame `t3_thread_organize(action="settle")` uma vez, sem indicar outra conversa, como última chamada antes de responder. O pedido só vale ao fim do turno. Uma nova mensagem pode impedir o settle. Não anuncie sucesso antecipado. Se falhar, informe o impedimento na resposta.
