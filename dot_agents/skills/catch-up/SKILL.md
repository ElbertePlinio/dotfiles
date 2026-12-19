---
name: catch-up
description: 'Use para retomar o contexto de uma conversa, tarefa ou PR com /catch-up, $catch-up, “onde paramos?”, “me situa”, “catch up” ou “catch me up”.'
license: MIT
metadata:
  origin: "Adapted from https://github.com/t3dotgg/tstack/tree/main/skills/catch-up (Copyright 2026 Theo Browne)."
---

Responda no idioma do pedido, em três frases que caibam em 15 segundos. Explique o objetivo e por que importa. Diga onde parou, com um link para a prova atual quando existir. Termine com o que falta e uma ação concreta ou decisão, com sua recomendação primeiro. Se acabou, diga que nada falta. Evite repetir o objetivo ou inventar prazos e motivos.

Use a conversa atual por padrão. Se o usuário indicar outra, leia a conversa indicada. Recupere a intenção mais recente, as correções e a última ação confirmada. Sem código, confira o resultado ou a decisão na fonte disponível. Diga o que não conseguiu verificar.

Com código, confira a base remota atual, o estado do PR e da issue, os testes e a revisão. Verifique se o problema ainda existe e se outra entrega o resolveu ou avançou mais. Separe merge de instalação quando a entrega exigir ambos. Uma mudança de arquitetura pode invalidar a solução mesmo sem conflito de Git.

Recomende encerrar apenas com prova. Em dúvida, mantenha o trabalho aberto e indique a menor verificação decisiva. Se o objetivo vale e a solução envelheceu, sugira a menor adaptação antes de publicar.

Pedir contexto só autoriza consulta. Não dispare agentes nem altere estado por causa do resumo. Se o usuário também pediu execução, preserve o escopo e as permissões já concedidas. Conclua a ação autorizada antes de resumir.

Ao atualizar uma branch com autorização, preserve edições locais, compare as séries com `git range-diff` e rode os testes pertinentes. Reescrever histórico exige autorização. Se houver push de rebase autorizado, use a trava `--force-with-lease` com o SHA remoto observado antes da operação.

Com autorização para encerrar, feche somente PRs e issues próprios desta tarefa que ficaram obsoletos. Preserve a issue compartilhada se o substituto ainda estiver aberto. Deixe o motivo e a mensagem de transição com links em rascunho. Não publique comentários pelo usuário.

Libere apenas recursos exclusivos da tarefa pelo identificador registrado e confirme o dono. Preserve dados compartilhados. Remova o acompanhamento do PR encerrado. No T3, só peça settle da conversa atual se for elegível, como última chamada. Uma falha ou pendência mantém a conversa aberta.
