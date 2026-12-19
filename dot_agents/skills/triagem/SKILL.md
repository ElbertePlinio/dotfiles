---
name: triagem
description: Use antes de propor ou abrir uma issue ou PR extra durante desenvolvimento, revisão ou QA. Use também para avaliar se um follow-up é necessário, falso positivo ou excesso de engenharia. Não se aplica à abertura da tarefa original.
---

O que acontece se deixarmos como está? Parta do pedido e dos critérios de aceite. Agrupe relatos da mesma causa. Examine só os achados em questão. Reaproveite as provas disponíveis e faça a menor verificação que possa mudar a decisão.

Confira quem é afetado, em que situação e qual resultado difere do esperado. Valem uma reprodução, um teste, uma medição ou um caminho demonstrável no código atual. A gravidade atribuída pelo revisor não basta.

Se o código impede o cenário, é falso positivo. Se a solução só atende a uma necessidade hipotética, é excesso de engenharia. Descarte ambos. Se o problema existe, avalie a solução mais simples, mesmo que a proposta seja excessiva.

Sem prova suficiente, marque como inconclusivo e não abra uma issue. Investigue suspeitas graves antes de encerrar. Se faltar acesso ou evidência, informe o risco e a verificação pendente. Preserve os bloqueios de merge.

Para cada causa confirmada, escolha o menor passo que resolva o problema.

1. Corrija no PR atual o que ele quebrou ou o que falta para cumprir o pedido. Prefira a menor correção segura e verifique o cenário. Se não couber com segurança, sinalize o bloqueio. Uma issue futura não cumpre o aceite.
2. Se bastar esclarecer uma decisão ou um limite que afeta a validação, prepare uma nota para a issue original. Inclua só informação nova.
3. Só separe trabalho comprovado que exija uma entrega grande e independente ou tenha impacto crítico, como perda de dados ou indisponibilidade. Mostre a prova, o custo de adiar, por que não cabe aqui e como verificar a correção. Estar fora do escopo não basta.
4. Nos demais casos, não faça nada.

Antes de propor uma nova issue, procure a mesma causa em issues e PRs abertos ou encerrados recentemente. Reaproveite o que já existe. Se não puder verificar, explicite a dúvida e evite duplicar. Só o trabalho separado no passo 3 conta como follow-up nas regras do projeto. Não desdobre a triagem em subtarefas ou outros PRs.

Se a causa confirmada for uma falha crítica do Brontes que bloqueia uma entrega autorizada, siga o [piloto do kickoff](../kickoff/references/brontes.md) depois da triagem. Só o responsável pela entrega pode acionar o reparo. Preserve a prova pendente da tarefa original.

Se pediram uma avaliação, responda em uma linha por causa com veredito, evidência e destino. Nos fluxos automáticos, use a resposta ou o relatório já previsto. Não transforme descartes em pendências. A triagem não autoriza editar, publicar, abrir ou fechar nada por conta própria.
