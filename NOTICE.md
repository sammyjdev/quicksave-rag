# Notice

Models of the search lab named in this package, with the license on the model card, read on 2026-12-25; the 5 models of the data agent are named only by their API id or by the short name the code gives them, with no weights and no reading of their license. This is a record of what the card says, not legal advice. No model weights are included.

| model | license | card | read on |
|---|---|---|---|
| BAAI/bge-m3 | MIT | https://huggingface.co/BAAI/bge-m3 | 2026-12-25 |
| BAAI/bge-reranker-base | MIT | https://huggingface.co/BAAI/bge-reranker-base | 2026-12-25 |
| intfloat/multilingual-e5-small | MIT | https://huggingface.co/intfloat/multilingual-e5-small | 2026-12-25 |
| Qwen/Qwen2.5-0.5B-Instruct | Apache-2.0 | https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct | 2026-12-25 |
| Qwen/Qwen3-0.6B | Apache-2.0 | https://huggingface.co/Qwen/Qwen3-0.6B | 2026-12-25 |
| Qwen/Qwen3-Embedding-0.6B | Apache-2.0 | https://huggingface.co/Qwen/Qwen3-Embedding-0.6B | 2026-12-25 |
| Qwen/Qwen3-Embedding-4B | Apache-2.0 | https://huggingface.co/Qwen/Qwen3-Embedding-4B | 2026-12-25 |
| Qwen/Qwen3-Embedding-8B | Apache-2.0 | https://huggingface.co/Qwen/Qwen3-Embedding-8B | 2026-12-25 |
| Qwen/Qwen3-Reranker-0.6B | Apache-2.0 | https://huggingface.co/Qwen/Qwen3-Reranker-0.6B | 2026-12-25 |
| Qwen/Qwen3-Reranker-4B | Apache-2.0 | https://huggingface.co/Qwen/Qwen3-Reranker-4B | 2026-12-25 |
| Qwen/Qwen3-Reranker-8B | Apache-2.0 | https://huggingface.co/Qwen/Qwen3-Reranker-8B | 2026-12-25 |

In the search lab, the API provider is described only by role. An "API reranker" in the text may be served as a variant of the base model above, so the result is tied to the base model only as far as the card says.

## Dependencies

The Python dependencies in `requirements.txt` and `requirements-test.txt` come from PyPI and are installed by whoever runs the code; none of them is redistributed in this repository. Of the 41 pinned versions in `requirements.txt`, `tqdm` is the only one with an MPL-2.0 part (its license is MPL-2.0 AND MIT).

Resumo em português: no lab de busca, onze modelos nomeados, todos MIT ou Apache-2.0, com a licença lida do cartão no dia 2026-12-25; nenhum peso vem junto. Os 5 modelos do agente de dados aparecem só pelo id da API ou pelo apelido do código, sem peso e sem leitura de licença. As dependências vêm do PyPI e não são redistribuídas; só o `tqdm` tem parte MPL-2.0.
