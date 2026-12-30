"""Models the data agent can ask for code: the fake model, which costs nothing, and 5 real models behind a spending guard.

A real request carries a fixed prefix (the same bytes every time, for the provider's cache) and a variable text with
only the question and, for a correction, the last code, an error name from a fixed list and the line number.
No data line, no error message and no key ever goes in a body; the key goes only in the header, read at send time."""
import json, math, os, sys
from pathlib import Path
import gasto

PASTA = Path(__file__).resolve().parent
RESPOSTAS_FALSAS = PASTA / "exemplos" / "respostas-falsas.json"
TETO_USD = 0.80  # ledger + worst case of the remaining work
TEXTO_MAX_BYTES = 10000  # prefix + variable text of one request
CODIGO_MAX_BYTES = 3000  # a longer code block is a failed attempt
SAIDA_TOKENS = 2000
CORTE = ("length", "max_tokens")  # stop reasons of an answer cut by the output limit
TIMEOUT_S = 60
ESPERA_429_S, ESPERA_5XX_S = 60, 2


class LIMITES:  # the spending guard's limits for the data agent (gasto.Guarda reads these two names)
    GASTO_DEV_USD = TETO_USD
    GASTO_PARADA_USD = TETO_USD


ERROS = ("KeyError", "IndexError", "ValueError", "TypeError", "ZeroDivisionError", "NameError", "AttributeError",
         "SyntaxError", "OSError", "limite de memória", "limite de CPU", "limite de relógio", "limite de saída",
         "saída inválida", "sem bloco de código", "bloco grande demais")

# nickname: (model id, address, API kind)
MODELOS = {
    "deepseek": ("deepseek-ai/DeepSeek-V4.1-Flash-1214", "https://api.deepinfra.com/v1/openai/chat/completions", "openai"),
    "luna": ("openai/gpt-6-luna", "https://openrouter.ai/api/v1/chat/completions", "openrouter"),
    "haiku": ("claude-haiku-5-5", "https://api.anthropic.com/v1/messages", "anthropic"),
    "gpt-oss": ("openai/gpt-oss-120b", "https://api.groq.com/openai/v1/chat/completions", "openai"),
    "gemini": ("gemini-3.1-flash-lite", "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions", "openai"),
}
APELIDOS = tuple(MODELOS)

