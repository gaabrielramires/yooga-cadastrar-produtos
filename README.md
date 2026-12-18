# Yooga - Cadastrar Produtos

Robô em Python (Playwright) que cadastra produtos no painel web da Yooga (que não possui API) a partir de um CSV.

## Instalação

Requer Python 3.9+.

```
python -m pip install -r requirements.txt
python -m playwright install chromium
```

## Preparando o CSV

Salve sua planilha como `produtos.csv` (CSV UTF-8) na pasta do projeto. Veja `exemplo_produtos.csv`.

Colunas aceitas: `Código`, `Nome` (obrigatória), `Categoria`, `Valor de Venda`, `Custo`, `Unidade`, `EAN`, `Foto`.
A coluna `Estoque` é ignorada (na Yooga o estoque começa em 0 e só muda pelos botões - e + da lista).

As categorias do CSV precisam existir na Yooga (aba Categorias), com o mesmo nome.

## Uso

1. Verificar se as categorias do CSV existem na Yooga (não cadastra nada):
   ```
   python yooga_cadastrar_produtos.py --verificar-categorias
   ```
2. Simulação (valida o CSV, não abre o navegador):
   ```
   python yooga_cadastrar_produtos.py
   ```
3. Teste com poucos itens e execução do restante:
   ```
   python yooga_cadastrar_produtos.py --executar --limite 2
   python yooga_cadastrar_produtos.py --executar --a-partir-de 3
   ```

O login é feito manualmente na janela do navegador que o robô abre. Cada execução gera um `log_cadastro_*.csv`.

**Não rode o cadastro completo duas vezes:** o robô não verifica se o produto já existe e criaria duplicados.
Para retomar após uma interrupção, use `--a-partir-de N` com o número da próxima linha do CSV.

## Segurança

- A pasta `perfil_yooga/` guarda a sessão de login do navegador. Está no `.gitignore` e nunca deve ir para o GitHub.
- Não suba planilhas reais da loja nem logs. Mantenha o repositório **privado**.
