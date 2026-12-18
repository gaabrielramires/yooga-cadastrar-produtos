"""
Robô para CADASTRAR produtos no painel web da Yooga a partir de um CSV.

Colunas do CSV (cabeçalho obrigatório; só "nome" é obrigatória):
    nome, codigo, categoria, preco_venda, custo, unidade, ean, foto

- categoria: precisa já existir na Yooga (aba Categorias), com o mesmo nome.
- preco_venda / custo: aceita 7, 7.5, 7,50 ou R$ 1.234,50
- unidade: texto como aparece na lista da Yooga (ex.: UN). Vazio = mantém o padrão.
- ean: código de barras (opcional).
- foto: caminho de uma imagem JPG/PNG no seu computador (opcional).
- O campo Estoque não é preenchido: na Yooga ele só se ajusta pelos botões - e + da lista.

Uso (no terminal, na pasta do robô):
    Simulação (só valida o CSV, não abre nada):
        python yooga_cadastrar_produtos.py
    Teste real com poucos itens:
        python yooga_cadastrar_produtos.py --executar --limite 2
    Execução completa:
        python yooga_cadastrar_produtos.py --executar
    Retomar de onde parou (ex.: a partir da linha 51 do CSV):
        python yooga_cadastrar_produtos.py --executar --a-partir-de 51
"""
import argparse
import csv
import time
from datetime import datetime
from pathlib import Path

from playwright.sync_api import sync_playwright

# ============================================================
# CONFIGURAÇÃO
# ============================================================
# Se deixar como está, o robô pede a URL no terminal quando iniciar.
URL_PAINEL = "https://COLOQUE-AQUI-A-URL-DE-CADASTROS-PRODUTOS"

SEL_NOVO_PRODUTO = "button:has-text('Novo produto')"
XP_SALVAR = "//button[contains(normalize-space(.), 'Cadastrar produto') or normalize-space(.)='Salvar']"

PAUSA_ENTRE_ITENS = 1.0
TIMEOUT_MS = 8000
MAX_ERROS_SEGUIDOS = 3
# ============================================================


import unicodedata

# Nomes de coluna aceitos (sem acento, minúsculos) -> nome interno
ALIASES = {
    "codigo": "codigo", "cod": "codigo",
    "nome": "nome", "produto": "nome",
    "categoria": "categoria",
    "valor de venda": "preco_venda", "preco de venda": "preco_venda", "preco_venda": "preco_venda",
    "preco": "preco_venda", "venda": "preco_venda", "valor": "preco_venda",
    "custo": "custo", "unidade": "unidade",
    "ean": "ean", "codigo de barras": "ean",
    "foto": "foto",
    "estoque": "estoque",   # ignorado: na Yooga o estoque começa em 0 e só muda pelos botões - e +
}


def _norm(s):
    s = unicodedata.normalize("NFKD", (s or "").strip().lower())
    return "".join(c for c in s if not unicodedata.combining(c))


def ler_csv(caminho):
    bruto = Path(caminho).read_bytes()
    try:
        texto = bruto.decode("utf-8-sig")
    except UnicodeDecodeError:
        texto = bruto.decode("cp1252")   # "CSV (separado por vírgulas)" antigo do Excel
    primeira = texto.splitlines()[0] if texto else ""
    sep = ";" if primeira.count(";") > primeira.count(",") else ","   # Excel BR salva com ;
    linhas = list(csv.DictReader(texto.splitlines(), delimiter=sep))
    return [
        {ALIASES.get(_norm(k), _norm(k)): (v or "").strip() for k, v in l.items()}
        for l in linhas
    ]


def numero(valor):
    v = (valor or "").replace("R$", "").strip()
    if not v:
        return ""
    if "," in v:
        v = v.replace(".", "").replace(",", ".")
    return f"{float(v):.2f}".replace(".", ",")


def validar(linha):
    """Devolve (dados_limpos, erro)."""
    if not linha.get("nome"):
        return None, "nome vazio"
    try:
        d = dict(linha)
        d["preco_venda"] = numero(linha.get("preco_venda"))
        d["custo"] = numero(linha.get("custo"))
    except ValueError:
        return None, "preço ou custo inválido"
    foto = linha.get("foto")
    if foto and not Path(foto).exists():
        return None, f"foto não encontrada: {foto}"
    return d, None