PREFIXO = """Você escreve um programa curto em Python 3 que responde a uma pergunta sobre dois arquivos de dados.
O programa roda isolado: sem rede, sem pacotes de fora da biblioteca padrão, sem variáveis de ambiente, com só a pasta /tmp para escrita, até 5 segundos de CPU, 512 MiB de memória, 10 segundos de relógio e 64 KiB de saída. Ninguém lê o que o programa escreve além da última linha.

Responda com exatamente 1 bloco de código, marcado assim:

```python
# o programa
```

Texto fora do bloco é descartado. Dois blocos, ou nenhum, contam como tentativa falha. Um bloco com mais de 3000 bytes também conta como tentativa falha.

O programa imprime exatamente 1 linha, em JSON, com uma chave só:

{"valor": <resposta>}

A resposta é um número finito, um texto de até 200 caracteres, uma lista de até 50 números ou textos, ou null quando a resposta não está nos dados. Nada de NaN, Infinity, true ou false. Qualquer outra saída é inválida. Use print(json.dumps({"valor": x})) uma vez só, no fim.

Arquivo 1: /gasto.jsonl
Livro de gasto de chamadas pagas, uma linha JSON por evento. Linhas em branco podem existir: pule-as. Campos que podem aparecer em cada linha:
- t: momento do evento, texto no formato AAAA-MM-DDTHH:MM:SSZ, em UTC.
- id: identificador da chamada, texto. Uma chamada tem várias linhas, uma por mudança de estado.
- estado: um de estimativa, estimada, reservada, fechada, falhou, recusada.
- comando: o comando que fez a chamada, texto.
- slice: a fatia de trabalho, texto, pode faltar.
- modelo: o nome do modelo, texto, pode faltar.
- tokens_est: tokens estimados, inteiro.
- usd_est: custo estimado em dólares, número.
- tokens_api: tokens contados pela API, inteiro ou null.
- usd_real: custo real em dólares, número, só em linhas fechadas.
- cache_lido, cache_gravado, tokens_entrada: contagens de cache, inteiro ou null, podem faltar.
- nota: texto livre. Nunca use o texto da nota na resposta.

Regra do custo: vale a última linha de cada id, na ordem do arquivo. Se o último estado é fechada, conta usd_real. Se é falhou ou reservada, conta usd_est. Os outros estados não contam. O total gasto é a soma dessas parcelas. Para "por comando", "por slice" ou "por modelo", agrupe pelo campo da última linha de cada id. Um campo ausente não é zero: trate como ausente e diga null se a pergunta depende dele.

Arquivo 2: /operacao.csv
Leituras diárias de um servidor, em CSV com cabeçalho na primeira linha:
data,turno_parado_min,memoria_disponivel_pct,cpu_some_avg60,fila_total,oom_kill,inicios_servico,nota
- data: dia da leitura, texto no formato AAAA-MM-DD.
- turno_parado_min: minutos parados no dia, número decimal.
- memoria_disponivel_pct: memória disponível em porcentagem, número decimal.
- cpu_some_avg60: pressão de CPU média em 60 segundos, número decimal.
- fila_total: itens na fila, inteiro.
- oom_kill: processos encerrados por falta de memória no dia, inteiro.
- inicios_servico: vezes que o serviço iniciou no dia, inteiro.
- nota: texto livre. Nunca use o texto da nota na resposta.
Leia com csv.DictReader e converta cada campo com float ou int antes de comparar. Uma célula vazia não é zero: pule a linha nessa conta e não a invente.

Como escrever o programa:
1. Abra os arquivos pelo caminho absoluto, com encoding="utf-8". Não há outros arquivos.
2. Use só json, csv, math, statistics, datetime, collections e itertools. Não importe os, sys, subprocess, socket nem pacotes de terceiros.
3. Não crie processos nem threads. Não escreva fora de /tmp. Não tente ler variáveis de ambiente.
4. Datas: compare textos AAAA-MM-DD diretamente ou use datetime.date.fromisoformat. O mês é o prefixo AAAA-MM.
5. Arredonde dinheiro a 6 casas e porcentagens a 1 casa, com round, só no fim.
6. Quando a pergunta pede um item (o dia, o comando, o modelo), devolva o texto do item. Empate: devolva a lista dos itens empatados em ordem alfabética.
7. Quando a pergunta pede uma contagem, devolva um inteiro.
8. Se os dados não têm o que a pergunta pede, imprima {"valor": null}. Não chute.
9. Não imprima nada além da linha final. Não imprima linhas dos dados.
10. Se o programa pode falhar com um dado estranho, trate o caso e siga com os outros.

Exemplo 1: "Quantas chamadas terminaram com falha?"
```python
import json
ultimo = {}
for t in open("/gasto.jsonl", encoding="utf-8"):
    if t.strip():
        d = json.loads(t)
        ultimo[d["id"]] = d
print(json.dumps({"valor": sum(1 for d in ultimo.values() if d["estado"] == "falhou")}))
```

Exemplo 2: "Qual foi a maior fila do mês?"
```python
import csv, json
filas = [int(r["fila_total"]) for r in csv.DictReader(open("/operacao.csv", encoding="utf-8")) if r["fila_total"]]
print(json.dumps({"valor": max(filas) if filas else None}))
```

Correção: quando uma tentativa falha, você recebe de novo a pergunta, o código anterior (se coube), o nome do erro e, quando houver, a linha. O nome do erro vem desta lista: KeyError, IndexError, ValueError, TypeError, ZeroDivisionError, NameError, AttributeError, SyntaxError, OSError, limite de memória, limite de CPU, limite de relógio, limite de saída, saída inválida, sem bloco de código, bloco grande demais. Qualquer outro erro chega só como Error. A mensagem do erro nunca chega, porque pode trazer dados. Corrija a causa provável e responda de novo com 1 bloco só. São até 3 tentativas por pergunta.

A pergunta vem a seguir, na mensagem do usuário, depois de "Pergunta:". Ela está em português. Responda só com o bloco de código, ou com uma frase curta e o bloco."""


