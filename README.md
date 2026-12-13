# hermes-skills

Skills do [Hermes Agent](https://github.com/NousResearch/hermes-agent) para a casa. Elas ensinam o agente a usar o [HomeManager](https://github.com/Mdrmchaves/HomeManager); as regras de negócio ficam na API de lá.

## nota-fiscal

A pessoa manda a foto do cupom no Telegram e o agente registra a compra na despensa.

```
foto ── QR Code ──┬─ página abriu ───────────────► itens da SEFAZ ─┐
                  └─ captcha ─► a pessoa escolhe ─┬─ colar o link ─┤
                                                  ├─ enviar prints ┼─► confere a soma ─► confirma ─► registra
                                                  └─ ler da foto ──┘
```

| Decisão | Porquê |
|---|---|
| **O captcha não é contornado** | Quem resolve é a pessoa, no navegador dela. Depois ela cola o endereço da página já aberta ou manda os prints. Se o portal pedir a validação outra vez, o agente não insiste. |
| **A chave da nota vem sempre do QR Code** | Mesmo com captcha, o QR contém a chave de 44 dígitos. Com ela, a API recusa a mesma nota duas vezes. |
| **Sem leitor por estado** | O script devolve o texto da página, e o agente separa os itens. Não há 27 layouts para manter. |
| **Só abre endereços `.gov.br`** | O link vem de uma imagem. O limite vale também para redirecionamentos. |
| **CPF é mascarado no texto da página** | Na foto não há como: o Hermes a envia ao modelo antes de a skill agir. Para evitar, cubra o CPF e o pagamento. |

### Instalar

Precisa do MCP `homemanager` já configurado no Hermes.

```bash
hermes skills install Mdrmchaves/hermes-skills/skills/nota-fiscal
```

Na primeira nota, o agente cria um ambiente Python em `~/apps/nota-fiscal`, com cerca de 40 MB.

### Testes

```bash
python3 -m venv .venv
.venv/bin/pip install -r skills/nota-fiscal/scripts/requirements.txt
.venv/bin/python tests/test_read_receipt.py
```

As notas dos testes são inventadas. Notas reais não entram no repositório.