def painel(page):
    """Container do formulário: ancestral mais próximo do botão Salvar que contém 'Nome do produto'."""
    return page.locator(
        f"xpath={XP_SALVAR}/ancestor::*[.//*[normalize-space(text())='Nome do produto']][1]"
    ).first


def campo(pn, rotulo, tag="input"):
    """Campo que vem logo depois do rótulo na tela."""
    return pn.locator(
        f"xpath=.//*[normalize-space(text())='{rotulo}']/following::{tag}[1]"
    ).first


def escolher_na_lista(page, pn, rotulo, valor):
    """Abre a lista do campo `rotulo` e escolhe o item `valor`. Devolve True se conseguiu.
    Ignora acento e maiúsculas. Funciona com lista padrão (select) e com lista personalizada."""
    alvo = _norm(valor)

    # 1) Lista padrão do navegador (<select>)
    try:
        sel = campo(pn, rotulo, "select")
        if sel.count():
            textos = sel.locator("option").all_inner_texts()
            for idx, t in enumerate(textos):
                if _norm(t) == alvo:
                    sel.select_option(index=idx, timeout=2000)
                    return True
            return False   # é um select, mas a opção não existe
    except Exception:
        pass

    # 2) Lista personalizada: clica no campo e depois no item com o nome certo
    try:
        gatilho = pn.locator(
            f"xpath=.//*[normalize-space(text())='{rotulo}']"
            "/following::*[self::button or @role='combobox' or @role='button' or @aria-haspopup][1]"
        ).first
        gatilho.click(timeout=2000)
        for item in page.locator("[role=option], [role=menuitem], [role=listbox] *, li").all():
            try:
                if _norm(item.inner_text(timeout=500)) == alvo:
                    item.click(timeout=2000)
                    return True
            except Exception:
                continue
        page.keyboard.press("Escape")
    except Exception:
        pass
    return False