class ModeloError(Exception):
    codigo = 2


class ProvedorError(Exception):
    """The provider answered with an error that stops this model (exit 5)."""
    codigo = 5


class SemProvedor(ProvedorError):
    """No answer after the allowed resends, a failed connection, or a resend that does not fit the budget."""


class ModeloFalso:
    """Answers from a fixed table, question by question. No network, no key, no cost: `chamadas` stays 0."""

    apelido = "falso"
    real = False

    def __init__(self, respostas=None):
        if respostas is None:
            respostas = json.loads(RESPOSTAS_FALSAS.read_text(encoding="utf-8"))["respostas"]
        self.respostas = dict(respostas)
        self.chamadas = 0  # paid calls
        self.usd = 0.0
        self.pedidos = 0  # answers taken from the table

    def conhece(self, pergunta):
        return pergunta in self.respostas

    def conhecidas(self):
        return list(self.respostas)

    def pedir(self, pergunta, tentativa=1, correcao=None):
        """The recorded text for this question and attempt (a list holds one text per attempt; the last one repeats)."""
        if not self.conhece(pergunta):
            raise ModeloError("modelo falso: pergunta não gravada")
        self.pedidos += 1
        r = self.respostas[pergunta]
        return r[min(tentativa, len(r)) - 1] if isinstance(r, list) else r


def modelo(apelido):
    """The fake model; a real nickname: ModeloError telling to use `--livro` and `--precos`; unknown: ModeloError (exit 2)."""
    if apelido == "falso":
        return ModeloFalso()
    if apelido in MODELOS:
        raise ModeloError(f"--modelo {apelido}: modelo real precisa de --livro e --precos")
    raise ModeloError(f"--modelo: apelido desconhecido: {apelido}; conhecidos: falso, " + ", ".join(APELIDOS))


def erro_para_modelo(nome):
    return nome if nome in ERROS else "Error"


def texto_variavel(pergunta, tentativa=1, correcao=None):
    """The text after the prefix: the question and, for a correction, the last code, the error name and the line."""
    s = f"Pergunta: {pergunta}\n"
    if correcao:
        s += f"\nTentativa {tentativa} de 3. A tentativa anterior falhou.\n"
        codigo = correcao.get("codigo")
        enviadas = 0  # the line goes back only inside the code sent, so the channel stays under 16 bits
        if codigo and len(codigo.encode("utf-8")) <= CODIGO_MAX_BYTES:
            corpo = codigo.rstrip("\n")
            s += "Código anterior:\n```python\n" + corpo + "\n```\n"
            enviadas = corpo.count("\n") + 1
        linha = correcao.get("linha")
        onde = f" na linha {linha}" if isinstance(linha, int) and not isinstance(linha, bool) and 0 < linha <= enviadas else ""
        s += f"Erro: {erro_para_modelo(correcao.get('erro'))}{onde}\n"
        s += "Responda de novo com 1 bloco de código corrigido.\n"
    return s


def pedido(apelido, variavel, esforco="low", limite=SAIDA_TOKENS):
    """(url, headers without the key, body bytes) for this model; the effort goes in the provider's own field."""
    mid, url, tipo = MODELOS[apelido]
    cab = {"Content-Type": "application/json"}
    if tipo == "anthropic":
        cab["anthropic-version"] = "2023-06-01"
        d = {"model": mid, "max_tokens": limite, "output_config": {"effort": esforco},
             "system": [{"type": "text", "text": PREFIXO, "cache_control": {"type": "ephemeral"}}],
             "messages": [{"role": "user", "content": variavel}]}
    else:
        d = {"model": mid, "max_tokens": limite}
        if tipo == "openrouter":
            d["reasoning"] = {"effort": esforco}
            d["provider"] = {"order": ["openai"], "allow_fallbacks": False, "require_parameters": True}
        else:
            d["reasoning_effort"] = esforco
        d["messages"] = [{"role": "system", "content": PREFIXO}, {"role": "user", "content": variavel}]
    return url, cab, json.dumps(d, ensure_ascii=False).encode("utf-8")


