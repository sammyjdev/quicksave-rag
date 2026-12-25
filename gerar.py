"""Local generator: Qwen2.5-0.5B-Instruct, greedy, ~80 new tokens."""
import embed

NOME, REVISAO = "Qwen2.5-0.5B-Instruct", "7ae557604adf"
FACTORY = None  # tests swap in a fake generator
NOVOS = 80


class Qwen:
    def __init__(self, pasta):
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer
        self.torch = torch
        self.tok = AutoTokenizer.from_pretrained(str(pasta), local_files_only=True)
        self.modelo = AutoModelForCausalLM.from_pretrained(str(pasta), local_files_only=True).train(False)

    def gerar(self, prompt):
        msgs = [{"role": "user", "content": prompt}]
        ids = self.tok.apply_chat_template(msgs, add_generation_prompt=True, return_tensors="pt", return_dict=True)
        with self.torch.inference_mode():
            out = self.modelo.generate(**ids, max_new_tokens=NOVOS, do_sample=False)
        return self.tok.decode(out[0][ids["input_ids"].shape[1]:], skip_special_tokens=True).strip()


def obter(modelos):
    if FACTORY:
        return FACTORY(modelos)
    return Qwen(embed.verificar(modelos, NOME, REVISAO))