def cadastrar(page, d):
    """Cadastra um produto. Devolve um aviso (texto) ou '' se tudo certo."""
    aviso = []
    page.locator(SEL_NOVO_PRODUTO).first.click()
    page.get_by_text("Nome do produto", exact=True).first.wait_for(state="visible")
    pn = painel(page)

    campo(pn, "Nome do produto").fill(d["nome"])
    if d.get("codigo"):
        campo(pn, "Código").fill(d["codigo"])
    if d.get("preco_venda"):
        campo(pn, "Preço de venda (R$)").fill(d["preco_venda"])
    if d.get("custo"):
        campo(pn, "Custo (R$)").fill(d["custo"])

    if d.get("categoria"):
        if not escolher_na_lista(page, pn, "Categoria", d["categoria"]):
            aviso.append(f"categoria '{d['categoria']}' não encontrada")
    if d.get("unidade"):
        if not escolher_na_lista(page, pn, "Unidade", d["unidade"]):
            aviso.append(f"unidade '{d['unidade']}' não encontrada")

    if d.get("ean"):
        campo(pn, "Código de barras (EAN)").fill(d["ean"])
        pn.locator("button:has-text('Adicionar')").first.click()
    if d.get("foto"):
        pn.locator("input[type=file]").first.set_input_files(d["foto"])

    page.locator(f"xpath={XP_SALVAR}").first.click()
    # Salvou de verdade quando o botão Salvar some (painel fecha)
    page.locator(f"xpath={XP_SALVAR}").first.wait_for(state="hidden")
    return "; ".join(aviso)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--arquivo", default="produtos.csv")
    ap.add_argument("--executar", action="store_true", help="cadastra de verdade")
    ap.add_argument("--limite", type=int, default=0, help="cadastra no máximo N produtos")
    ap.add_argument("--a-partir-de", type=int, default=1, help="começa na linha N do CSV")
    ap.add_argument("--verificar-categorias", action="store_true",
                    help="compara as categorias do CSV com as da Yooga e sai (não cadastra nada)")
    args = ap.parse_args()

    linhas = ler_csv(args.arquivo)
    itens, invalidos = [], []
    for i, l in enumerate(linhas, 1):
        if i < args.a_partir_de:
            continue
        d, erro = validar(l)
        if erro:
            invalidos.append((i, l.get("nome", ""), erro))
        else:
            itens.append((i, d))
    if args.limite:
        itens = itens[: args.limite]

    print(f"{len(linhas)} linhas no CSV | {len(itens)} válidas para cadastrar | {len(invalidos)} com problema")
    for i, nome, erro in invalidos:
        print(f"  linha {i} ({nome or 'sem nome'}): {erro}")

    if not args.executar and not args.verificar_categorias:
        print("\nSIMULAÇÃO: nada foi cadastrado. Primeiros itens:")
        for i, d in itens[:5]:
            print(f"  linha {i}: {d['nome']} | cód {d.get('codigo') or '-'} | {d.get('categoria') or 'sem categoria'} | venda {d.get('preco_venda') or '-'}")

        cats = sorted({d["categoria"] for _, d in itens if d.get("categoria")})
        print("\nCategorias usadas no CSV (precisam existir na aba Categorias da Yooga, com o mesmo nome):")
        for c in cats:
            print("  -", c)

        cods = [d["codigo"] for _, d in itens if d.get("codigo")]
        repetidos = sorted({c for c in cods if cods.count(c) > 1})
        if repetidos:
            print("\nATENÇÃO: códigos repetidos no CSV:", ", ".join(repetidos))
        return

    url = URL_PAINEL
    if "COLOQUE" in url:
        url = input("Cole aqui a URL da lista de produtos (Cadastros > Produtos): ").strip()

    log_path = Path(f"log_cadastro_{datetime.now():%Y%m%d_%H%M%S}.csv")
    with sync_playwright() as p, open(log_path, "w", newline="", encoding="utf-8-sig") as flog:
        log = csv.writer(flog)
        log.writerow(["linha_csv", "nome", "status", "detalhe", "hora"])
        for i, nome, erro in invalidos:
            log.writerow([i, nome, "INVALIDO", erro, datetime.now().isoformat(timespec="seconds")])

        ctx = p.chromium.launch_persistent_context("./perfil_yooga", headless=False)
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.set_default_timeout(TIMEOUT_MS)
        page.goto(url)
        input("Faça login, abra Cadastros > Produtos e aperte ENTER aqui...")

        if args.verificar_categorias:
            page.locator(SEL_NOVO_PRODUTO).first.click()
            page.get_by_text("Nome do produto", exact=True).first.wait_for(state="visible")
            pn = painel(page)
            existentes = [t.strip() for t in campo(pn, "Categoria", "select").locator("option").all_inner_texts()]
            normalizadas = {_norm(t) for t in existentes}
            usadas = sorted({d["categoria"] for _, d in itens if d.get("categoria")})
            faltam = [c for c in usadas if _norm(c) not in normalizadas]
            print(f"\nCategorias existentes na Yooga ({len(existentes)}): {', '.join(existentes)}")
            print(f"\nCategorias do CSV: {len(usadas)} | encontradas: {len(usadas) - len(faltam)} | faltando: {len(faltam)}")
            for c in faltam:
                print(f"  FALTA CRIAR na aba Categorias: {c}")
            if not faltam:
                print("  Tudo certo: todas as categorias do CSV existem na Yooga.")
            ctx.close()
            return

        ok = erros = 0
        for i, d in itens:
            try:
                aviso = cadastrar(page, d)
                status, detalhe = ("CADASTRADO", aviso) if not aviso else ("CADASTRADO_COM_AVISO", aviso)
                ok += 1
                erros = 0
            except Exception as e:
                status, detalhe = "ERRO", str(e)[:100]
                erros += 1
                page.keyboard.press("Escape")
                page.reload()
                page.wait_for_timeout(2500)

            log.writerow([i, d["nome"], status, detalhe, datetime.now().isoformat(timespec="seconds")])
            flog.flush()
            print(f"[linha {i}] {d['nome']} -> {status} {detalhe}")

            if erros >= MAX_ERROS_SEGUIDOS:
                print("Muitos erros seguidos. Parando por segurança.")
                break
            time.sleep(PAUSA_ENTRE_ITENS)

        ctx.close()
    print(f"Concluído: {ok} cadastrados. Log em {log_path}")


if __name__ == "__main__":
    main()