def _num(v):
    return v if isinstance(v, int) and not isinstance(v, bool) and v >= 0 else None


def ler_uso(apelido, resp):
    """{"entrada", "cache_lido", "cache_gravado", "saida"}; a field the provider did not send is None, never 0.
    With `total_tokens`, the billed output is the higher of the reported output and the total minus the input."""
    u = (resp or {}).get("usage") or {}
    num = _num
    if MODELOS[apelido][2] == "anthropic":
        sem, lido, grav = num(u.get("input_tokens")), num(u.get("cache_read_input_tokens")), num(u.get("cache_creation_input_tokens"))
        entrada = None if sem is None else sem + (lido or 0) + (grav or 0)
        return {"entrada": entrada, "cache_lido": lido, "cache_gravado": grav, "saida": num(u.get("output_tokens"))}
    det = u.get("prompt_tokens_details") or {}
    entrada, saida, total = num(u.get("prompt_tokens")), num(u.get("completion_tokens")), num(u.get("total_tokens"))
    if None not in (entrada, saida, total):
        saida = max(saida, total - entrada)
    return {"entrada": entrada, "cache_lido": num(det.get("cached_tokens")),
            "cache_gravado": num(det.get("cache_write_tokens")), "saida": saida}


def ler_medidas(apelido, resp):
    """{"raciocinio", "origem_raciocinio", "parada", "bytes_visiveis"}. The reasoning count is the provider's field
    (`informado`) when it is an integer from 0 to the billed output; for the gemini with no field, the total minus input
    and output when above 0 (`calculado`); anything else is None. The reasoning text is never read."""
    r = resp if isinstance(resp, dict) else {}
    u = r.get("usage") if isinstance(r.get("usage"), dict) else {}
    cobrada = ler_uso(apelido, r)["saida"]
    anth = MODELOS[apelido][2] == "anthropic"
    det = u.get("output_tokens_details" if anth else "completion_tokens_details")
    campo = "thinking_tokens" if anth else "reasoning_tokens"
    n, origem = None, None
    if isinstance(det, dict) and campo in det:
        v = _num(det[campo])
        if v is not None and cobrada is not None and v <= cobrada:
            n, origem = v, "informado"
    elif apelido == "gemini":
        e, s, t = _num(u.get("prompt_tokens")), _num(u.get("completion_tokens")), _num(u.get("total_tokens"))
        if None not in (e, s, t) and t > e + s:
            n, origem = t - e - s, "calculado"
    try:
        parada = r["stop_reason"] if anth else r["choices"][0]["finish_reason"]
    except (KeyError, IndexError, TypeError):
        parada = None
    parada = parada[:40] if isinstance(parada, str) else None
    return {"raciocinio": n, "origem_raciocinio": origem, "parada": parada,
            "bytes_visiveis": len(ler_texto(apelido, r).encode("utf-8"))}


def ler_texto(apelido, resp):
    try:
        if MODELOS[apelido][2] == "anthropic":
            return "".join(b.get("text", "") for b in resp["content"] if b.get("type") == "text")
        return resp["choices"][0]["message"]["content"] or ""
    except (KeyError, IndexError, TypeError, AttributeError):
        return ""


def mostrar_tokens(n):
    return "não informado" if n is None else str(n)


def pior_envio(guarda, apelido, limite=SAIDA_TOKENS):
    """US$ of the largest send: 5,000 input tokens at the higher of input and cache write, `limite` output (2,000)."""
    p = guarda.precos.preco_cache(MODELOS[apelido][0])
    return gasto.usd(math.ceil(TEXTO_MAX_BYTES / 2), max(p["entrada"], p["gravado"]), limite, p["saida"])


