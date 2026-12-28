# Modelos locais (CPU; pesos fora do git)

Baixados uma vez do Hugging Face na revisão fixada. O código só carrega o que está nesta tabela, com o sha256 dos pesos conferido.

| nome | revisão | licença | parâmetros | uso | sha256 dos pesos (model.safetensors) |
|---|---|---|---|---|---|
| multilingual-e5-small | 614241f622f5 | MIT | 118 M | vetor e híbrido (S4) | 1a55775f53449dac10a2bcbc312469fac40b96d53198c407081a831f81c98477 |
| bge-reranker-base | 2cfc18c9415c | MIT | 278 M | reranker cross-encoder (S5) | ced967c45fd1902eb92716c9ceeca7c95a936770ea9db611f5a841b926e33fbd |
| Qwen2.5-0.5B-Instruct | 7ae557604adf | Apache-2.0 | 494 M | gerador local (S5) | fdf756fa7fcbe7404d5c60e26bff1a0c8b8aa1f72ced49e7dd0210fe288fb7fe |

Pastas: `modelos/<nome>@<revisão>/`. Revisões completas: e5 614241f622f53c4eeff9890bdc4f31cfecc418b3, reranker 2cfc18c9415c912f9d8155881c133215df768a70, Qwen 7ae557604adf67be50417f59c2c2f167def9a775.
