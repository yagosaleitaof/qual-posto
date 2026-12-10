# Guia de Identidade Visual — Qual Posto?

Este documento reúne as diretrizes visuais, paleta de cores, tipografia, tom de voz e especificações técnicas para manter a consistência do PWA **Qual Posto?**.

---

## 1. Essência da Marca

- **Sensação principal:** Ágil, prático e feito para decidir no caminho.
- **Universo visual:** Mapa na mão — pinos de rota, medalhas de gamificação e telas limpas, sem excesso de informação.
- **Personalidade e tom de voz:** Um parceiro de estrada que avisa onde vale a pena abastecer. Direto, confiável, amigável e sem rodeios.

### Exemplos de Tom de Voz
- **Sim:** *"Gasolina a R$ 5,69 no Posto Central — confirmado há 12 min."*
- **Sim:** *"Valeu pelo aviso! Você ganhou +15 pontos no ranking."*
- **Evitar:** *"Prezado usuário, sua submissão de preço foi registrada com sucesso em nosso sistema."*

---

## 2. Paleta de Cores

A paleta combina a confiança e legibilidade do **Azul Estrada** com o destaque imediato do **Âmbar Farol** para ações principais, alertas de economia e gamificação.

### Cores Principais
| Nome | HEX | RGB | Uso recomendado |
| :--- | :--- | :--- | :--- |
| **Azul Estrada (Primária)** | `#0B3B5B` | `11, 59, 91` | Cabeçalho (header), filtros ativos, ícones principais, fundo do ícone PWA |
| **Azul Estrada Escuro** | `#07273D` | `7, 39, 61` | Estados de *hover/active* de botões primários, gradientes sutis |
| **Âmbar Farol (Destaque)** | `#F5B324` | `245, 179, 36` | Botão central `+ Informar`, pino do logo, estrelas de avaliação, medalhas |
| **Âmbar Claro (Realce)** | `#FEF3D6` | `254, 243, 214` | Destaque da posição do usuário no ranking, badges de economia |

### Cores Neutras (Interface)
| Nome | HEX | RGB | Uso recomendado |
| :--- | :--- | :--- | :--- |
| **Fundo App** | `#F4F6F9` | `244, 246, 249` | Fundo geral das telas do PWA |
| **Superfície (Cards)** | `#FFFFFF` | `255, 255, 255` | Cards, barra de navegação inferior, modais |
| **Borda Suave** | `#E2E8F0` | `226, 232, 240` | Divisores, bordas de inputs e cards |
| **Texto Principal** | `#0F172A` | `15, 23, 42` | Títulos, preços em destaque, nomes no ranking |
| **Texto Secundário** | `#64748B` | `100, 116, 139` | Subtítulos, rótulos, contadores, textos de apoio |

### Cores Semânticas (Feedback)
| Nome | HEX | Uso recomendado |
| :--- | :--- | :--- |
| **Verde Economia** | `#16A34A` | Preço abaixo da média, confirmação de envio |
| **Vermelho Alerta** | `#DC2626` | Preço alto, erros de formulário, alertas críticos |
| **Azul Informação** | `#0284C7` | Links, aba ativa na barra inferior, dicas |

---

## 3. Variáveis CSS (Prontas para o PWA)

```css
:root {
  /* Marca */
  --color-primary: #0B3B5B;
  --color-primary-dark: #07273D;
  --color-accent: #F5B324;
  --color-accent-soft: #FEF3D6;

  /* Neutros */
  --color-bg: #F4F6F9;
  --color-surface: #FFFFFF;
  --color-border: #E2E8F0;
  --color-text-primary: #0F172A;
  --color-text-secondary: #64748B;

  /* Semânticas */
  --color-success: #16A34A;
  --color-danger: #DC2626;
  --color-info: #0284C7;

  /* Raios e Sombras */
  --radius-sm: 8px;
  --radius-md: 14px;
  --radius-lg: 20px;
  --radius-full: 9999px;
  --shadow-card: 0 4px 14px rgba(11, 59, 91, 0.06);
  --shadow-fab: 0 6px 16px rgba(245, 179, 36, 0.35);
}
```

---

## 4. Tipografia

A tipografia deve priorizar leitura instantânea em movimento (números grandes e claros para preços e pontuações).

- **Fonte Principal:** `Inter` (Google Fonts) ou pilha nativa do sistema (`system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif`).
- **Números Tabulares:** Sempre usar `font-variant-numeric: tabular-nums;` em preços, pontos e posições no ranking para manter o alinhamento vertical.

### Hierarquia Sugerida
- **Título da Tela:** `22px` — Bold (`700`) — `#0F172A`
- **Preço em Destaque:** `20px` a `24px` — ExtraBold (`800`) — `#0B3B5B`
- **Título de Card:** `16px` — SemiBold (`600`) — `#0F172A`
- **Corpo / Descrição:** `14px` — Regular (`400`) — `#64748B`
- **Rótulos / Menu Inferior:** `11px` a `12px` — Medium (`500`)

---

## 5. Uso do Logo e Ícone PWA

O símbolo principal une um **pino de localização** (rota/mapa) com uma **gota de combustível** no centro, traduzindo imediatamente o propósito do app mesmo em tamanhos pequenos.

### Tamanhos recomendados para `manifest.json`
Exporte o arquivo `qual-posto-logo.svg` para PNG nos seguintes tamanhos:
- `icon-192.png` (192x192px) — Android / Chrome
- `icon-512.png` (512x512px) — Splash screen e instalação PWA
- `apple-touch-icon.png` (180x180px) — iOS (Safari)
- `favicon.svg` — Aba do navegador

### Configuração sugerida no `manifest.json`
```json
{
  "name": "Qual Posto?",
  "short_name": "Qual Posto?",
  "theme_color": "#0B3B5B",
  "background_color": "#F4F6F9",
  "display": "standalone"
}
```

---

## 6. Diretrizes de Componentes (UI)

- **Cards:** Fundo `#FFFFFF`, borda arredondada (`16px`), sombra leve (`--shadow-card`) e espaçamento interno confortável (`16px`).
- **Botão Principal (`+ Informar`):** Fundo `#F5B324`, ícone em `#0B3B5B`, formato arredondado (`16px`), levemente elevado sobre a barra inferior.
- **Chips de Filtro (Brasil, RN, Açu):** Formato pílula (`9999px`). Ativo em `#0B3B5B` com texto branco; inativo em `#FFFFFF` com borda `#E2E8F0` e texto `#0F172A`.