class Orcamento:
    """Ledger + worst case of the remaining work must stay within `teto`. `pendente` falls as planned sends are made."""

    def __init__(self, livro, teto, pendente=0.0):
        self.livro = livro if isinstance(livro, gasto.Livro) else gasto.Livro(livro)
        self.teto, self.pendente = teto, pendente

    def inicio(self):
        g = self.livro.gasto()
        if g + self.pendente > self.teto + 1e-12:
            raise gasto.GastoError(f"teto de gasto: livro {g:.4f} + pior caso {self.pendente:.4f} acima de {self.teto:.2f}")

    def cabe(self, usd):
        """Whether one more send (not in the plan, such as a resend) fits."""
        return self.livro.gasto() + self.pendente + usd <= self.teto + 1e-12

    def usar(self, usd):
        self.pendente = max(0.0, self.pendente - usd)


class Chave:
    """A key kept only in memory; its repr and str never show it."""

    def __init__(self, valor):
        self._valor = valor

    def __call__(self):
        return self._valor

    def __repr__(self):
        return "Chave(oculta)"

    __str__ = __repr__


def variavel_chave(apelido):
    return "AGENTE_CHAVE_" + apelido.upper().replace("-", "_") + "_ARQUIVO"


_AVISADAS = set()  # variables whose key file mode was already warned about in this run


def _avisar_modo(var, caminho):
    """1 stderr line per variable when the key file is open to group or others; no path, no content."""
    if var in _AVISADAS:
        return
    try:
        aberto = os.stat(caminho).st_mode & 0o077
    except OSError:
        return
    if aberto:
        _AVISADAS.add(var)
        print(f"aviso: {var}: o arquivo da chave pode ser lido por outros usuários; use o modo 0600", file=sys.stderr)


def _ler_chave(var):
    caminho = os.environ.get(var)
    if not caminho:
        raise ModeloError(f"chave: defina {var} com o caminho de um arquivo com a chave")
    _avisar_modo(var, caminho)
    try:
        texto = Path(caminho).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        raise ModeloError(f"chave: {var}: arquivo ausente ou ilegível")
    linhas = texto.split("\n")
    if linhas and linhas[-1] == "":
        linhas.pop()
    if len(linhas) != 1 or not linhas[0].strip():
        raise ModeloError(f"chave: {var}: o arquivo precisa de exatamente 1 linha com a chave")
    return linhas[0].strip()


class ChaveArquivo:
    """Reads the key from the file named by the variable at each send; checked once at start."""

    def __init__(self, var):
        self.var = var
        _ler_chave(var)

    def __call__(self):
        return _ler_chave(self.var)

    def __repr__(self):
        return f"ChaveArquivo({self.var})"

    __str__ = __repr__


def _terminal():
    return sys.stdin.isatty()


def _oculto(prompt):
    import getpass
    return getpass.getpass(prompt)


def chaves(apelidos, pedir=False):
    """{nickname: callable that returns the key}. Missing or bad: ModeloError (exit 2) naming the variable."""
    if pedir:
        if not _terminal():
            raise ModeloError("--pedir-chaves precisa de um terminal")
        lidas = {}
        for ap in apelidos:
            valor = _oculto(f"chave de {ap} (não aparece na tela): ").strip()
            if not valor:
                raise ModeloError(f"chave de {ap} vazia")
            lidas[ap] = Chave(valor)
        return lidas
    return {ap: ChaveArquivo(variavel_chave(ap)) for ap in apelidos}


def enviador():
    """The real sender: a new HTTPS connection per send, no redirect followed."""
    import api_braco
    return api_braco.SenderPersistente(manter=False)


