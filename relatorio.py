"""Reports: every report ends with the human verdict line."""
VEREDITO = "veredito: humano"

def sem_veredito(texto):
    t = texto.rstrip("\n")
    if t.endswith(VEREDITO):
        t = t[: -len(VEREDITO)].rstrip("\n")
    return t

def com_veredito(corpo):
    return sem_veredito(corpo) + "\n\n" + VEREDITO + "\n"

def pct(x):
    return f"{x * 100:.1f}".replace(".", ",") + "%"
