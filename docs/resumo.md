# Resumo

Este repositório é um laboratório pequeno de RAG (geração com busca: o programa primeiro acha os trechos que respondem a uma pergunta e depois responde a partir deles, citando a página), que eu conduzi da primeira pergunta ao último teste. É um laboratório de hobby, não um produto, e foi escrito para mostrar como o trabalho foi planejado, construído, medido e conferido.

## O que ele faz

O laboratório lê algumas centenas de páginas de regras com licença Creative Commons, corta o texto em trechos e compara várias formas de achar a página certa para uma pergunta em inglês ou em português. Todas as formas de busca são pontuadas nas mesmas perguntas fixas, e as perguntas finais são pontuadas uma vez só, para que o resultado não seja ajustado a elas.

## O que saiu

- A primeira rodada, só com modelos locais, achou a página certa em 67/100 perguntas finais.
- A segunda rodada trouxe um modelo de busca e um reranqueador por API e chegou a 95/100, um ganho pareado de +28,0 pontos sobre a base.
- O melhor braço paga com tempo: 7,0847 s de latência de cauda (o tempo em que chegam dezenove de cada vinte respostas).
- Nas perguntas de desenvolvimento o braço escolhido faz 83/83, então esse conjunto só consegue mostrar que nada piorou.

Cada número tem contagem, conjunto e data em [numbers.md](../numbers.md).

## Como ele ficou honesto

- Metas e limites de gasto foram escritos antes de medir.
- Cada chamada paga é estimada, conferida contra três limites de gasto e anotada num livro que só cresce. Isso é FinOps (manter visível o custo de um sistema, dentro de um limite decidido antes).
- Um registro de rodadas liga cada linha à anterior, e um portão compara uma rodada nova com a última aceita.
- Um modelo de ameaças lista contra o que o laboratório não protege, a começar pela falta de sandbox no lab de busca (uma barreira que impede um programa de alcançar o resto da máquina).

## Para continuar

- [Como foi construído](how-it-was-built.md) (em inglês): sete partes do trabalho, cada uma com o arquivo que a mostra e o que a confere.
- [Arquitetura](architecture.md) (em inglês): o caminho do documento até o portão e cada módulo com o seu teste.
- [Decisões](decisions/) (em inglês): por que cada escolha principal foi feita, com as datas.
- [Overview in English](overview.md).