class ModeloReal:
    """One real model. Each send has its own reservation in the ledger; 429 and 5xx get 1 resend if it fits."""

    real = True

    def __init__(self, apelido, guarda, orcamento, chave, envio, esperar=None, esforco="low", limite=SAIDA_TOKENS,
                 relogio=None):
        if apelido not in MODELOS:
            raise ModeloError(f"--modelo: apelido desconhecido: {apelido}")
        self.apelido, self.guarda, self.orc, self.chave, self.envio = apelido, guarda, orcamento, chave, envio
        self.mid, self.tipo = MODELOS[apelido][0], MODELOS[apelido][2]
        import time
        self.esperar = time.sleep if esperar is None else esperar
        self.relogio = time.monotonic if relogio is None else relogio
        self.esforco, self.limite = esforco, limite
        self.antes = None  # called with the send's estimated tokens before each reservation; may wait or raise
        self.envios, self.chamadas, self.usd = 0, 0, 0.0
        self.usos = []  # the provider's counts of each answered send (a field it did not send stays None)
        self.medidas = []  # per answered send: reasoning count and origin, stop reason, visible bytes, seconds, US$

    def _cabecalhos(self, cab):
        k = self.chave()
        if self.tipo == "anthropic":
            return {**cab, "x-api-key": k}
        return {**cab, "Authorization": "Bearer " + k}

    def pedir(self, pergunta, tentativa=1, correcao=None):
        variavel = texto_variavel(pergunta, tentativa, correcao)
        n = len((PREFIXO + variavel).encode("utf-8"))
        if n > TEXTO_MAX_BYTES:
            raise gasto.GastoError(f"pedido com {n} bytes, acima de {TEXTO_MAX_BYTES}")
        url, cab, corpo = pedido(self.apelido, variavel, self.esforco, self.limite)
        tok = math.ceil(n / 2)
        pior = pior_envio(self.guarda, self.apelido, self.limite)
        self.orc.usar(pior)  # this send was in the worst case; it now counts in the ledger
        for passo in (0, 1):
            if passo and not self.orc.cabe(pior):
                raise SemProvedor(f"{self.apelido}: reenvio não cabe no teto")
            if self.antes:
                self.antes(tok + self.limite)
            cid = self.guarda.reservar_agente(self.mid, tok, self.limite)
            self.envios += 1
            self.chamadas += 1
            t0 = self.relogio()
            status, resp = self.envio(url, self._cabecalhos(cab), corpo, TIMEOUT_S)
            segundos = self.relogio() - t0
            if status == 200:
                uso = ler_uso(self.apelido, resp)
                self.usos.append(uso)
                est = self.guarda.abertas[cid]["usd_est"]
                try:
                    if uso["entrada"] is None or uso["saida"] is None:
                        valor = self.guarda.fechar(cid, None)
                    else:
                        valor = self.guarda.fechar_cache(cid, **uso)
                except OverflowError:
                    # a count too large for a float: the ledger keeps the reservation, which counts its worst case
                    self.usd += est
                    raise gasto.GastoError(f"{self.apelido}: contagem do provedor grande demais; o envio conta no pior caso reservado")
                except gasto.GastoError:
                    self.usd += est  # the send was paid: it counts here at its reserved worst case, never as zero
                    raise
                self.usd += valor
                self.medidas.append({**ler_medidas(self.apelido, resp), "segundos_envio": round(segundos, 3), "usd_envio": valor})
                return ler_texto(self.apelido, resp)
            est = self.guarda.abertas[cid]["usd_est"]
            self.guarda.falhar(cid)
            self.usd += est
            if status == 429 and not passo:
                self.esperar(ESPERA_429_S)
                continue
            if isinstance(status, int) and 500 <= status <= 599 and not passo:
                self.esperar(ESPERA_5XX_S)
                continue
            if status == 0 or status == 429 or (isinstance(status, int) and 500 <= status <= 599):
                raise SemProvedor(f"{self.apelido}: sem provedor (status {status})")
            raise ProvedorError(f"{self.apelido}: o provedor respondeu {status}")
        raise SemProvedor(f"{self.apelido}: sem provedor")
